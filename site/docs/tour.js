"use strict";

(async () => {
  const stage = document.getElementById("stage");
  const shot = document.getElementById("shot");
  const spot = document.getElementById("spot");
  const pins = document.getElementById("pins");
  const panel = document.getElementById("panel");
  const say = document.getElementById("say");
  let data;
  try {
    const answer = await fetch("tour-data/tour.json");
    if (!answer.ok) throw new Error(String(answer.status));
    data = await answer.json();
  } catch {
    const all = document.createElement("a");
    all.href = "./";
    all.textContent = "All topics";
    panel.append("The tour could not load. Reload the page, or read the pages: ", all, ".");
    return;
  }
  const [W, H] = data.size;
  let at = null;

  function make(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    node.append(...children);
    return node;
  }

  function plain(text) {
    return text.replace(/\*\*/g, "");
  }

  function rich(text) {
    const p = make("p");
    text.split(/\*\*(.+?)\*\*/).forEach((part, i) => p.append(i % 2 ? make("strong", null, part) : part));
    return p;
  }

  function place(node, box, pad) {
    node.style.left = ((box[0] - pad) / W) * 100 + "%";
    node.style.top = ((box[1] - pad) / H) * 100 + "%";
    node.style.width = ((box[2] + 2 * pad) / W) * 100 + "%";
    node.style.height = ((box[3] + 2 * pad) / H) * 100 + "%";
  }

  function light(box) {
    stage.classList.toggle("lit", Boolean(box));
    spot.hidden = !box;
    if (!box) return;
    place(spot, box, 5);
    const scroller = stage.parentElement;
    const scale = stage.clientWidth / W;
    const left = box[0] * scale, right = (box[0] + box[2]) * scale;
    if (left < scroller.scrollLeft + 20 || right > scroller.scrollLeft + scroller.clientWidth - 20) {
      scroller.scrollLeft = Math.max(0, (left + right) / 2 - scroller.clientWidth / 2);
    }
  }

  let turn = 0;

  async function picture(src, alt) {
    const mine = ++turn;
    if (shot.getAttribute("src") !== src) {
      const next = new Image();
      next.src = src;
      await next.decode().catch(() => {});
      if (mine !== turn) return false;
      shot.src = src;
    }
    shot.alt = alt;
    return true;
  }

  function more(href) {
    const spot = at.path ? "path-" + at.path.id + "/" + (at.on + 1) : at.screen.id + (at.on === null ? "" : "/" + (at.on + 1));
    const [page, part] = href.split("#");
    return make("a", { href: page + "?tour=" + encodeURIComponent(spot) + (part ? "#" + part : "") }, "Read more");
  }

  async function showScreen(screen, on) {
    at = { screen, on };
    if (!(await picture(screen.img, "The " + screen.title + " screen of Mimvox"))) return;
    pins.replaceChildren();
    say.textContent = on === null ? screen.title + ". " + plain(screen.about) : screen.pins[on].name + ". " + plain(screen.pins[on].what);
    if (on === null) {
      panel.replaceChildren(make("h2", null, screen.title), Object.assign(rich(screen.about), { className: "about" }),
        make("p", { class: "keys" }, "Press a number on the picture, or a name below."));
    } else {
      const pin = screen.pins[on];
      const card = make("div", { class: "step" }, make("p", { class: "count" }, screen.title + " · " + (on + 1) + " of " + screen.pins.length),
        make("h2", null, pin.name), rich(pin.what));
      if (pin.go) {
        const jump = make("button", { class: "go" }, "Open that screen");
        jump.addEventListener("click", () => go(pin.go, null));
        card.append(jump);
      } else if (pin.more) {
        card.append(more(pin.more));
      }
      panel.replaceChildren(card);
    }
    const lists = make("div", { class: "steps" });
    panel.append(lists);
    let list = null, group = null;
    screen.pins.forEach((pin, i) => {
      const shape = (pin.box[2] > 140 ? " wide" : "") + (pin.box[3] > 60 ? " tall" : "");
      const dot = make("button", { class: "pin" + shape + (i === on ? " on" : ""), "aria-label": i + 1 + ". " + pin.name, "data-key": "pin-" + i }, make("b", null, String(i + 1)));
      place(dot, pin.box, 0);
      dot.addEventListener("click", () => go(screen.id, i === at.on ? null : i));
      pins.append(dot);
      if (pin.group !== group) {
        group = pin.group;
        list = make("ol");
        lists.append(make("h3", null, group), list);
      }
      const row = make("button", { "aria-pressed": String(i === on), "data-key": "row-" + i }, make("i", null, String(i + 1)), pin.name);
      row.addEventListener("click", () => go(screen.id, i === at.on ? null : i));
      list.append(make("li", i === on ? { class: "on" } : null, row));
    });
    light(on === null ? null : screen.pins[on].box);
    panel.scrollTop = 0;
  }

  async function showPath(path, on) {
    at = { path, on };
    const step = path.steps[on];
    if (!(await picture(step.img, "Mimvox at this step"))) return;
    pins.replaceChildren();
    say.textContent = "Step " + (on + 1) + " of " + path.steps.length + ". " + step.title + ". " + plain(step.text);
    const back = make("button", { "data-key": "back" }, "Back");
    const next = make("button", { class: "next", "data-key": "next" }, on + 1 < path.steps.length ? "Next" : "Start again");
    back.disabled = on === 0;
    back.addEventListener("click", () => go("path-" + path.id, on - 1));
    next.addEventListener("click", () => go("path-" + path.id, (on + 1) % path.steps.length));
    const body = make("div", { class: "step" }, make("p", { class: "count" }, "Step " + (on + 1) + " of " + path.steps.length), make("h2", null, step.title));
    step.text.split("\n").forEach((line) => body.append(rich(line)));
    if (step.more) body.append(more(step.more));
    const list = make("ol");
    path.steps.forEach((s, i) => {
      const row = make("button", { "data-key": "row-" + i }, make("i", null, String(i + 1)), s.title);
      row.addEventListener("click", () => go("path-" + path.id, i));
      list.append(make("li", i === on ? { class: "on" } : null, row));
    });
    panel.replaceChildren(body, make("div", { class: "walk" }, back, next), make("p", { class: "keys" }, "The arrow keys work too."),
      make("div", { class: "steps" }, make("h3", null, path.title), list));
    light(step.box);
  }

  function chips() {
    const fill = (id, items, current, target) => {
      const list = document.getElementById(id);
      list.replaceChildren();
      for (const item of items) {
        const chip = make("button", { "aria-pressed": String(item === current), "data-key": id + "-" + (item.id || item) }, item.title || item);
        chip.addEventListener("click", () => target(item));
        list.append(make("li", null, chip));
      }
      list.hidden = !items.length;
    };
    const area = at.screen ? at.screen.area : null;
    fill("paths", data.paths, at.path, (path) => go("path-" + path.id, 0));
    fill("areas", data.areas, area, (name) => go(data.screens.find((s) => s.area === name).id, null));
    fill("screens", data.screens.filter((s) => s.area === area), at.screen, (screen) => go(screen.id, null));
  }

  function go(id, on) {
    const hash = "#" + id + (on === null ? "" : "/" + (on + 1));
    if (location.hash === hash) draw();
    else location.hash = hash;
  }

  async function draw() {
    const [id, n] = location.hash.slice(1).split("/");
    const on = n ? Math.trunc(Number(n)) - 1 : null;
    const path = data.paths.find((p) => "path-" + p.id === id);
    const screen = data.screens.find((s) => s.id === id);
    const held = document.activeElement?.dataset?.key;
    if (path) await showPath(path, Math.min(Math.max(on || 0, 0), path.steps.length - 1));
    else if (screen) await showScreen(screen, on !== null && screen.pins[on] ? on : null);
    else await showPath(data.paths[0], 0);
    chips();
    if (!held || document.activeElement !== document.body) return;
    const same = [...document.querySelectorAll("[data-key]")].find((node) => node.dataset.key === held && !node.disabled);
    (same || document.querySelector('[data-key="next"]'))?.focus({ preventScroll: true });
  }

  addEventListener("hashchange", draw);
  addEventListener("keydown", (event) => {
    if (event.target.closest("input, textarea") || event.metaKey || event.ctrlKey || event.altKey) return;
    const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!by || !at) return;
    if (at.path) {
      const to = at.on + by;
      if (to >= 0 && to < at.path.steps.length) go("path-" + at.path.id, to);
    } else {
      const count = at.screen.pins.length;
      go(at.screen.id, at.on === null ? (by > 0 ? 0 : count - 1) : (at.on + by + count) % count);
    }
    event.preventDefault();
  });
  draw();
})();
