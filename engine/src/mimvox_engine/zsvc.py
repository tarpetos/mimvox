"""Client of the zero-shot voice converter, the one of Chatterbox (MIT)."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import components, config, pathcheck
from .rvc import CONVERTING
from .timing import TIMING
from .workerproc import WorkerCanceled, WorkerClient, WorkerDied, WorkerError, child_env, for_want_of_memory, isolated

log = logging.getLogger("mimvox.zsvc")

WORKER = Path(__file__).absolute().parent / "zsvc_worker.py"
MODEL_DIR = Path("models", "chatterbox")  # shared with the Chatterbox speech model
MODEL = "s3gen.pt"
STAMP = ".mimvox-converter-ok"
CONVERT_TIMEOUT_S = 180.0
AT_ONCE = 4  # beside a model that takes several blocks at once; on a Mac's GPU each took 0.3-0.7 GB for 9 s of speech
STEPS = {"best": 10, "fast": 6}  # measured: 6 matched 10 in similarity and wrong letters


class ZsvcError(RuntimeError):
    memory = False


def model_dir(runtime: dict[str, Any], data_root: str | Path) -> Path:
    return config.runtime_path(runtime, "paths", "converter_model") or Path(data_root) / "runtime" / MODEL_DIR


def installed(runtime: dict[str, Any], data_root: str | Path, honor_off: bool = True) -> bool:
    if honor_off and components.off("native_accent"):
        return False
    return all(file.is_file() for file in _files(runtime, data_root))


def _files(runtime: dict[str, Any], data_root: str | Path) -> list[Path]:
    model = model_dir(runtime, data_root)
    return [model / STAMP, model / MODEL]


class ZsvcWorker:
    """Hosted by the OmniVoice worker process: one PyTorch process for both models instead of two."""

    prefix = "zs_"
    turns: Turns | None = None

    def __init__(
        self,
        model: str | Path,
        host: Callable[[], WorkerClient],
        at_work: Callable[[], contextlib.AbstractAsyncContextManager[Any]] = contextlib.nullcontext,
    ) -> None:
        self.where = {"model_dir": model}
        self._host, self._at_work = host, at_work
        self._client: WorkerClient | None = None
        self.warm_refs: set[tuple] = set()

    @property
    def client(self) -> WorkerClient:
        """Another one after OmniVoice moved between the graphics card and the processor."""
        client = self._host()
        if client is not self._client:
            self._client = client
            self.warm_refs.clear()
            client.on_release.append(self.warm_refs.clear)
        return client

    def alive(self) -> bool:
        return self.client.alive()

    async def _call(self, op: str, params: dict[str, Any], timeout: float, **how: bool) -> dict[str, Any]:
        try:
            async with self._at_work():
                return await self.client.call(f"{self.prefix}{op}", {**params, **self.where}, timeout=timeout, **how)
        except (WorkerError, WorkerDied, WorkerCanceled) as exc:
            self.warm_refs.clear()
            error = ZsvcError(str(exc) or type(exc).__name__)
            error.memory = for_want_of_memory(exc)
            raise error from exc

    async def convert(
        self,
        src: str,
        dst: str,
        ref: str,
        timeout: float = CONVERT_TIMEOUT_S,
        steps: int = STEPS["best"],
        makes_room: bool = True,
    ) -> float:
        """``dst`` is a 24 kHz WAV of the same length. Returns the worker's elapsed seconds."""
        params = {"in": src, "out": dst, "ref": ref, "steps": int(steps)}
        res = await self._call("convert", params, timeout, makes_room=makes_room)
        sig = ref_sig(ref)
        if sig:
            self.warm_refs.add(sig)
        return float(res.get("elapsed", 0.0))

    async def warm(self, ref: str, makes_room: bool = True) -> None:
        await self._call("warm", {"ref": ref}, 300.0, makes_room=makes_room)
        sig = ref_sig(ref)
        if sig:
            self.warm_refs.add(sig)

    def is_warm(self, ref: str) -> bool:
        return self.alive() and ref_sig(ref) in self.warm_refs

    async def release_gpu(self) -> None:
        if not self.alive():
            return
        self.warm_refs.clear()
        try:
            await self._call("release", {}, 60.0, start=False)
        except ZsvcError as exc:
            if isinstance(exc.__cause__, WorkerDied):
                return
            log.exception("could not release the converter's GPU memory")

    async def stop(self) -> None:
        """Only the models: the process is the speech model's and ends with it."""
        await self.release_gpu()


