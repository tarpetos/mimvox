"""Builds the tour of the docs from docs/tour: site/docs/tour-data/tour.json and the pictures in shots/.

python tools/docs/tour.py scenes [word]     the app's scene names, or those containing the word
python tools/docs/tour.py dump <scene> [all]
    the controls and texts of a scene: role, key, name, box (x, y, width, height); * marks a control;
    "all" adds the layout groups that have a key
python tools/docs/tour.py check <fragment.json>
    checks one file of docs/tour/spec: selectors, controls without a pin, links, texts
python tools/docs/tour.py overlay <fragment.json> <screen or path id> <out dir>
    pictures with the pins or the steps' boxes drawn, to look at
python tools/docs/tour.py render            renders again every scene the sources use
python tools/docs/tour.py build             checks every fragment and writes tour.json and shots/

Needs the built app (target/release/mimvox, or MIMVOX_APP), ffmpeg and cwebp. Scenes are rendered into target/tour
when they are missing there; after a change to the app, run render.
"""

import fnmatch
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
ALL = REPO / "target/tour"
APP = os.environ.get("MIMVOX_APP") or str(REPO / "target/release/mimvox")
DOCS = REPO / "site/docs"
DATA = DOCS / "tour-data"
SOURCE = REPO / "docs/tour"
SIZE = (1320, 820)
BAR_HEIGHT = 56
ACTS = {
    "button",
    "slider",
    "check-box",
    "tab",
    "multiline-text-input",
    "text-input",
    "switch",
    "link",
    "radio-button",
    "menu-item",
}
BAR = [
    "version-button",
    "Voice",
    "Speak",
    "Edit",
    "Design",
    "Queue",
    "license-switch",
    "credits-tag",
    "engine-pill",
    "voice-pill",
    "pb-.*",
    "win-(min|max|close)",
]
AREAS = [
    "First start",
    "Top bar",
    "Record",
    "Train",
    "Voices",
    "Speak",
    "Book",
    "Player",
    "Edit",
    "Studio",
    "Design",
    "Queue",
    "Settings",
    "Helpers",
    "License",
    "Paid work",
]
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
FFMPEG = ["ffmpeg", "-loglevel", "error", "-y", "-i"]
ONE_FRAME = ["-frames:v", "1", "-update", "1"]

Node = dict[str, Any]
Box = list[float]

problems: list[str] = []
_ids: dict[str, set[str]] = {}
_labels: list[str] = []


def bad(where: str, what: str) -> None:
    problems.append(f"{where}: {what}")


def order() -> dict[str, Any]:
    return json.loads((SOURCE / "order.json").read_text())


def scene_names() -> list[str]:
    return subprocess.run([APP, "--list-scenes"], check=True, capture_output=True, text=True).stdout.split()


def snap(scene: str, height: int, picture: Path, tree: Path) -> None:
    env = {**os.environ, "MIMVOX_DATA": str(ALL / "data")}
    for flag, out in (("--snap", picture), ("--tree", tree)):
        subprocess.run(
            [APP, "--scene", scene, flag, str(out), "--size", f"{SIZE[0]}x{height}"],
            env=env,
            check=True,
            capture_output=True,
        )


