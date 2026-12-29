"""Checks the articles of site/docs: python tools/docs/check.py [slug ...]. Exit code 1 when something is wrong."""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "site/docs"
SITE_PAGES = {"commercial", "mark", "privacy", "app-store-support", ""}
VOID = {"meta", "link", "img", "br", "hr", "input"}
SHELL = (
    '<link rel="stylesheet" href="docs.css">',
    '<script src="docs.js" defer></script>',
    'id="side"',
    'id="toc"',
    "data-checked",
)

problems: list[str] = []


class Page(HTMLParser):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        self.ids: list[str] = []
        self.links: list[str] = []
        self.images: list[dict[str, str | None]] = []
        self.meta: dict[str, str | None] = {}
        self.stack: list[str] = []
        self.inside = ""
        self.h1 = ""
        self.title = ""
        self.body_page: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"] or "")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"] or "")
        if tag == "img":
            self.images.append(a)
        if tag in {"h1", "title"}:
            self.inside = tag
        if tag == "body":
            self.body_page = a.get("data-page")
        if tag == "link" and a.get("rel") == "canonical":
            self.meta["canonical"] = a.get("href")
        if tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == self.inside:
            self.inside = ""
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        elif tag in self.stack:
            problems.append(f"{self.name}: </{tag}> closes over an open <{self.stack[-1]}>")
            while self.stack and self.stack.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        if self.inside == "h1":
            self.h1 += data
        if self.inside == "title":
            self.title += data


def check_link(link: str, page: Page, pages: dict[str, tuple[Page, str]], manifest: dict[str, str]) -> str:
    if link.startswith(("https://", "mailto:")):
        return ""
    if link.startswith("http://"):
        return "" if "localhost" in link or "127.0.0.1" in link else f"http link {link}"
    target, _, anchor = link.partition("#")
    if target.startswith("../"):
        return "" if target[3:] in SITE_PAGES else f"link {link}: no such page of the site"
    if target in {"./", ""}:
        missing = anchor and not target and anchor not in page.ids
        return f"link {link}: no such id on this page" if missing else ""
    if target not in manifest:
        return f"link {link}: no such page of the docs"
    if anchor and target in pages and anchor not in pages[target][0].ids:
        return f"link {link}: {target} has no id {anchor!r}"
    return ""


def check_page(slug: str, pages: dict[str, tuple[Page, str]], manifest: dict[str, str]) -> list[str]:
    page, text = pages[slug]
    found = []
    title = manifest[slug]
    if page.h1.strip() != title:
        found.append(f"h1 is {page.h1.strip()!r}, the list in docs.js says {title!r}")
    if page.title.strip() != f"{title} | Mimvox docs":
        found.append(f"<title> is {page.title.strip()!r}")
    if page.body_page != slug:
        found.append(f"body data-page is {page.body_page!r}")
    url = f"https://hevlich.com/mimvox/docs/{slug}"
    if page.meta.get("canonical") != url or page.meta.get("og:url") != url:
        found.append("canonical or og:url is not " + url)
    if page.meta.get("og:title") != title:
        found.append("og:title differs from the title")
    description = page.meta.get("description") or ""
    if not 50 <= len(description) <= 170:
        found.append(f"description has {len(description)} characters, wanted 50 to 170")
    if description != page.meta.get("og:description"):
        found.append("og:description differs from description")
    found += [f"id {i!r} is used twice" for i in sorted({i for i in page.ids if page.ids.count(i) > 1})]
    if page.stack:
        found.append(f"tags left open: {page.stack}")
    found += [said for said in (check_link(link, page, pages, manifest) for link in page.links) if said]
    for image in page.images:
        src = image.get("src") or ""
        if src == "../icon.png":
            continue
        if not src.startswith("../screenshots/") or not (REPO / "docs/screenshots" / src[15:]).is_file():
            found.append(f"image {src}: not a file of docs/screenshots")
        if not image.get("alt"):
            found.append(f"image {src}: no alt text")
    if "\u2014" in text:
        found.append("has an em dash")
    found += [f"the shell lacks {needed}" for needed in SHELL if needed not in text]
    if 'id="see-also"' not in text:
        found.append("no See also section")
    return found


def main() -> None:
    manifest = dict(re.findall(r'\["([a-z0-9-]+)", "([^"]+)"\]', (DOCS / "docs.js").read_text()))
    wanted = sys.argv[1:] or sorted(manifest)
    pages = {}
    for slug in sorted(manifest):
        path = DOCS / f"{slug}.html"
        if not path.is_file():
            if slug in wanted:
                problems.append(f"{slug}: the file is missing")
            continue
        page = Page(slug)
        text = path.read_text()
        page.feed(text)
        pages[slug] = (page, text)
    for slug in wanted:
        if slug in pages:
            problems.extend(f"{slug}: {said}" for said in check_page(slug, pages, manifest))
    print("\n".join(problems) if problems else f"ok: {len([s for s in wanted if s in pages])} pages")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
