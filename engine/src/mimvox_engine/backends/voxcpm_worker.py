"""VoxCPM2 worker (Apache-2.0): 30 languages, 48 kHz.

    python -I voxcpm_worker.py --model-dir <data>/runtime/models/voxcpm [--device cuda|xpu|cpu|mps]

Ops: see ``clone_worker.py``.
"""

import importlib.util
import json
import os
from pathlib import Path

HERE = Path(__file__).absolute().parent
_spec = importlib.util.spec_from_file_location("mimvox_clone_worker", HERE / "clone_worker.py")
common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(common)
INP, OUT = common.kit.open_channels()  # before torch: it prints, also from C code
args = common.parse_args()

STEPS = {"best": 10, "fast": 6}


def mapped_weights(path):
    # On Windows safetensors' load_file reserves twice the file's size in RAM; a read-only map reserves none.
    import numpy as np
    import torch

    data = np.memmap(path, np.uint8, "r")
    start = 8 + int.from_bytes(data[:8].tobytes(), "little")
    header = json.loads(data[8:start].tobytes())
    header.pop("__metadata__", None)
    types = {"BF16": torch.bfloat16, "F16": torch.float16, "F32": torch.float32}
    weights = {}
    for name, about in header.items():
        first, end = about["data_offsets"]
        kind = types[about["dtype"]]
        flat = torch.frombuffer(data, dtype=kind, count=(end - first) // kind.itemsize, offset=start + first)
        weights[name] = flat.reshape(about["shape"])
    return weights


def load(model_dir, device):
    import torch
    from voxcpm import VoxCPM
    from voxcpm.model import voxcpm as v1
    from voxcpm.model import voxcpm2 as v2

    if device == "xpu":
        # VoxCPM refuses any device but cuda, mps and cpu; the rest of it only moves tensors to the name it got.
        for module in (v1, v2):
            module.resolve_runtime_device = lambda *_args, **_kwargs: "xpu"
    if device == "cuda" and common.kit.model_dtype(torch, device) == torch.float16:
        for module in (v1, v2):
            module.pick_runtime_dtype = lambda *_args, **_kwargs: "float16"

    build = v2.VoxCPM2Model.__init__

    def build_small(self, config, *rest, device=None, **kwargs):
        # VoxCPM makes the weights in float32 before it reads the file: twice their size in RAM.
        dtype = v2.pick_runtime_dtype(v2.resolve_runtime_device(device, config.device), config.dtype)
        before = torch.get_default_dtype()
        torch.set_default_dtype(v2.get_dtype(dtype))
        try:
            build(self, config, *rest, device=device, **kwargs)
        finally:
            torch.set_default_dtype(before)

    v2.VoxCPM2Model.__init__ = build_small
    v2.load_file = mapped_weights

    # optimize=False: torch.compile took ~60 s at every start for a ~8 % faster generation (RTX 4070).
    return VoxCPM.from_pretrained(model_dir, load_denoiser=False, optimize=False, local_files_only=True, device=device)


def speak(model, text, lang, prompt, req):
    style = req.get("style")
    # VoxCPM2 follows a "(style)" prefix only when cloning from the audio alone, without the prompt transcript.
    extra = {"prompt_wav_path": prompt["wav"], "prompt_text": prompt["text"]} if prompt["text"] and not style else {}
    wav = model.generate(
        text=f"({style}){text}" if style else text,
        reference_wav_path=prompt["wav"],
        cfg_value=2.0,
        inference_timesteps=STEPS.get(req.get("quality"), STEPS["best"]),
        **extra,
    )
    return wav, model.tts_model.sample_rate


def design(model, text, lang, description, req):
    # VoxCPM2 reads a voice description from parentheses at the start of the text.
    description = description.replace("(", " ").replace(")", " ").strip()
    wav = model.generate(
        text=f"({description}){text}" if description else text,
        cfg_value=2.0,
        inference_timesteps=STEPS.get(req.get("quality"), STEPS["best"]),
    )
    return wav, model.tts_model.sample_rate


common.run("voxcpm", INP, OUT, args, load, speak, design=design)
os._exit(0)