def render(name: str) -> None:
    """Render a scene, or for a name from order.json's "tall" one window's height cut out of a taller window."""
    ALL.mkdir(parents=True, exist_ok=True)
    picture, tree = ALL / f"{name}.png", ALL / f"{name}.json"
    tall = order()["tall"].get(name)
    if not tall:
        snap(name, SIZE[1], picture, tree)
        return
    height, offset = tall
    scene = name.rpartition(".")[0]
    whole, whole_tree = ALL / f".{name}.png", ALL / f".{name}.json"
    snap(scene, height, whole, whole_tree)
    page = SIZE[1] - BAR_HEIGHT
    crops = (
        f"[0]crop={2 * SIZE[0]}:{2 * BAR_HEIGHT}:0:0[a];[0]crop={2 * SIZE[0]}:{2 * page}:0:{2 * offset}[b];[a][b]vstack"
    )
    subprocess.run(
        [*FFMPEG, str(whole), "-filter_complex", crops, *ONE_FRAME, str(picture)],
        check=True,
    )

    def move(node: Node) -> None:
        if "bounds" in node:
            x, y, w, h = node["bounds"]
            if y + h > BAR_HEIGHT:
                top, bottom = max(y, offset), min(y + h, offset + page)
                moved = [x, top - offset + BAR_HEIGHT, w, bottom - top]
                node["bounds"] = moved if bottom > top else [x, BAR_HEIGHT, 0, 0]
        for child in node.get("children", []):
            move(child)

    data = json.loads(whole_tree.read_text())
    move(data["accessibility"])
    tree.write_text(json.dumps(data))
    whole.unlink()
    whole_tree.unlink()


def nodes_of(scene: str, where: str) -> list[Node]:
    tree = ALL / f"{scene}.json"
    if not tree.exists() or not tree.with_suffix(".png").exists():
        try:
            render(scene)
        except subprocess.CalledProcessError:
            bad(where, f"no scene {scene!r} (see: tour.py scenes)")
            return []
    nodes: list[Node] = []

    def walk(node: Node) -> None:
        if "bounds" in node:
            nodes.append(
                {
                    "key": node.get("key") or "",
                    "name": node.get("name") or "",
                    "role": node.get("role") or "",
                    "box": node["bounds"],
                    "states": node.get("states") or [],
                }
            )
        for child in node.get("children", []):
            walk(child)

    walk(json.loads(tree.read_text())["accessibility"])
    return nodes


def visible(box: Box) -> bool:
    return (
        box[2] > 0
        and box[3] > 0
        and box[0] < SIZE[0]
        and box[1] < SIZE[1]
        and box[0] + box[2] > 0
        and box[1] + box[3] > 0
    )


def pick(nodes: list[Node], sel: Any, where: str) -> tuple[Box | None, str]:
    """Find a selector's box and the name of the control: the forms are listed in docs/tour/README.md."""
    if isinstance(sel, list) and sel and all(isinstance(v, (int, float)) for v in sel):
        if len(sel) != 4:
            bad(where, f"a fixed box needs four numbers: {sel}")
            return None, ""
        return [float(v) for v in sel], ""
    if isinstance(sel, list):
        boxes = [box for box in (pick(nodes, part, where)[0] for part in sel) if box]
        if not boxes:
            return None, ""
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
        return [x0, y0, round(x1 - x0, 1), round(y1 - y0, 1)], ""
    seen = [n for n in nodes if visible(n["box"])]
    if sel.startswith("="):
        hits = [n for n in seen if n["name"] == sel[1:]][:1]
    elif sel.startswith("n~"):
        hits = [n for n in seen if re.fullmatch(sel[2:], n["name"], re.DOTALL)][:1]
    elif sel.startswith("~"):
        hits = [n for n in seen if n["key"] and re.fullmatch(sel[1:], n["key"])][:1]
    elif "*" in sel:
        hits = [n for n in seen if n["key"] and fnmatch.fnmatchcase(n["key"], sel)]
    else:
        hits = [n for n in seen if n["key"] == sel][:1]
    if not hits:
        bad(where, f"nothing on the screen matches {sel!r}")
        return None, ""
    x0 = max(min(n["box"][0] for n in hits), 0)
    y0 = max(min(n["box"][1] for n in hits), 0)
    x1 = min(max(n["box"][0] + n["box"][2] for n in hits), SIZE[0])
    y1 = min(max(n["box"][1] + n["box"][3] for n in hits), SIZE[1])
    return [round(v, 1) for v in (x0, y0, x1 - x0, y1 - y0)], hits[0]["name"].split("\n")[0]


def inside(inner: Box, outer: Box) -> bool:
    cx, cy = inner[0] + inner[2] / 2, inner[1] + inner[3] / 2
    return outer[0] - 1 <= cx <= outer[0] + outer[2] + 1 and outer[1] - 1 <= cy <= outer[1] + outer[3] + 1