class Turns:
    """``most`` conversions at once."""

    def __init__(self, most: int) -> None:
        self.most = most
        self._now = self._to_be_alone = 0
        self._alone = False
        self._changed = asyncio.Event()

    async def _until(self, met: Callable[[], bool]) -> None:
        while not met():
            self._changed.clear()
            await self._changed.wait()

    async def __aenter__(self) -> None:
        await self._until(lambda: self._now < self.most and not self._to_be_alone)
        self._now += 1

    async def __aexit__(self, *_exc: object) -> None:
        self._now -= 1
        self._changed.set()

    @contextlib.asynccontextmanager
    async def alone(self) -> AsyncIterator[None]:
        """For one that has a turn and did not fit beside the others: they end first, and from then on at most half as
        many run at once."""
        self.most = max(1, min(self.most, self._now // 2))
        self._to_be_alone += 1
        try:
            await self._until(lambda: self._now == self._to_be_alone and not self._alone)
            self._alone = True
            try:
                yield
            finally:
                self._alone = False
        finally:
            self._to_be_alone -= 1
            self._changed.set()


class ZsvcTeam(ZsvcWorker):
    """A process of its own whose threads share one model."""

    prefix = ""

    def __init__(self, model: str | Path, python: str | Path, device: str) -> None:
        argv = [python, *isolated(), WORKER, "--model-dir", model, "--device", device, "--threads", str(AT_ONCE)]
        # On a Mac 20 s of speech took 0.5 GB and PyTorch's usual blocks kept 1.9; these can give that back.
        env = child_env(PYTORCH_ALLOC_CONF="expandable_segments:True")
        client = WorkerClient("zsvc", argv, env, at_once=AT_ONCE)
        super().__init__(model, lambda: client)
        self.turns = Turns(AT_ONCE)

    async def convert(self, *args: Any, **kwargs: Any) -> float:
        """Making room would stop the speech model, which loads for minutes, so one that does not fit is first made
        again alone."""
        try:
            return await super().convert(*args, **kwargs, makes_room=False)
        except ZsvcError as exc:
            if not exc.memory:
                raise
            log.warning("a conversion did not fit beside the others, made again alone: %s", exc)
            TIMING.get().short()
        async with self.turns.alone():
            return await super().convert(*args, **kwargs)

    async def stop(self) -> None:
        await self.client.stop()


def ref_sig(path: str | Path) -> tuple | None:
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return None
    return (path.absolute(), st.st_mtime_ns, st.st_size)


class Bound:
    def __init__(self, worker: ZsvcWorker, ref: str, turn: asyncio.Lock | Turns | None, quality: str = "best") -> None:
        self.worker = worker
        self.ref = ref
        self.turn = turn
        self.steps = STEPS.get(quality, STEPS["best"])

    async def convert(self, src: str, dst: str, timeout: float = CONVERT_TIMEOUT_S) -> float:
        turn, timing = self.turn, TIMING.get()
        async with timing.turn(gpu_turn(turn), lambda: turn.most if isinstance(turn, Turns) else 1):
            with CONVERTING:
                at_once = CONVERTING.now
                took = await self.worker.convert(src, dst, self.ref, timeout, self.steps)
        timing.converted(took, at_once)
        return took

    async def prepare(self) -> None:
        """While the speech model loads. What fails here is left to the first conversion."""
        try:
            if not self.worker.is_warm(self.ref):
                await self.worker.warm(self.ref, makes_room=False)
        except Exception as exc:
            log.warning("the converter could not start ahead: %s", exc)


@dataclass(eq=False)
class Conversion:
    """As ``rvc.Conversion``, by the zero-shot converter."""

    bound: Bound
    done: bool = False

    async def finish(self, path: str | Path, dst: Path) -> Path:
        if self.done:
            return Path(path)
        await self.bound.convert(path, dst)
        return dst


_WORKER: ZsvcWorker | None = None
_TEAM: ZsvcTeam | None = None
_TURN: asyncio.Lock | None = None


def available(runtime: dict[str, Any], data_root: str | Path, together: bool = False) -> bool:
    """With the process that hosts it."""
    from .backends.omnivoice import core_installed

    worker = _TEAM if together else _WORKER
    return installed(runtime, data_root) and (worker is not None or core_installed(runtime))


def there(runtime: dict[str, Any], data_root: str | Path) -> bool:
    """As ``available``, turned off or not. Raises when the system does not let the engine look."""
    from .backends.omnivoice import omnivoice_python

    return all(pathcheck.is_file(file) for file in (*_files(runtime, data_root), omnivoice_python(runtime)))


def get(runtime: dict[str, Any], data_root: str | Path, together: bool = False) -> ZsvcWorker | None:
    """``together``: the one for a speech model that takes several blocks at once."""
    global _WORKER, _TEAM
    if not available(runtime, data_root, together):
        return None
    if (_TEAM if together else _WORKER) is None:
        from .backends.omnivoice import OMNIVOICE, omnivoice_python

        if together:
            python, device = omnivoice_python(runtime), config.torch_device(runtime)
            _TEAM = ZsvcTeam(model_dir(runtime, data_root), python, device)
            return _TEAM
        host = functools.partial(OMNIVOICE._ensure_client, runtime)
        _WORKER = ZsvcWorker(model_dir(runtime, data_root), host, OMNIVOICE.at_work)
    return _TEAM if together else _WORKER


def turn_lock(vram_gb: float) -> asyncio.Lock | None:
    """On a graphics card the converter and the speech model take turns; ``vram_gb`` 0 (no card) means no lock. Loop
    thread."""
    global _TURN
    if not float(vram_gb or 0.0) > 0.0:
        return None
    if _TURN is None:
        _TURN = asyncio.Lock()
    return _TURN


def gpu_turn(lock: asyncio.Lock | Turns | None) -> contextlib.AbstractAsyncContextManager[Any]:
    return lock if lock is not None else contextlib.nullcontext()


async def release_gpu() -> None:
    for worker in (_WORKER, _TEAM):
        if worker is not None:
            await worker.release_gpu()


async def shutdown() -> None:
    for worker in (_WORKER, _TEAM):
        if worker is not None:
            await worker.stop()
