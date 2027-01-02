from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any

from . import pathcheck, worker_kit
from .i18n import t
from .registry import EngineError

log = logging.getLogger("mimvox.config")

GPU_BACKENDS = ("cuda", "rocm", "xpu")
MIOPEN_FIND_MODE = "MIOPEN_FIND_MODE"
MIOPEN_FIND_WITHOUT_TIMING = "FAST"
HSA_OVERRIDE = "HSA_OVERRIDE_GFX_VERSION"
HIP_VISIBLE = "HIP_VISIBLE_DEVICES"
AMD_VISIBLE = (HIP_VISIBLE, "ROCR_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "GPU_DEVICE_ORDINAL")
DRM = Path("/sys/class/drm")
KFD_NODES = Path("/sys/class/kfd/kfd/topology/nodes")
# PyTorch's ROCm builds for Linux carry RDNA2 code only for gfx1030; the other RDNA2 chips (RX 6700, 6600, 6500) run it.
GFX1030, RDNA2 = 100300, range(100300, 100307)


def _refusal(refused: pathcheck.Refused, gone: str, gone_code: str = "not_found") -> EngineError:
    if refused.key == pathcheck.MISSING:
        return EngineError(gone_code, gone, str(refused))
    return EngineError("bad_request", pathcheck.said(refused.key, t), str(refused), reason=refused.key)


def refused(refusal: pathcheck.Refused) -> EngineError:
    """A refusal outside the checks of a request, such as a path another program would read as another file, as the
    error a person reads."""
    return _refusal(refusal, t("path.no_folder"))


def _given(value: Any, what: str) -> Path:
    if not isinstance(value, (str, Path)) or not str(value):
        raise EngineError("bad_request", f"'{what}' must be a file path")
    return Path(value).absolute()


def input_file(value: Any, what: str, gone: str, gone_code: str = "not_found") -> Path:
    """A file a request names, which the system opens as a file; ``gone`` is the sentence for nothing there."""
    path = _given(value, what)
    try:
        return pathcheck.existing_file(path)
    except pathcheck.Refused as refusal:
        raise _refusal(refusal, gone, gone_code) from None


def input_folder(value: Any, what: str, gone: str) -> Path:
    path = _given(value, what)
    try:
        return pathcheck.existing_folder(path)
    except pathcheck.Refused as refusal:
        raise _refusal(refusal, gone) from None


def output_file(value: Any, what: str) -> Path:
    """A full path a request names to write to: its folder is there and the system keeps the name."""
    if not isinstance(value, (str, Path)) or not Path(value).is_absolute():
        raise EngineError("bad_request", f"'{what}' must be an absolute file path")
    try:
        return pathcheck.new_file(value)
    except pathcheck.Refused as refusal:
        raise _refusal(refusal, t("path.no_folder")) from None


def plain(path: str | PurePath) -> str:
    """``path`` in the form another program reads as the same file, or the sentence why there is none."""
    try:
        return pathcheck.plain(path)
    except pathcheck.Refused as refusal:
        raise refused(refusal) from None


def arguments(command: list[Any]) -> list[Any]:
    return [plain(part) if isinstance(part, PurePath) else part for part in command]


def load_runtime(path: str | Path) -> dict[str, Any]:
    with Path(path).open("rb") as fh:
        return tomllib.load(fh)


def runtime_path(runtime: dict[str, Any], section: str, key: str) -> Path | None:
    value = runtime.get(section, {}).get(key)
    return Path(value).absolute() if value else None


def applio_dir(runtime: dict[str, Any]) -> Path | None:
    return runtime_path(runtime, "paths", "applio")


def runtime_root(runtime: dict[str, Any]) -> Path | None:
    given = runtime_path(runtime, "paths", "root")
    if given:
        return given
    applio = applio_dir(runtime)
    if applio:
        return applio.parent
    model = runtime_path(runtime, "paths", "omnivoice_model")
    if model:
        return model.parent.parent
    engine = runtime_path(runtime, "python", "engine")
    return engine.parents[3] if engine and len(engine.parents) > 3 else None


def rvc_python(runtime: dict[str, Any]) -> Path | None:
    return runtime_path(runtime, "python", "rvc")


def backend(runtime: dict[str, Any]) -> str:
    """``cuda``, ``rocm``, ``xpu``, ``mps`` or ``cpu``; setup before 0.11.0 wrote AMD as ``cuda`` + vendor ``amd``."""
    name = str(runtime.get("device", {}).get("backend", "cuda")).lower()
    return "rocm" if name == "cuda" and vendor(runtime) == "amd" else name


def vendor(runtime: dict[str, Any]) -> str:
    """``nvidia``, ``amd``, ``intel``, ``apple`` or ``""``."""
    return str(runtime.get("device", {}).get("vendor", "")).lower()


def cpu_fallback(runtime: dict[str, Any]) -> list[str]:
    """``[device] cpu_fallback``: what setup put on the CPU although it found an Intel GPU."""
    parts = runtime.get("device", {}).get("cpu_fallback", [])
    return [str(p) for p in parts] if isinstance(parts, list) else []


def gpu(runtime: dict[str, Any]) -> bool:
    """A graphics card with memory of its own: not Apple silicon, whose GPU shares the RAM."""
    return backend(runtime) in GPU_BACKENDS


def torch_device(runtime: dict[str, Any]) -> str:
    return worker_kit.torch_device(backend(runtime))


def skip_miopen_timing(runtime: dict[str, Any], environ: MutableMapping[str, str] = os.environ) -> None:
    if backend(runtime) == "rocm":
        environ.setdefault(MIOPEN_FIND_MODE, MIOPEN_FIND_WITHOUT_TIMING)


def run_rdna2_as_gfx1030(
    runtime: dict[str, Any], environ: MutableMapping[str, str] = os.environ, nodes: Path = KFD_NODES
) -> None:
    """Linux: an RX 6000 card other than the 6800 and 6900 runs PyTorch's gfx1030 code, unless set already."""
    if backend(runtime) != "rocm" or not sys.platform.startswith("linux") or HSA_OVERRIDE in environ:
        return
    cards = [v for v in _gfx_versions(nodes) if v]
    if cards and all(v in RDNA2 for v in cards) and any(v != GFX1030 for v in cards):
        environ[HSA_OVERRIDE] = "10.3.0"


def _hip_cards() -> list[tuple[str, str]]:
    script = Path(__file__).with_name("hip_cards.py")
    try:
        out = subprocess.run(
            [sys.executable, "-I", str(script)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=True,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return [(str(name), str(address)) for name, address in json.loads(out)]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        log.warning("AMD's runtime did not list its cards: %s", exc)
        return []


def _card_key(name: str) -> str:
    return " ".join(re.sub(r"\((?:r|tm)\)|[®™]", " ", name.casefold()).split())


def _amd_memory(drm: Path) -> dict[str, int]:
    """The video memory of each AMD chip the Linux driver lists, by its PCI address."""
    found = {}
    for device in drm.glob("card[0-9]*/device"):
        try:
            if (device / "vendor").read_text(encoding="ascii").strip() == "0x1002":
                memory = int((device / "mem_info_vram_total").read_text(encoding="ascii"))
                found[device.resolve().name] = memory
        except (OSError, ValueError):
            continue
    return found


def show_only_the_amd_card(
    runtime: dict[str, Any],
    environ: MutableMapping[str, str] = os.environ,
    cards: Callable[[], list[tuple[str, str]]] = _hip_cards,
    drm: Path = DRM,
) -> None:
    """PyTorch takes the first AMD chip, which can be the one inside the processor; it has no code for that one, and
    AMD's runtime crashes. Only the card setup chose stays visible, unless the cards are limited already."""
    if backend(runtime) != "rocm" or any(name in environ for name in AMD_VISIBLE):
        return
    if sys.platform == "win32":
        found = cards()
        wanted = _card_key(str(runtime.get("device", {}).get("name", "")))
        fits = [_card_key(name) == wanted for name, _ in found]
    else:  # the name in runtime.toml can be the other chip's here
        memory = _amd_memory(drm)
        if len(memory) < 2:
            return
        found = cards()
        most = max(memory.values())
        fits = [memory.get(address) == most for _, address in found]
    if len(found) < 2:
        return
    if True not in fits:
        log.warning("AMD's runtime lists %s, not the card setup chose", found)
        return
    environ[HIP_VISIBLE] = str(fits.index(True))
    log.info("AMD cards %s: the models see only number %s", found, environ[HIP_VISIBLE])


def _gfx_versions(nodes: Path) -> list[int]:
    """The chip of each device the AMD kernel driver lists, as gfx_target_version (0 for a processor)."""
    versions = []
    for properties in sorted(nodes.glob("*/properties")):
        try:
            lines = properties.read_text(encoding="ascii").splitlines()
            versions.extend(int(line.split()[1]) for line in lines if line.startswith("gfx_target_version "))
        except (OSError, ValueError):
            continue
    return versions


@dataclass(frozen=True)
class DataDir:
    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root))

    @property
    def voices(self) -> Path:
        return self.root / "voices"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    @property
    def takes(self) -> Path:
        return self.root / "takes"

    @property
    def tracks(self) -> Path:
        return self.root / "tracks"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    def voice(self, voice_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", voice_id or ""):
            raise EngineError("bad_request", f"invalid voice id {voice_id!r}")
        return self.voices / voice_id

    def reference(self, voice_id: str) -> Path:
        return self.voice(voice_id) / "reference.wav"

    def rvc_model(self, voice_id: str) -> tuple[Path, Path]:
        d = self.voice(voice_id) / "rvc"
        return d / "model.pth", d / "model.index"

    def ensure(self) -> None:
        for d in (self.voices, self.outputs, self.tmp):
            d.mkdir(parents=True, exist_ok=True)


def data_dir(ctx: Any) -> DataDir:
    return DataDir(Path(ctx.data_dir).absolute())