def link_ok(target: str) -> bool:
    slug, _, anchor = target.partition("#")
    page = DOCS / f"{slug}.html"
    if not page.is_file() or slug in {"index", "tour"}:
        return False
    if slug not in _ids:
        _ids[slug] = set(re.findall(r'\bid="([^"]+)"', page.read_text()))
    return not anchor or anchor in _ids[slug]


def label_known(label: str, names: list[str]) -> bool:
    if not _labels:
        texts = json.loads((REPO / "crates/desktop/locales/en.json").read_text()).values()
        _labels.append("\n".join(html.unescape(text) for text in texts))
    return label in _labels[0] or any(label in name for name in names)


def check_text(where: str, text: str, limit: int, names: list[str]) -> None:
    if not text.strip():
        bad(where, "the text is empty")
    if len(text) > limit:
        bad(where, f"the text has {len(text)} characters, the limit is {limit}")
    for mark, why in (
        ("\u2014", "an em dash"),
        (" \u00b7 ", "a middle dot as a separator"),
        ("!", "an exclamation mark"),
    ):
        if mark in text:
            bad(where, f"the text has {why}")
    if text.count("**") % 2:
        bad(where, "an odd number of ** in the text")
    for label in re.findall(r"\*\*(.+?)\*\*", text):
        if not label_known(label, names):
            bad(where, f"**{label}** is neither a text of the app (en.json) nor a name on this screen")


def resolve_pin(pin: Node, group: str, nodes: list[Node], names: list[str], where: str) -> Node | None:
    at = f"{where} pin {pin.get('sel')!r}"
    if "sel" not in pin or "what" not in pin:
        bad(at, "a pin needs sel and what")
        return None
    box, found = pick(nodes, pin["sel"], at)
    if not box:
        return None
    name = pin.get("name") or found
    if not name:
        bad(at, "the control has no name of its own: give the pin a name")
    if len(name) > 44:
        bad(at, f"the name {name!r} is longer than 44 characters: give the pin a shorter name")
    check_text(at, pin["what"], 340, names)
    if "more" in pin and not link_ok(pin["more"]):
        bad(at, f"more: no page or anchor {pin['more']!r} in site/docs")
    if "more" in pin and "go" in pin:
        bad(at, "a pin has more or go, not both")
    if "more" not in pin and "go" not in pin:
        bad(at, "a pin needs more (an article) or go (another screen)")
    links = {key: pin[key] for key in ("more", "go") if key in pin}
    return {"group": group, "box": box, "name": name, "what": pin["what"], **links}


def resolve_screen(screen: Node) -> Node | None:
    where = f"screen {screen.get('id')}"
    for field in ("id", "area", "title", "scene", "about", "groups"):
        if field not in screen:
            bad(where, f"no {field!r}")
            return None
    if screen["area"] not in AREAS:
        bad(where, f"area {screen['area']!r} is not one of {AREAS}")
    nodes = nodes_of(screen["scene"], where)
    names = [n["name"] for n in nodes]
    check_text(where + " about", screen["about"], 220, names)
    raw = [(group["title"], pin) for group in screen["groups"] for pin in group["pins"]]
    pins = [p for p in (resolve_pin(pin, title, nodes, names, where) for title, pin in raw) if p]
    rows = [pin["sel"][1:] for _, pin in raw if isinstance(pin.get("sel"), str) and pin["sel"].startswith("~")]
    ignore = BAR + screen.get("ignore", []) + rows
    region = screen.get("region")
    for n in nodes:
        if n["role"] not in ACTS or not visible(n["box"]) or n["box"][1] >= SIZE[1]:
            continue
        if region and not inside(n["box"], region):
            continue
        if any(re.fullmatch(r, n["key"]) or re.fullmatch(r, n["name"], re.DOTALL) for r in ignore):
            continue
        if any(inside(n["box"], p["box"]) for p in pins):
            continue
        box = [round(v) for v in n["box"]]
        bad(where, f"no pin for {n['role']} key={n['key']!r} name={n['name'][:60]!r} box={box}")
    if len(pins) > 34:
        bad(where, f"{len(pins)} pins is too many for one picture: split the screen or join controls")
    kept = {key: screen[key] for key in ("id", "area", "title", "about", "scene")}
    return {**kept, "pins": pins}


