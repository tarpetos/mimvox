# Sources of the tour

The tour of the app at `site/docs/tour.html` is built from these files. `site/docs/tour-data/tour.json` and the pictures
in `site/docs/tour-data/shots/` are generated from them; do not edit those by hand.

- `spec/*.json`: one file per part of the app. Each has `screens` (a scene of the app with numbered pins) and `paths`
  (a task as a list of steps).
- `order.json`: the app version the texts were checked against, the order of the paths, and under `tall` the scenes
  rendered in a taller window: the window's height and how far down the page the picture starts.

A pin or a step points at a control by its key or name in the scene, as `mimvox --scene <name> --tree out.json` gives
them, so a box is never typed by hand: `"key"`, `"glob*"` (every match), `"~regex"` (the first match, for a repeated
row), `"=Name"`, `"n~regex"` on names, a list of these (their union), or `[x, y, w, h]` where nothing else works. The
pictures come from `mimvox --scene <name> --snap out.png --size 1320x820`. A scene named `<name>.low`, `.mid` or `.end`
is the same scene rendered in a taller window and cut to one window's height, for a page longer than the window.

A pin has `what` (one or two sentences) and either `more` (an article and heading of `site/docs`) or `go` (another
screen).

## Build it

`tools/docs/tour.py` builds the tour. It needs the built app (`cargo build --release`), `ffmpeg` and `cwebp`, and
renders the scenes into `target/tour`:

- `python tools/docs/tour.py scenes [word]` lists the app's scenes, and `dump <scene>` a scene's controls with their
  keys, names and boxes.
- `python tools/docs/tour.py check docs/tour/spec/<file>.json` checks one file: every selector finds a control, every
  control of the screen has a pin, every `more` and `go` leads somewhere, every label in bold is a text of the app.
- `python tools/docs/tour.py overlay docs/tour/spec/<file>.json <screen or path id> <folder>` draws the pins on the
  picture, to look at.
- `python tools/docs/tour.py render` renders every scene again, after a change to the app.
- `python tools/docs/tour.py build` checks everything and writes `tour.json` and the pictures.

Render on Linux or Windows, as `cargo xtask shots` is. On macOS the app does not draw the window's buttons, so the top
bar of every picture and the boxes on it come out different.

`python tools/docs/check.py` checks the articles (links, headings, the list in `docs.js`), and
`python tools/docs/serve.py` serves the site at `http://localhost:8791/mimvox/docs/` as the live site does.

These scripts stay Python: they are the writers' tools, run for each release and shipped to nobody.
