"use strict";

// Google indexed the github.io copy instead of hevlich.com despite the canonical link.
if (location.hostname === "tarpetos.github.io") location.replace("https://hevlich.com" + location.pathname + location.search + location.hash);

const CHECKED_AGAINST = "0.15.0";

const GROUPS = [
  ["Start here", [
    ["requirements", "What you need"],
    ["install", "Install Mimvox and run setup"],
    ["first-voice", "Make your first voice"],
    ["window", "The window at a glance"],
    ["updates", "Updates, repair and moving the install"],
  ]],
  ["Make a voice", [
    ["record", "Record your voice"],
    ["existing-recordings", "Make a voice from recordings you have"],
    ["recording-quality", "Get a clean recording"],
    ["voices", "Manage voices and reference clips"],
    ["train", "Train a voice"],
    ["import-voice-model", "Import an RVC or Applio model"],
    ["design", "Design a new voice from a description"],
  ]],
  ["Speak", [
    ["speak", "Turn text into speech"],
    ["voice-models", "Choose a voice model"],
    ["speech-marks", "Speech marks: laugh, whisper, slow"],
    ["normox", "Numbers, dates and units as words"],
    ["other-languages", "Speak another language"],
    ["word-stress", "Word stress in Ukrainian, Russian and Belarusian"],
    ["queue", "The queue"],
    ["results", "Results, the player and export"],
  ]],
  ["Books", [
    ["books", "Make an audiobook"],
    ["character-voices", "Character voices in a book"],
  ]],
  ["Video and audio", [
    ["edit", "Edit: what it does and which files it takes"],
    ["dub-video", "Translate and dub a video"],
    ["convert-respeak", "Convert a voice or re-speak a recording"],
    ["subtitles", "Add subtitles to a video"],
    ["studio", "Studio: change voices, music and effects"],
  ]],
  ["Paid work", [
    ["commercial-mode", "Commercial mode and the license"],
    ["cloud", "Make long jobs in the Mimvox cloud"],
    ["ai-mark", "The mark in generated speech and Check a file"],
  ]],
  ["Other programs and computers", [
    ["api", "The local API"],
    ["mcp", "Use Mimvox from Claude and other AI assistants"],
    ["server", "Run Mimvox without the window, on a server or in Docker"],
    ["helpers", "More computers for the same work"],
  ]],
  ["When something goes wrong", [
    ["troubleshooting", "Problems and fixes"],
    ["quality-tips", "Make the voice sound more like you"],
    ["data-folder", "Your data folder, backups and logs"],
    ["consent-privacy", "Consent, privacy and what the app sends"],
    ["faq", "Common questions"],
  ]],
];

const PAGES = GROUPS.flatMap(([group, pages]) => pages.map(([slug, title]) => ({ slug, title, group })));
const here = document.body.dataset.page;

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function slugOf(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function drawSide() {
  const side = document.getElementById("side");
  if (!side) return;
  side.replaceChildren();
  for (const [group, pages] of GROUPS) {
    side.append(el("h2", {}, group));
    for (const [slug, title] of pages) {
      const link = el("a", { href: slug }, title);
      if (slug === here) link.setAttribute("aria-current", "page");
      side.append(link);
    }
  }
  const current = side.querySelector("[aria-current]");
  if (current) side.scrollTop = current.offsetTop - side.clientHeight / 2;
}

function drawCrumbAndPager() {
  const at = PAGES.findIndex((page) => page.slug === here);
  const article = document.querySelector("article");
  if (at < 0 || !article) return;
  article.prepend(el("p", { class: "crumb" }, el("a", { href: "./" }, "Docs"), " / " + PAGES[at].group));
  const pager = el("div", { class: "pager" });
  const before = PAGES[at - 1];
  const after = PAGES[at + 1];
  if (before) pager.append(el("a", { href: before.slug }, el("small", {}, "Before this"), before.title));
  if (after) pager.append(el("a", { href: after.slug, class: "fwd" }, el("small", {}, "Next"), after.title));
  article.after(pager, el("p", { class: "stuck" },
    "Still stuck? Ask on ", el("a", { href: "https://discord.gg/Vkcd8dRpQe" }, "Discord"),
    " or in ", el("a", { href: "https://github.com/tarpetos/mimvox/discussions" }, "Discussions"),
    ", or ", el("a", { href: "https://github.com/tarpetos/mimvox/issues/new/choose" }, "report a bug"), "."));
}

function drawToc() {
  const toc = document.getElementById("toc");
  const heads = [...document.querySelectorAll("article h2, article h3")];
  for (const head of heads) {
    if (!head.id) head.id = slugOf(head.textContent);
    if (here !== "index") head.append(el("a", { class: "anchor", href: "#" + head.id, "aria-label": "Link to this section" }, "#"));
  }
  if (!toc || heads.length < 2) return;
  toc.append(el("h2", {}, "On this page"));
  const links = new Map();
  for (const head of heads) {
    const link = el("a", { href: "#" + head.id }, head.firstChild.textContent);
    if (head.tagName === "H3") link.className = "sub";
    links.set(head, link);
    toc.append(link);
  }
  const watch = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      for (const link of links.values()) link.classList.remove("on");
      links.get(entry.target).classList.add("on");
    }
  }, { rootMargin: "-80px 0px -70% 0px" });
  heads.forEach((head) => watch.observe(head));
}

let sections = null;

