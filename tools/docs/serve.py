"""Serves the site as hevlich.com/mimvox does, before it is published: python tools/docs/serve.py [port]."""

import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAPS = [
    ("/mimvox/screenshots/", REPO / "docs/screenshots"),
    ("/mimvox/samples/", REPO / "docs/samples"),
    ("/mimvox/", REPO / "site"),
    ("/mimvox/", REPO / "docs/media"),
]


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        path = path.split("?", 1)[0].split("#", 1)[0]
        if path == "/mimvox/icon.png":
            return str(REPO / "tools/release/icons/icon_256x256.png")
        for prefix, folder in MAPS:
            if not path.startswith(prefix):
                continue
            target = (folder / path[len(prefix) :]).resolve()
            if folder.resolve() not in [target, *target.parents]:
                continue
            if target.is_dir():
                target /= "index.html"
            if target.is_file():
                return str(target)
            if target.with_suffix(".html").is_file():
                return str(target.with_suffix(".html"))
        return str(REPO / "site" / "__missing__")

    def do_GET(self) -> None:
        if self.path in {"/", "/mimvox", "/mimvox/docs"}:
            self.send_response(302)
            self.send_header("Location", "/mimvox/docs/")
            self.end_headers()
            return
        super().do_GET()

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
    print(f"http://localhost:{port}/mimvox/docs/")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
