"""Prints the name and the PCI address of each card that AMD's runtime lists, in its order, as a JSON list of pairs.

A program of its own: the runtime reads HIP_VISIBLE_DEVICES once per process, and may crash beside a second AMD chip."""

import ctypes
import importlib.util
import json
from pathlib import Path

# The Windows builds bring the runtime in a package of its own, the Linux builds in torch itself.
RUNTIMES = (("_rocm_sdk_core", "bin/amdhip64_*.dll"), ("torch", "lib/libamdhip64.so*"))


def cards(hip):
    count = ctypes.c_int()
    if hip.hipGetDeviceCount(ctypes.byref(count)) != 0:
        return []
    return [[_text(hip.hipDeviceGetName, i), _text(hip.hipDeviceGetPCIBusId, i)] for i in range(count.value)]


def _text(ask, i):
    answer = ctypes.create_string_buffer(256)
    return answer.value.decode("utf-8", "replace") if ask(answer, len(answer), i) == 0 else ""


def runtime():
    for package, pattern in RUNTIMES:
        spec = importlib.util.find_spec(package)
        for folder in (spec.submodule_search_locations or []) if spec else []:
            found = sorted(Path(folder).glob(pattern))
            if found:
                return found[0]
    raise FileNotFoundError("this PyTorch has no AMD runtime")


if __name__ == "__main__":
    print(json.dumps(cards(ctypes.CDLL(str(runtime())))))