async function loadSections() {
  const pages = await Promise.all(PAGES.map(async (page) => {
    try {
      const answer = await fetch(page.slug);
      if (!answer.ok) return [];
      const doc = new DOMParser().parseFromString(await answer.text(), "text/html");
      const article = doc.querySelector("article");
      if (!article) return [];
      const found = [];
      let now = { ...page, head: "", id: "", text: "" };
      for (const node of article.children) {
        if (node.tagName === "H1") continue;
        if (node.tagName === "H2" || node.tagName === "H3") {
          found.push(now);
          now = { ...page, head: node.textContent.trim(), id: node.id || slugOf(node.textContent), text: "" };
        } else {
          const spaced = doc.createElement("div");
          spaced.innerHTML = node.outerHTML.replace(/<\/(td|th|li|p|pre|summary|figcaption|h3|h4)>/g, " $&");
          now.text = (now.text + " " + spaced.textContent).replace(/\s+/g, " ").trim();
        }
      }
      found.push(now);
      return found;
    } catch {
      return [];
    }
  }));
  return pages.flat();
}

function find(query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const hits = [];
  for (const part of sections) {
    const title = part.title.toLowerCase();
    const head = part.head.toLowerCase();
    const text = part.text.toLowerCase();
    let score = 0;
    for (const word of words) {
      const inTitle = title.includes(word);
      const inHead = head.includes(word);
      const where = text.indexOf(word);
      if (!inTitle && !inHead && where < 0) { score = 0; break; }
      score += (inTitle ? 6 : 0) + (inHead ? 8 : 0) + (where >= 0 ? 2 : 0);
      if (!part.head && inTitle) score += 4;
    }
    if (score) hits.push({ part, score });
  }
  return hits.sort((a, b) => b.score - a.score).slice(0, 8).map((hit) => hit.part);
}

function snippet(part, words) {
  const low = part.text.toLowerCase();
  let at = -1;
  for (const word of words) { at = low.indexOf(word); if (at >= 0) break; }
  const from = Math.max(0, at - 50);
  const cut = (from ? "…" : "") + part.text.slice(from, from + 150).trim() + (part.text.length > from + 150 ? "…" : "");
  const small = el("small", {});
  const pattern = new RegExp("(" + words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
  for (const piece of cut.split(pattern)) {
    if (!piece) continue;
    small.append(words.includes(piece.toLowerCase()) ? el("mark", {}, piece) : piece);
  }
  return small;
}

function drawSearch() {
  const box = document.querySelector(".search");
  if (!box) return;
  const input = el("input", { type: "search", placeholder: "Search the docs", "aria-label": "Search the docs", autocomplete: "off" });
  const list = el("ul", { class: "hits", hidden: "" });
  box.append(input, list);
  let on = -1;
  let loading = false;
  let failed = false;

  const show = () => {
    const query = input.value.trim();
    on = -1;
    if (!query) { list.hidden = true; return; }
    if (!sections) {
      list.replaceChildren(el("li", { class: "none" }, failed ? "The search could not load the pages. Reload to try again." : "Loading the pages…"));
      list.hidden = false;
      return;
    }
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const found = find(query);
    list.replaceChildren(...(found.length ? found.map((part) => {
      const link = el("a", { href: part.slug + (part.id ? "#" + part.id : "") }, part.head || part.title);
      if (part.head) link.append(el("small", {}, part.title));
      link.append(snippet(part, words));
      return el("li", {}, link);
    }) : [el("li", { class: "none" }, "Nothing found. Try another word, or ask on Discord.")]));
    list.hidden = false;
  };

  input.addEventListener("focus", async () => {
    if (sections || loading) return;
    loading = true;
    const found = await loadSections();
    loading = false;
    failed = !found.length;
    if (found.length) sections = found;
    show();
  });
  list.addEventListener("click", (event) => { if (event.target.closest("a")) list.hidden = true; });
  input.addEventListener("input", show);
  input.addEventListener("keydown", (event) => {
    const links = [...list.querySelectorAll("a")];
    if (event.key === "Escape") { list.hidden = true; input.blur(); return; }
    if (event.key === "Enter" && links.length) { list.hidden = true; location.href = links[Math.max(on, 0)].href; return; }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    if (!links.length) return;
    on = (on + (event.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
    links.forEach((link, index) => link.classList.toggle("on", index === on));
    links[on].scrollIntoView({ block: "nearest" });
  });
  document.addEventListener("click", (event) => { if (!box.contains(event.target)) list.hidden = true; });
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) { event.preventDefault(); input.focus(); }
  });
}

function drawTourBack() {
  const key = "mimvox-tour-back";
  const url = new URL(location.href);
  let spot = url.searchParams.get("tour");
  try {
    if (spot !== null) {
      sessionStorage.setItem(key, spot);
      url.searchParams.delete("tour");
      history.replaceState(null, "", url);
    } else if (here === "tour") {
      sessionStorage.removeItem(key);
    } else {
      spot = sessionStorage.getItem(key);
    }
  } catch {}
  if (here === "tour" || spot === null || !/^[a-z0-9-]*(\/\d+)?$/.test(spot)) return;
  const close = el("button", { type: "button", "aria-label": "Hide this button" }, "\u00d7");
  const bar = el("div", { class: "tourback" }, el("a", { href: "tour" + (spot ? "#" + spot : "") }, "Back to the tour"), close);
  close.addEventListener("click", () => {
    bar.remove();
    try { sessionStorage.removeItem(key); } catch {}
  });
  document.body.append(bar);
}

drawSide();
drawTourBack();
drawCrumbAndPager();
drawToc();
drawSearch();
const menu = document.querySelector(".menu");
if (menu && document.getElementById("side")) {
  const open = (on) => {
    document.body.classList.toggle("open", on);
    menu.setAttribute("aria-expanded", String(on));
  };
  menu.setAttribute("aria-controls", "side");
  open(false);
  menu.addEventListener("click", () => open(!document.body.classList.contains("open")));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") open(false); });
}
for (const node of document.querySelectorAll("[data-checked]")) node.textContent = "Checked against Mimvox " + CHECKED_AGAINST;
