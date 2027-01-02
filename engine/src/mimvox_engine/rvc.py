"""Client of the persistent RVC worker; a dead worker is restarted by the next request, which is retried once."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import aio, components, config, gpu_fallback, pathcheck, worker_kit
from .timing import TIMING
from .workerproc import WorkerCanceled, WorkerClient, WorkerDied, WorkerError, child_env, for_want_of_memory, isolated

log = logging.getLogger("mimvox.rvc")

WORKER = Path(__file__).absolute().parent / "rvc_worker.py"
DEVICE_ENV = "MIMVOX_RVC_DEVICE"  # "cpu" keeps Applio off the Intel GPU (engine/vendor/README.md)
PROBE_TIMEOUT_S = 300.0
PART = gpu_fallback.VOICE_TRAINING


# The index pulls foreign phonemes toward the recorded language. Measured, Ukrainian on an English-trained voice:
# WER 25 % at index 1.0, 6 % at 0.3, timbre similarity 0.84 vs 0.87.
FOREIGN_INDEX_RATE = float(os.environ.get("MIMVOX_RVC_FOREIGN_INDEX", "0.3"))


def index_rate_for(voice_match: float, lang: str | None, voice_lang: str | None) -> float:
    if (lang or "en").lower() == (voice_lang or "en").lower():
        return voice_match
    return min(voice_match, FOREIGN_INDEX_RATE)


class RvcError(RuntimeError):
    memory = False  # too little of it now


def _error(exc: Exception) -> RvcError:
    error = RvcError(str(exc))
    error.memory = for_want_of_memory(exc)
    return error


class Converting:
    """How many clips get the sound of a voice for this computer's own work, and how long that takes."""

    now = 0
    _speaking = 0
    _seconds, _since = 0.0, 0.0

    def __enter__(self) -> None:
        self._count()
        self.now += 1

    def __exit__(self, *_exc: object) -> None:
        self._count()
        self.now -= 1

    @contextlib.contextmanager
    def beside_speech(self) -> Iterator[None]:
        """While this computer makes speech too: half of the time is that of the speech."""
        self._count()
        self._speaking += 1
        try:
            yield
        finally:
            self._count()
            self._speaking -= 1

    def _count(self) -> None:
        now = asyncio.get_running_loop().time()
        if self.now:
            self._seconds += (now - self._since) / (2 if self._speaking else 1)
        self._since = now

    def seconds(self) -> float:
        self._count()
        return self._seconds


CONVERTING = Converting()


class RvcWorker:
    def __init__(self, python: str | Path, applio: str | Path) -> None:
        self.python = python
        self.applio = applio
        env = child_env(**({DEVICE_ENV: "cpu"} if gpu_fallback.on_cpu(PART) else {}))
        # -I: do not put the script directory (engine modules such as config.py) on sys.path.
        self.client = WorkerClient("rvc", [python, *isolated(), WORKER, "--applio", applio], env, start_timeout=240.0)
        self.loaded_model: tuple | None = None
        self.checked = False  # the Intel GPU's probe ran
        self.holds_received = False  # a voice of another computer is in its memory
        self.client.on_release.append(self._released)

    def _released(self) -> None:
        self.loaded_model, self.holds_received = None, False

    @property
    def last_error(self) -> str | None:
        return self.client.last_error

    def alive(self) -> bool:
        return self.client.alive()

    async def _to_cpu(self, why: str) -> None:
        gpu_fallback.fall_back(PART, why)
        self.client.env[DEVICE_ENV] = "cpu"
        self.loaded_model = None
        await self.client.stop()

    async def check_device(self, gives_way: bool = True) -> None:
        """On an Intel GPU, once: the probe, and RVC on the processor when it fails. A worker started before RVC
        moved to the processor starts again there."""
        if gpu_fallback.on_cpu(PART) and self.client.env.get(DEVICE_ENV) != "cpu":
            await self._to_cpu("moved to the processor during this session")
        if self.checked or not gpu_fallback.on_xpu(PART):
            return
        problem = await self._probe(gives_way)
        self.checked = True
        if problem:
            await self._to_cpu(f"probe: {problem}")

    async def _probe(self, gives_way: bool = True) -> str | None:
        """What is wrong with the Intel GPU for RVC, None when it works."""
        try:
            res = await self.client.call("probe", timeout=PROBE_TIMEOUT_S, gives_way=gives_way)
        except (WorkerError, WorkerDied) as exc:
            return str(exc)
        device = str(res.get("device", ""))
        return res.get("problem") or (None if device.startswith("xpu") else f"Applio chose {device}")

    def _device_failed(self, exc: Exception) -> bool:
        if isinstance(exc, WorkerError):
            return exc.code == "internal" and gpu_fallback.device_failed(PART, exc.english)
        return isinstance(exc, WorkerDied) and not exc.memory and not aio.closing() and gpu_fallback.on_xpu(PART)

    async def start(self) -> None:
        try:
            await self.check_device()
            await self.client.call("ping", timeout=300.0)
        except (WorkerError, WorkerDied) as exc:
            raise RvcError(str(exc)) from exc

    async def convert(
        self, src: str, dst: str, pth: str, index: str, index_rate: float, timeout: float = 180.0, pitch: int = 0
    ) -> float:
        """Returns the worker's elapsed seconds. A conversion the Intel GPU fails is done again on the processor."""
        with CONVERTING:
            took = await self._convert({"pth": pth, "index": index}, src, dst, index_rate, timeout, pitch)
        TIMING.get().converted(took, 1)
        self.loaded_model, self.holds_received = model_sig(pth), False
        return took

    async def convert_received(self, src: Path, dst: Path, voice: Path, index_rate: float, pitch: int) -> float:
        """With a voice another computer has sent."""
        self.holds_received = True
        self.loaded_model = None
        return await self._convert({"voice": voice}, src, dst, index_rate, 180.0, pitch)

    async def forget_received(self) -> None:
        if self.holds_received:
            with contextlib.suppress(WorkerDied):  # its memory is gone all the same
                await self.client.call("release", start=False, retry=False)
            self._released()

    async def export(self, pth: str | Path, index: str | Path, out: Path) -> None:
        """What a conversion on another computer needs."""
        try:
            await self.client.call("export", {"pth": pth, "index": index, "out": out}, timeout=180.0)
        except (WorkerError, WorkerDied, WorkerCanceled) as exc:
            raise _error(exc) from exc

    async def _convert(
        self, voice: dict[str, Any], src: str, dst: str, index_rate: float, timeout: float, pitch: int
    ) -> float:
        params = {"in": src, "out": dst, **voice, "idx": float(index_rate), "pitch": int(pitch)}
        try:
            await self.check_device()
            try:
                res = await self.client.call("convert", params, timeout=timeout)
            except (WorkerError, WorkerDied) as exc:
                if not self._device_failed(exc):
                    raise
                # A worker that died names no cause: the card is blamed only when the probe fails too.
                if isinstance(exc, WorkerError) or (problem := await self._probe()):
                    await self._to_cpu(str(exc) if isinstance(exc, WorkerError) else f"{exc}; probe: {problem}")
                res = await self.client.call("convert", params, timeout=timeout)
        except (WorkerError, WorkerDied, WorkerCanceled) as exc:
            self.client.last_error = str(exc)
            raise _error(exc) from exc
        return float(res.get("elapsed", 0.0))

    async def stop(self) -> None:
        self.loaded_model = None
        await self.client.stop()