def resolve_path(path: Node) -> Node:
    where = f"path {path.get('id')}"
    steps = []
    for i, step in enumerate(path.get("steps", [])):
        at = f"{where} step {i + 1}"
        for field in ("scene", "title", "text"):
            if field not in step:
                bad(at, f"no {field!r}")
        if "scene" not in step:
            continue
        nodes = nodes_of(step["scene"], at)
        box = pick(nodes, step["sel"], at)[0] if step.get("sel") else None
        check_text(at, step.get("text", ""), 520, [n["name"] for n in nodes])
        if len(step.get("title", "")) > 48:
            bad(at, "the title is longer than 48 characters")
        if "more" in step and not link_ok(step["more"]):
            bad(at, f"more: no page or anchor {step['more']!r} in site/docs")
        more = {"more": step["more"]} if "more" in step else {}
        steps.append(
            {"scene": step["scene"], "box": box, "title": step.get("title", ""), "text": step.get("text", ""), **more}
        )
    if not 4 <= len(steps) <= 14:
        bad(where, f"{len(steps)} steps: a path has 4 to 14")
    return {"id": path["id"], "title": path["title"], "about": path.get("about", ""), "steps": steps}


def load(fragment: Path) -> tuple[list[Node], list[Node]]:
    spec = json.loads(fragment.read_text())
    screens = [r for r in (resolve_screen(s) for s in spec.get("screens", [])) if r]
    paths = [resolve_path(p) for p in spec.get("paths", [])]
    return screens, paths


def load_all() -> tuple[list[Node], list[Node]]:
    screens, paths = [], []
    for fragment in sorted((SOURCE / "spec").glob("*.json")):
        found = load(fragment)
        screens += found[0]
        paths += found[1]
    return screens, paths


def report() -> None:
    for line in problems:
        print(line)
    if problems:
        sys.exit(f"{len(problems)} problems")


def draw(scene: str, boxes: list[tuple[str, Box]], out: Path) -> None:
    steps = []
    for label, box in boxes:
        x, y, w, h = (round(v * 2) for v in box)
        steps.append(f"drawbox=x={x - 4}:y={y - 4}:w={w + 8}:h={h + 8}:color=0xffe14d@0.95:t=4")
        steps.append(
            f"drawtext=fontfile='{FONT}':text='{label}':x={max(x - 4, 0)}:y={max(y - 40, 0)}:fontsize=34:"
            "fontcolor=0x101010:box=1:boxcolor=0xffe14d@1:boxborderw=5"
        )
    subprocess.run(
        [*FFMPEG, str(ALL / f"{scene}.png"), "-vf", ",".join([*steps, "scale=1600:-1"]), *ONE_FRAME, str(out)],
        check=True,
    )
    print(out)


def dump(scene: str, everything: bool) -> None:
    nodes = nodes_of(scene, "dump")
    print(f"picture: {ALL / (scene + '.png')} (twice the size of the boxes below)")
    for n in nodes:
        named = n["name"] and n["role"] != "window"
        listed = n["role"] in ACTS or named or (n["key"] and n["role"] not in {"group", ""})
        if visible(n["box"]) and (listed or (everything and n["key"])):
            mark = "*" if n["role"] in ACTS else " "
            box = [round(v) for v in n["box"]]
            states = " ".join(n["states"])
            print(f"{mark} {n['role']:22} key={n['key']!r:38} name={n['name'][:70]!r} box={box} {states}")
    report()


