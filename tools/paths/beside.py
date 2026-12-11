"""What oracle.py says about the folders of other runs, tried on this computer.

    python beside.py --view <program>

Four runs at once in one folder must each end as a run alone does. The folder of an oracle that is still going must
not count as left behind, and must once that oracle is killed.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

import oracle

ORACLE = str(Path(__file__).with_name("oracle.py"))


def left(parent: str) -> int:
    return subprocess.run([sys.executable, ORACLE, "--leftovers", "--dir", parent], check=False).returncode


def ended(asked: list[str], out: Path) -> int:
    return subprocess.run([*asked, str(out)], stdout=subprocess.DEVNULL, check=False).returncode


def hold(parent: str) -> None:
    """Makes a folder the way a run does, says which, and keeps it until this process is killed."""
    system: oracle.Windows | oracle.Posix = oracle.Windows() if oracle.WINDOWS else oracle.Posix()
    print(oracle.born(system, parent)[0], flush=True)
    time.sleep(600)


def main() -> int:
    more = sys.argv[1:]
    if more[:1] == ["--hold"]:
        hold(more[1])
        return 0
    alone = 0 if "--view" in more else 4
    with tempfile.TemporaryDirectory() as parent:
        asked = [sys.executable, ORACLE, "--dir", parent, *more, "--out"]
        runs = [
            subprocess.Popen([*asked, str(Path(parent, f"{at}.json"))], stdout=subprocess.DEVNULL) for at in range(4)
        ]
        at_once = [run.wait() for run in runs]
        print(f"four runs at once ended with {at_once}: {alone} is right", flush=True)
        going = subprocess.Popen([sys.executable, __file__, "--hold", parent], stdout=subprocess.PIPE, text=True)
        folder = going.stdout.readline().strip()
        beside = [left(parent), ended(asked, Path(parent, "beside.json"))]
        print(f"beside an oracle that is going, --leftovers and a run ended with {beside}: 0 and {alone} are right")
        going.kill()
        going.communicate()
        after = [left(parent), ended(asked, Path(parent, "after.json"))]
        print(f"after it was killed, --leftovers and a run ended with {after}: 1 and 1 are right", flush=True)
        Path(folder).rmdir()
        return 0 if (at_once, beside, after, left(parent)) == ([alone] * 4, [0, alone], [1, 1], 0) else 1


if __name__ == "__main__":
    sys.exit(main())