@dataclasses.dataclass
class Conversion:
    """How one block gets the sound of a trained voice, on this computer or where the block was made."""

    worker: RvcWorker
    pth: str | Path
    index: str | Path
    index_rate: float
    pitch: int = 0
    done: bool = False

    def voice(self) -> tuple:
        """What tells it from other voices, and from the same one after another training."""
        return model_sig(self.pth), model_sig(self.index) if self.index else None

    async def finish(self, path: str | Path, dst: Path) -> Path:
        """The converted block: ``path`` itself when it came converted."""
        if self.done:
            return Path(path)
        await self.worker.convert(path, dst, self.pth, self.index, self.index_rate, pitch=self.pitch)
        return dst


def model_sig(pth: str | Path) -> tuple | None:
    pth = Path(pth)
    try:
        st = pth.stat()
    except OSError:
        return None
    return (pth.absolute(), st.st_mtime_ns, st.st_size)


_WORKER: RvcWorker | None = None


def available(runtime: dict[str, Any], honor_off: bool = True) -> bool:
    if honor_off and components.off("training"):
        return False
    with contextlib.suppress(OSError):
        return there(runtime)
    return False


def there(runtime: dict[str, Any]) -> bool:
    """Turned off or not. Raises when the system does not let the engine look."""
    py, applio = config.rvc_python(runtime), config.applio_dir(runtime)
    return bool(py and applio and pathcheck.is_file(py) and pathcheck.is_folder(applio))


def get(runtime: dict[str, Any]) -> RvcWorker | None:
    global _WORKER
    if components.off("training"):
        return None
    py, applio = config.rvc_python(runtime), config.applio_dir(runtime)
    if not py or not applio or not py.is_file() or not applio.is_dir():
        return None
    if _WORKER is None:
        _WORKER = RvcWorker(py, applio)
    return _WORKER


async def forget_received() -> None:
    if _WORKER is not None:
        await _WORKER.forget_received()


async def check_device(runtime: dict[str, Any]) -> None:
    """The probe before a training, which runs on the GPU only when it passed; the worker started for it stops."""
    worker = get(runtime)
    if worker is not None and worker_kit.gpu_only():
        try:
            # Applio's own choice, which its training makes in the same way: "cpu" when torch sees no card.
            res = await worker.client.call("probe", timeout=PROBE_TIMEOUT_S, gives_way=False)
        finally:
            await worker.client.stop()
        if str(res.get("device")) == "cpu":
            gpu_fallback.refuse_processor()
        return
    if worker is not None and gpu_fallback.on_xpu(PART) and not worker.checked:
        await worker.check_device(gives_way=False)
        await worker.client.stop()


async def shutdown() -> None:
    if _WORKER is not None:
        await _WORKER.stop()
