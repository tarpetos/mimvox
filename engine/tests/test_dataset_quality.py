import numpy as np
import pytest
from mimvox_engine.dataset import quality

SR = 48000


@pytest.mark.parametrize(
    ("seconds", "expected_s", "verdict", "tips"),
    [
        (8.0, None, "ok", []),
        (8.0, 30.0, "warn", ["Very short take: read the whole text for the best result"]),
        (12.0, 30.0, "warn", ["Shorter than expected: did you read the whole text?"]),
        (2.0, None, "bad", ["This recording is empty or too short."]),
        (2.0, 30.0, "bad", ["Too short: this take is only a few seconds, please read the whole text"]),
    ],
)
def test_a_tip_speaks_of_the_text_only_where_somebody_read_one(seconds, expected_s, verdict, tips):
    t = np.arange(int(SR * seconds)) / SR
    noise = 0.0001 * np.random.default_rng(1).standard_normal(len(t))
    y = (0.2 * np.sin(2 * np.pi * 220 * t) * ((t % 0.8) < 0.6) + noise).astype(np.float32)
    checked = quality.check_array(y, SR, expected_s)
    assert (checked["verdict"], checked["issues"]) == (verdict, tips)
