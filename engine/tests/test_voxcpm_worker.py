import ast
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from mimvox_engine import backends

WORKER = Path(backends.__file__).with_name("voxcpm_worker.py")


def worker_function(name):
    tree = ast.parse(WORKER.read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    space = {"json": json}
    exec(compile(tree, str(WORKER), "exec"), space)
    return space[name]


def test_the_weights_are_read_from_a_map_of_the_file(tmp_path, monkeypatch):
    halves = np.array([[1.5, -2.0], [0.25, 8.0]], np.float16)
    whole = np.array([3.0, 4.5, -1.0], np.float32)
    header = json.dumps(
        {
            "__metadata__": {"format": "pt"},
            "whole": {"dtype": "F32", "shape": [3], "data_offsets": [8, 20]},
            "halves": {"dtype": "F16", "shape": [2, 2], "data_offsets": [0, 8]},
        }
    ).encode()
    path = tmp_path / "model.safetensors"
    path.write_bytes(len(header).to_bytes(8, "little") + header + halves.tobytes() + whole.tobytes())
    torch = SimpleNamespace(
        bfloat16=np.dtype("u2"), float16=np.dtype("f2"), float32=np.dtype("f4"), frombuffer=np.frombuffer
    )
    monkeypatch.setitem(sys.modules, "torch", torch)

    weights = worker_function("mapped_weights")(path)

    assert set(weights) == {"halves", "whole"}
    np.testing.assert_array_equal(weights["halves"], halves)
    np.testing.assert_array_equal(weights["whole"], whole)
    assert not weights["whole"].flags.owndata
