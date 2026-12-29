# Sources of the tour

The tour of the app at `site/docs/tour.html` is built from these files. `site/docs/tour-data/tour.json` and the pictures
in `site/docs/tour-data/shots/` are generated from them; do not edit those by hand.

- `spec/*.json`: one file per part of the app. Each has `screens` (a scene of the app with numbered pins) and `paths`
  (a task as a list of steps).
- `order.json`: the app version the texts were checked against, and the order of the paths.

A pin or a step points at a control by its key or name in the scene, as `mimvox --scene <name> --tree out.json` gives
them, so a box is never typed by hand: `"key"`, `"glob*"` (every match), `"~regex"` (the first match, for a repeated
row), `"=Name"`, `"n~regex"` on names, a list of these (their union), or `[x, y, w, h]` where nothing else works. The
pictures come from `mimvox --scene <name> --snap out.png --size 1320x820`. A scene named `<name>.low`, `.mid` or `.end`
is the same scene rendered in a taller window and cut to one window's height, for a page longer than the window.

A pin has `what` (one or two sentences) and either `more` (an article and heading of `site/docs`) or `go` (another
screen). The script that builds the tour from these files is not in the repository yet; it will be an xtask next to
`cargo xtask shots`.
