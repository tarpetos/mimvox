from __future__ import annotations

import logging
import os
import re
import tomllib
from collections.abc import MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import pathrules
from .i18n import t
from .registry import EngineError

log = logging.getLogger("mimvox.config")

MIOPEN_FIND_MODE = "MIOPEN_FIND_MODE"
MIOPEN_FIND_WITHOUT_TIMING = "FAST"


def stopped(problem: pathrules.PathProblem, what: str) -> EngineError:
    """The error for a folder of Mimvox itself that the path rules refuse. Nothing else is used in its place."""
    if problem.key == "path.list_separator":
        return EngineError("not_ready", t("path.separator", char=pathrules.LIST_SEPARATOR), f"{what}: {problem}")
    return EngineError("not_ready", t("path.bad_setting"), f"{what}: {problem}")


def env_path(name: str) -> Path | None:
    """The path in the variable ``name``, None when it holds nothing. One that cannot be used stops the caller."""
    try:
        found = pathrules.from_env(name)
    except pathrules.PathProblem as problem:
        raise stopped(problem, name) from problem
    return Path(found) if found else None


def full_path(value: object, what: str = "path") -> Path:
    """The full path a request names, as it is written; one the path rules refuse is the request's mistake."""
    if not isinstance(value, (str, Path)) or not str(value):
        raise EngineError("bad_request", f"'{what}' must be a path")
    try:
        return Path(pathrules.given(value))
    except pathrules.PathProblem as problem:
        raise EngineError("bad_request", t("path.refused"), f"{what}: {problem}") from problem


def load_runtime(path: str | Path) -> dict[str, Any]:
    with Path(path).open("rb") as fh:
        return tomllib.load(fh)


def runtime_path(runtime: dict[str, Any], section: str, key: str) -> Path | None:
    value = runtime.get(section, {}).get(key)
    if not value:
        return None
    try:
        return Path(pathrules.given(value))
    except pathrules.PathProblem as problem:
        raise stopped(problem, f"runtime.toml {section}.{key}") from problem


def applio_dir(runtime: dict[str, Any]) -> Path | None:
    return runtime_path(runtime, "paths", "applio")


def runtime_root(runtime: dict[str, Any]) -> Path | None:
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
    return str(runtime.get("device", {}).get("backend", "cuda")).lower()


def vendor(runtime: dict[str, Any]) -> str:
    """ROCm torch also uses the ``cuda`` backend: this tells ``nvidia`` from ``amd`` (else ``""``)."""
    return str(runtime.get("device", {}).get("vendor", "")).lower()


def skip_miopen_timing(runtime: dict[str, Any], environ: MutableMapping[str, str] = os.environ) -> None:
    if backend(runtime) == "cuda" and vendor(runtime) == "amd":
        environ.setdefault(MIOPEN_FIND_MODE, MIOPEN_FIND_WITHOUT_TIMING)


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
    return DataDir(Path(ctx.data_dir))