def overlay(fragment: Path, wanted: str, out: Path) -> None:
    screens, paths = load(fragment)
    out.mkdir(parents=True, exist_ok=True)
    for screen in screens:
        if screen["id"] == wanted:
            boxes = [(str(i + 1), pin["box"]) for i, pin in enumerate(screen["pins"])]
            draw(screen["scene"], boxes, out / f"screen-{wanted}.png")
    for path in paths:
        if path["id"] == wanted:
            for i, step in enumerate(path["steps"]):
                boxes = [(str(i + 1), step["box"])] if step["box"] else []
                draw(step["scene"], boxes, out / f"path-{wanted}-{i + 1:02}.png")


def build() -> None:
    wanted = order()
    screens, paths = load_all()
    ids = [s["id"] for s in screens]
    path_ids = [p["id"] for p in paths]
    for extra in {i for i in ids if ids.count(i) > 1} | {i for i in path_ids if path_ids.count(i) > 1}:
        bad("build", f"the id {extra!r} is used twice")
    for screen in screens:
        for pin in screen["pins"]:
            if "go" in pin and pin["go"] not in ids:
                bad(f"screen {screen['id']}", f"go: no screen {pin['go']!r}")
    for path in paths:
        if path["id"] not in wanted["paths"]:
            bad("build", f"path {path['id']!r} is not in order.json")
    report()
    last = len(wanted["screens"])
    screens.sort(
        key=lambda s: (
            AREAS.index(s["area"]),
            wanted["screens"].index(s["id"]) if s["id"] in wanted["screens"] else last,
        )
    )
    paths.sort(key=lambda p: wanted["paths"].index(p["id"]))
    shots = DATA / "shots"
    shots.mkdir(exist_ok=True)
    used = {s["scene"] for s in screens} | {step["scene"] for p in paths for step in p["steps"]}
    for old in shots.glob("*.webp"):
        if old.stem not in used:
            old.unlink()
    for scene in sorted(used):
        webp, png = shots / f"{scene}.webp", ALL / f"{scene}.png"
        if not webp.exists() or webp.stat().st_mtime < png.stat().st_mtime:
            subprocess.run(
                ["cwebp", "-quiet", "-q", "82", "-resize", "1980", "0", str(png), "-o", str(webp)], check=True
            )
    for item in screens + [step for p in paths for step in p["steps"]]:
        item["img"] = f"tour-data/shots/{item.pop('scene')}.webp"
    result = {
        "size": SIZE,
        "version": wanted["version"],
        "areas": [a for a in AREAS if any(s["area"] == a for s in screens)],
        "screens": screens,
        "paths": paths,
    }
    (DATA / "tour.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    size = sum(f.stat().st_size for f in shots.glob("*.webp")) / 1e6
    print(
        f"{len(screens)} screens, {sum(len(s['pins']) for s in screens)} pins, {len(paths)} paths, "
        f"{sum(len(p['steps']) for p in paths)} steps, {len(used)} pictures ({size:.1f} MB)"
    )


def main() -> None:
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "scenes":
        print("\n".join(sorted(name for name in scene_names() if not args or args[0] in name)))
    elif cmd == "dump":
        dump(args[0], len(args) > 1)
    elif cmd == "check":
        screens, paths = load(Path(args[0]))
        report()
        pins, steps = sum(len(s["pins"]) for s in screens), sum(len(p["steps"]) for p in paths)
        print(f"ok: {len(screens)} screens with {pins} pins, {len(paths)} paths with {steps} steps")
    elif cmd == "overlay":
        overlay(Path(args[0]), args[1], Path(args[2]))
    elif cmd == "render":
        specs = [json.loads(fragment.read_text()) for fragment in (SOURCE / "spec").glob("*.json")]
        steps = [step for spec in specs for path in spec.get("paths", []) for step in path["steps"]]
        screens = [screen for spec in specs for screen in spec.get("screens", [])]
        for scene in sorted({item["scene"] for item in screens + steps}):
            render(scene)
    elif cmd == "build":
        build()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
