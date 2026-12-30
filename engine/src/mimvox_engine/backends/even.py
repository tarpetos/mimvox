"""An even level for the speech of a model that fades within a take and starts each take at another level."""

import numpy as np

LEVEL = 0.1  # RMS of speech, -20 dBFS
MOST = 8.0
PEAK = 0.9
STEP_S = 0.05
# In steps. The window, about 2 s wide, is longer than a word and shorter than ZONOS3-Mini's fade of up to 12 dB.
REACH, WIDTH = 30, 12


def even(x: np.ndarray, sr: int, level: float = LEVEL) -> np.ndarray:
    step = int(sr * STEP_S)
    n = len(x) // step
    if n == 0:
        return x
    power = (x[: n * step].reshape(n, step).astype(np.float64) ** 2).mean(axis=1)
    speech = power > max(1e-6, 0.01 * np.percentile(power, 95))
    if not speech.any():
        return x
    window = np.exp(-0.5 * (np.arange(-REACH, REACH + 1) / WIDTH) ** 2)

    def around(values: np.ndarray) -> np.ndarray:
        return np.convolve(np.pad(values, REACH), window, "valid")

    near = around(np.where(speech, power, 0.0)) / np.maximum(around(speech.astype(np.float64)), 1e-3)
    gain = np.clip(level / np.sqrt(np.maximum(near, 1e-9)), 1 / MOST, MOST)
    out = x * np.interp(np.arange(len(x)), (np.arange(n) + 0.5) * step, gain)
    return (out * min(1.0, PEAK / np.abs(out).max())).astype(x.dtype)
