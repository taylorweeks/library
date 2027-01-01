"use strict";
// The helpers that all the apps in the suite share: asking the app for things, hearing of changes, and the little parts of a screen.
const APP_NAMES = { studio: "T-Studio", library: "Library", "video-editor": "Video Editor", "photo-editor": "Photo Editor", "tag-editor": "Tag Editor", "clip-recorder": "Clip Recorder", recorder: "Recorder", shrinker: "Shrinker", "media-converter": "Media Converter" };
const $ = (id) => document.getElementById(id);
const root = document.documentElement, system = matchMedia("(prefers-color-scheme: dark)");
const clamp = (v, low, high) => Math.min(high, Math.max(low, v));

async function ask(kind, name, body, signal) {
  const reply = await fetch(`${BASE}${kind}/${encodeURIComponent(name)}`, { method: "POST", body, signal });
  const got = await reply.json();
  if ("problem" in got) throw new Error(got.problem);
  return got.value;
}
// api.name(...) asks the app to do something. What goes wrong is shown, and the answer is then undefined.
// What takes a while to make, like a file's little picture, waits its turn, the newest first. A window only has six requests at once: were they all
// taken by those, a click would have to wait for them.
const SLOW = new Set(["thumb", "strip", "peaks", "beats", "light", "silences"]), line_ = []; let making = 0;
const inTurn = (what) => new Promise((done, fail) => { line_.push(() => what().then(done, fail).finally(() => { making--; nextInLine(); })); nextInLine(); });
function nextInLine() { if (making < 2 && line_.length) { making++; line_.pop()(); } }
const quietly = new Proxy({}, { get: (_, name) => (...given) => { const go = () => ask("do", name, JSON.stringify(given)); return SLOW.has(name) ? inTurn(go) : go(); } });
const api = new Proxy({}, { get: (_, name) => async (...given) => {
  try { return await quietly[name](...given); } catch (e) { hint(e.message); }
} });
const upload = (name, blob) => ask("upload", name, blob);

const SHAPES = {
  add: '<path d="M12 5v14M5 12h14"/>',
  theme: '<g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></g><path class="moon" d="M20 14.5A8.3 8.3 0 0 1 9.5 4 8.3 8.3 0 1 0 20 14.5Z"/>',
  show: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
  again: '<path d="M20 11.5a8 8 0 1 0-2.3 6.2M20 5.5v6h-6"/>',
  remove: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  bin: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7M10 10.5v5.5M14 10.5v5.5"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
  play: '<path d="M8 5.5v13l10.5-6.5Z"/>', pause: '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
  undo: '<path d="M8.5 5L4.5 9l4 4M4.5 9h9a5.5 5.5 0 0 1 0 11h-3"/>', redo: '<path d="M15.5 5l4 4-4 4M19.5 9h-9a5.5 5.5 0 0 0 0 11h3"/>',
  cut: '<path d="M12 3.5v17M8.5 7.5h-3a1.5 1.5 0 0 0-1.5 1.5v6a1.5 1.5 0 0 0 1.5 1.5h3M15.5 7.5h3A1.5 1.5 0 0 1 20 9v6a1.5 1.5 0 0 1-1.5 1.5h-3"/>',
  text: '<path d="M5 7V5h14v2M12 5v14M9.5 19h5"/>', picture: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><path d="M4.5 16.5l5-5 3.5 3.5 2.5-2 4 3.5"/><circle cx="15.5" cy="9.3" r="1.2"/>',
  edit: '<path d="M4.5 19.5l1-4L16 5l3 3L8.500 18.500Z"/>', small: '<path d="M20 4l-5.500 5.500M14 5v5.500h5.500M4 20l5.500-5.500M10 19v-5.500H4.500"/>',
  tag: '<path d="M12 4H5.500A1.500 1.500 0 0 0 4 5.500V12l8 8 8-8Z"/><circle cx="8" cy="8" r="1"/>', sound: '<path d="M4 10v4M8 7v10M12 4.500v15M16 8v8M20 10.500v3"/>',
  search: '<circle cx="11" cy="11" r="6"/><path d="M15.500 15.500L20 20"/>', video: '<rect x="3.500" y="6" width="17" height="12" rx="2.500"/><path d="M10.500 9.500v5l4-2.500Z"/>',
  crop: '<path d="M7 3v14h14M3 7h14v14"/>', lasso: '<path d="M7.500 15.500C4 14.500 3 12.500 3 10.500 3 7 7 4.500 12 4.500s9 2.500 9 6-4 6-9 6c-1 0-2-.1-3-.3"/><circle cx="7.500" cy="17" r="1.700"/>',
  pen: '<path d="M4 20c3 0 4-1 4.500-3L19 6.500a2 2 0 0 0-3-3L5.500 14C4.500 15.500 5 18 4 20Z"/>', wand: '<path d="M5 19L15 9M17 4v3M15.500 5.500h3M20 10v2M19 11h2M11 4v2M10 5h2"/>',
  point: '<path d="M6 4l12 8-5.500 1L10 19Z"/>', up: '<path d="M6 14l6-6 6 6"/>', down: '<path d="M6 10l6 6 6-6"/>', flip: '<path d="M12 4v16M9 8l-5 8h5ZM15 8l5 8h-5Z"/>',
  get: '<path d="M12 4.500v10.500M7.500 11l4.500 4.500 4.500-4.500M5 19.500h14"/>', folder: '<path d="M20 12V9.500a2 2 0 0 0-2-2h-6L10 5H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h7M18 14.500v6M15 17.500h6"/>',
  picture: '<rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="8.500" cy="10" r="1.500"/><path d="M4 17l5-4.500 3.500 3 3-2.500 5 4"/>',
  turn: '<path d="M3 5l9 7-9 7ZM21 5l-9 7 9 7Z"/>',
  look: '<circle cx="9" cy="9" r="5"/><circle cx="15" cy="9" r="5"/><circle cx="12" cy="14.500" r="5"/>',
  wand2: '<path d="M4 20L15 9M13 7l4 4M18.500 3v4M16.500 5h4M20 13v3M18.500 14.500h3M7 4v3M5.500 5.500h3"/>',
  zoomin: '<circle cx="11" cy="11" r="6.500"/><path d="M16 16l4.500 4.500M11 8.500v5M8.500 11h5"/>', shake: '<path d="M3 9v6M6.500 6v12M17.500 6v12M21 9v6M10 7h4v10h-4Z"/>', flash: '<path d="M13 3L5 14h6l-1 7 8-11h-6Z"/>',
  speed: '<path d="M3 8h8M3 12h5M3 16h8"/><circle cx="16.500" cy="12" r="4"/>', slow: '<circle cx="12" cy="13" r="7.500"/><path d="M12 9v4l2.500 1.500M9.500 2.500h5"/>', freeze: '<path d="M12 3v18M4.200 7.500l15.600 9M19.800 7.500l-15.600 9M9.500 4.500L12 7l2.500-2.500M9.500 19.500L12 17l2.500 2.500"/>', reverse: '<path d="M11 6l-7 6 7 6ZM20 6l-7 6 7 6Z"/>',
  steady: '<path d="M4 8V5.500A1.500 1.500 0 0 1 5.500 4H8M16 4h2.500A1.500 1.500 0 0 1 20 5.500V8M20 16v2.500a1.500 1.500 0 0 1-1.500 1.500H16M8 20H5.500A1.500 1.500 0 0 1 4 18.500V16"/><circle cx="12" cy="12" r="3"/>', green: '<circle cx="12" cy="8.500" r="3.500"/><path d="M5 20c.8-4 3.500-6 7-6s6.200 2 7 6"/><path d="M3 4h3M3 8h2M18 4h3M19 8h2" />',
  flag: '<path d="M6 21V4h11l-2.500 4 2.500 4H6"/>', words: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M6.500 14.500h5M13.500 14.500h4M6.500 11h3M11.500 11h6"/>', up: '<path d="M12 19V6M6.500 11.500L12 6l5.500 5.500"/>', pop: '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5M4 4l6 6M20 4l-6 6M4 20l6-6M20 20l-6-6"/>', fadein: '<path d="M4 18L20 6v12Z"/>',
  heal: '<path d="M8.500 4.500l11 11a2.800 2.800 0 0 1-4 4l-11-11a2.800 2.800 0 0 1 4-4ZM10 10l4 4M10 12.500h.01M12 14.500h.01M12 10h.01M14 12h.01"/>', turnr: '<path d="M19 11a7 7 0 1 0-2 5M19 5v6h-6"/>', place: '<path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
  camera: '<rect x="3.500" y="6.500" width="12" height="11" rx="2.500"/><path d="M15.500 10.500l5-3v9l-5-3Z"/>', screen: '<rect x="3.500" y="4.500" width="17" height="11.500" rx="2"/><path d="M9 20h6M12 16v4"/>', both: '<rect x="3.500" y="4.500" width="17" height="13" rx="2"/><rect x="12.500" y="10.500" width="6" height="5" rx="1" fill="currentColor"/>', mic: '<rect x="9" y="3.500" width="6" height="10.500" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v2.500"/>', speaker: '<path d="M4 9.500v5h3.500L12 18.500v-13L7.500 9.500ZM15.500 9a4.500 4.500 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11"/>',
  gear: '<path d="M10.300 4.300c.4-1.700 3-1.700 3.400 0a1.700 1.700 0 0 0 2.600 1.100c1.500-.9 3.300.9 2.400 2.400a1.700 1.700 0 0 0 1 2.500c1.800.4 1.800 3 0 3.400a1.700 1.700 0 0 0-1 2.600c.9 1.500-.9 3.300-2.400 2.400a1.700 1.700 0 0 0-2.600 1c-.4 1.800-3 1.800-3.400 0a1.700 1.700 0 0 0-2.600-1c-1.500.9-3.300-.9-2.400-2.400a1.700 1.700 0 0 0-1-2.600c-1.800-.4-1.800-3 0-3.400a1.700 1.700 0 0 0 1-2.500c-.9-1.500.9-3.300 2.400-2.400 1 .6 2.300.1 2.600-1.100Z"/><circle cx="12" cy="12" r="2.800"/>',
  more: '<path d="M5.500 12h.01M12 12h.01M18.500 12h.01" stroke-width="2.600"/>', record: '<circle cx="12" cy="12" r="7.500"/><circle cx="12" cy="12" r="3" fill="currentColor"/>',
  minus: '<path d="M5 12h14"/>', star: '<path d="M12 4l2.400 5 5.600.700-4.100 3.800 1.100 5.500-5-2.800L7 19l1.100-5.500L4 9.700 9.600 9Z"/>',
};
const shape = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${SHAPES[name]}</svg>`;

function put(element, text) { if (element.textContent !== text) element.textContent = text; }
function label(element, text) { if (element.title !== text) { element.title = text; element.setAttribute("aria-label", text); } }
function iconButton(shapeName, text, onclick) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "icon"; b.innerHTML = shape(shapeName); label(b, text);
  if (onclick) b.addEventListener("click", onclick);
  return b;
}
function make(tag, props = {}, ...inside) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...inside);
  return e;
}
// <button class="plus"> fills an empty box: click anywhere in it, or drop something.
for (const b of document.querySelectorAll(".plus")) { b.type = "button"; b.innerHTML = shape("add"); b.setAttribute("aria-label", b.title); }
if (window.parent !== window && window.parent.goRoom) root.classList.add("in-studio");
// <button data-icon="add" title="..."> in the page gets its picture here.
for (const b of document.querySelectorAll("[data-icon]")) { b.type = "button"; b.classList.add("icon"); b.innerHTML = shape(b.dataset.icon); if (b.title) b.setAttribute("aria-label", b.title); }

// The app's own icon, top left in each of them: the way to the others.
if (window.parent === window && ME !== "studio") {
  const b = make("button", { id: "suite", type: "button", innerHTML: SUITE[ME] });
  label(b, "The other apps");
  b.setAttribute("aria-haspopup", "menu");
  b.onclick = () => {
    const have = (id) => APPS.includes(id), all = Object.keys(SUITE).filter((id) => id !== ME && (!["media-converter", "library"].includes(id) || have(id)));
    showMenu(b, all.map((id) => [APP_NAMES[id] + (have(id) ? "" : " · get it"), () => api.open_app(id)]));
    openMenu.querySelectorAll("button").forEach((entry, i) => entry.insertAdjacentHTML("afterbegin", SUITE[all[i]]));
  };
  document.querySelector("main .row").prepend(b);
}

let theme = "";
function paint() {
  const now = theme || (system.matches ? "dark" : "light");
  if (root.dataset.theme !== now) { root.dataset.theme = now; document.dispatchEvent(new Event("themed")); }
  if ($("theme")) label($("theme"), now === "dark" ? "Switch to light mode" : "Switch to dark mode");
}
system.addEventListener("change", paint);
$("theme")?.addEventListener("click", () => { theme = root.dataset.theme === "dark" ? "light" : "dark"; paint(); api.set_theme(theme); });
paint();

let hinting = 0, APPS = [];
function hint(text) {   // something that didn't work, for a while
  clearTimeout(hinting);
  const box = $("hint");
  if (!box) return;
  put(box, text || "");
  box.hidden = !text;
  if (text) hinting = setTimeout(hint, 8000);
}

function fill(select, options) {   // [value, text] pairs, or {group: [pairs]}; only when they change, so an open menu isn't closed
  const now = JSON.stringify(options);
  if (select.dataset.shape === now) return;
  select.dataset.shape = now;
  const had = select.value, one = ([value, text]) => new Option(text, value);
  select.replaceChildren(...(Array.isArray(options) ? options.map(one)
    : Object.entries(options).map(([name, list]) => { const g = document.createElement("optgroup"); g.label = name; g.append(...list.map(one)); return g; })));
  if ([...select.options].some((o) => o.value === had)) select.value = had;
}

// Inside Studio, only the screen that's showing listens for changes: a browser holds just a few lines open to one address.
let needed = false;   // set by a page that has to hear of changes all the same
let inView = !window.frameElement?.hidden, wake = null, waiting = null;
function setShown(on) {
  if (on === inView) return;
  inView = on;
  if (on) { wake?.(); wake = null; paint(); document.dispatchEvent(new Event("back")); } else { if (!needed) waiting?.abort(); document.dispatchEvent(new Event("left")); }
}
addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && /^[1-9,]$/.test(e.key) && window.top.goRoom) { e.preventDefault(); e.key === "," ? window.top.goSettings() : window.top.goRoom(+e.key - 1); } });

// ---------------------------------------------------------------- shortcuts
// What the editors can do and the usual keys for it is in keys.json. Keys that someone chose instead are in the editor's own options.
let editor = "";      // set by a page that has shortcuts
const MAC = /Mac/.test(navigator.platform), HELD = ["Control", "Alt", "Shift", "Meta", "AltGraph"];
const keysOf = (app, id, own = view?.options.shortcuts) => own?.[id] || KEYS[app][id].slice(1);
const keySaid = (keys) => MAC ? keys.replace("Ctrl", "Cmd").replace("Alt", "Option") : keys, anywhereSaid = (keys) => MAC ? keys.replace("Alt", "Option").replace("Win", "Cmd") : keys;
function pressed(e) {      // "Ctrl+Shift+Z". Cmd counts as Ctrl
  const types = !MAC && e.getModifierState("AltGraph"), alt = e.altKey && !types; let k = e.key === " " ? "Space" : e.key.replace("Arrow", "");
  if (k.length === 1) k = (alt || k > "~") && /^(Key|Digit)/.test(e.code) ? e.code.at(-1) : k.toUpperCase();
  return [(e.ctrlKey || e.metaKey) && !types && "Ctrl", alt && "Alt", e.shiftKey && (k.length > 1 || /[A-Z]/.test(k)) && "Shift", k].filter(Boolean).join("+");
}
function anywhereKey(e) {  // the same for a key that works outside the app, which goes by the key itself
  return [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win", e.code.replace(/^(Key|Digit)/, "")].filter(Boolean).join("+");
}
function shortcutOf(e) {   // which of its shortcuts that is. Shift doesn't matter where it isn't asked for
  const find = (k) => Object.keys(KEYS[editor]).find((id) => keysOf(editor, id).includes(k)), k = pressed(e);
  return find(k) || (k.includes("Shift+") ? find(k.replace("Shift+", "")) : undefined);
}
const keyHint = (id) => { const k = editor ? keysOf(editor, id).slice(0, 2) : []; return k.length ? ` (${k.map(keySaid).join(" or ")})` : ""; };
function says(b, text) { b.dataset.says = text; b.title = text + keyHint(b.dataset.does); b.setAttribute("aria-label", text); }
// <button data-does="split" title="..."> gets its keys behind its title.
const sayKeys = () => { for (const b of document.querySelectorAll("[data-does]")) { b.dataset.says ??= b.title; b.title = b.dataset.says + keyHint(b.dataset.does); } };

let view = null;
function listen(draw) {   // draw(view) is called with each change, for as long as the page is open
  let seen = -1;
  (async function poll() {
    try {
      if (!inView && !needed) await new Promise((r) => { wake = r; });
      waiting = new AbortController();
      const got = await ask("do", "poll", JSON.stringify([seen]), waiting.signal);
      if (got) {
        view = got.view; APPS = view.apps; seen = got.version; theme = view.theme; paint();
        if (view.refused?.n > (listen.refused ?? 0)) { listen.refused = view.refused.n; hint(view.refused.text); }
        if ($("notice")) { put($("notice"), view.notice); $("notice").hidden = !view.notice; }
        if (editor) sayKeys();
        draw(view);
        document.body.dataset.ready = "yes";
      }
      setTimeout(poll, 60);   // it answers when there's news; this only keeps a busy moment from redrawing non-stop
    } catch (e) { if (e.name === "AbortError") return poll(); console.error(e); setTimeout(poll, 500); }
  })();
}


async function sendTo(app, paths, extra) {   // open files in another app of the suite
  const sent = await api.send(app, paths, extra || {});
  if (sent === false) { hint(`${APP_NAMES[app]} isn't on this computer yet. Its download page is opening.`); api.get_app(app); }
}

// Dropped files: the app hears about them itself in its own window, as only it can learn where they are. Pasted pictures, and files
// dropped in an ordinary browser, are handed over whole.
async function take(files, how) {
  const paths = [];
  for (const f of files) paths.push(await upload(f.name || "Pasted picture.png", f));
  if (paths.length) api.arrive(paths, { how });
}
// Only the window's own page can learn where dropped files are. While something is dragged over it, or over a page inside it, a layer lies
// on top, with a dotted line around the part where it would go. A page says which part that is with zoneAt().
var dropSpot = null;
function zoneAt() { return $("drop"); }
function catchDrop() {
  if ($("catch")) return;
  const zone = make("i"), over = make("div", { id: "catch" }, zone), f = [...document.querySelectorAll("iframe")].find((x) => !x.hidden && x.offsetWidth);
  const place = (e) => {
    const page = f?.contentWindow || window, r = f?.getBoundingClientRect() || { left: 0, top: 0 }, x = e ? e.clientX - r.left : -1, y = e ? e.clientY - r.top : -1, z = page.zoneAt?.(x, y)?.getBoundingClientRect();
    if (e) page.hoverFile?.({ x, y }, e.dataTransfer?.items?.[0]?.type || "");
    zone.hidden = !z; if (z) Object.assign(zone.style, { left: `${z.left + r.left}px`, top: `${z.top + r.top}px`, width: `${z.width}px`, height: `${z.height}px` });
    return [page, { x, y }];
  };
  const gone = () => { over.remove(); (f?.contentWindow || window).hoverFile?.(null, ""); };
  over.ondragover = place; over.ondragleave = gone; over.ondrop = (e) => { const [page, spot] = place(e); page.dropSpot = spot; page.hoverFile?.(null, ""); setTimeout(gone, 0); };
  document.body.append(over); place();
}
// A file on the screen that can be dragged out, to a folder or another app. A page can't hand over a real file, so the computer does the
// dragging. Let go over the app itself, nothing happens.
function dragsOut(element, path) {
  element.onpointerdown = (e) => { element.draggable = !typing(e); };
  element.ondragstart = async (e) => { e.preventDefault(); if (!path() || window.top.draggingOut) return; window.top.draggingOut = true; await api.drag_out(path()); window.top.draggingOut = false; };
}
const typing = (e) => /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== "range";
addEventListener("dragenter", (e) => { if (!e.dataTransfer?.types.includes("Files")) return; e.preventDefault(); if (e.target.id !== "catch" && !window.top.draggingOut) window.top.catchDrop?.(); });
addEventListener("dragover", (e) => { if (!e.dataTransfer?.types.includes("Files")) return; e.preventDefault(); if (window.top.draggingOut) e.dataTransfer.dropEffect = "none"; });
addEventListener("drop", (e) => {
  if (!e.dataTransfer?.files.length) return;
  e.preventDefault();
  if (!window.pywebview) take(e.dataTransfer.files, "dropped");
});
addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
  if (files.length && !typing(e)) { e.preventDefault(); take(files, "pasted"); }
});
addEventListener("contextmenu", (e) => { if (!typing(e)) e.preventDefault(); });

// A small menu: [[text, what it does], ...] at a place on the screen, or under a button.
let openMenu = null;
function closeMenu() { openMenu?.remove(); openMenu = null; }
function showMenu(at, entries) {
  closeMenu();
  const box = make("div", { className: "menu" });
  box.setAttribute("role", "menu");
  for (const entry of entries.filter(Boolean)) {
    if (entry === "-") { box.append(make("hr")); continue; }
    const b = make("button", { type: "button", textContent: entry[0], disabled: !entry[1] });
    b.setAttribute("role", "menuitem");
    b.addEventListener("click", () => { closeMenu(); entry[1](); });
    box.append(b);
  }
  document.body.append(box);
  const r = at.getBoundingClientRect?.(), x = r ? r.left : at.x, y = r ? r.bottom + 4 : at.y;
  box.style.left = `${clamp(x, 6, innerWidth - box.offsetWidth - 6)}px`;
  box.style.top = `${y + box.offsetHeight > innerHeight - 6 ? Math.max(6, (r ? r.top - 4 : y) - box.offsetHeight) : y}px`;
  openMenu = box;
  box.querySelector("button:enabled")?.focus({ preventScroll: true });
}
// Which monitor: a button with its name, and a menu with a picture of each. Only there when there's more than one.
function monitorPicker(button) {
  const chosen = () => view.monitors.find((m) => m.id === view.options.screen) || view.monitors.find((m) => m.main) || view.monitors[0];
  button.setAttribute("aria-haspopup", "menu");
  button.onclick = async () => {
    const all = await api.monitors(); if (!all) return;
    const now = chosen(); showMenu(button, all.map((m) => [m.name, () => api.set_option("screen", m.id)])); openMenu.classList.add("monitors");
    openMenu.querySelectorAll("button").forEach((b, i) => { const m = all[i], p = make("img", { src: m.src || "data:,", alt: "" }); b.classList.toggle("on", m.id === now?.id); b.replaceChildren(p, make("b", { textContent: m.name }), make("small", { textContent: m.text })); });
    const r = button.getBoundingClientRect(); openMenu.style.left = `${clamp(r.left, 6, innerWidth - openMenu.offsetWidth - 6)}px`; openMenu.style.top = `${r.bottom + 4 + openMenu.offsetHeight > innerHeight - 6 ? Math.max(6, r.top - 4 - openMenu.offsetHeight) : r.bottom + 4}px`;
  };
  return () => { button.hidden = view.monitors.length < 2; put(button, chosen()?.name || ""); button.title = "Which monitor it records"; };
}
addEventListener("pointerdown", (e) => { if (openMenu && !openMenu.contains(e.target)) closeMenu(); }, true);
addEventListener("keydown", (e) => {
  if (!openMenu) return;
  const all = [...openMenu.querySelectorAll("button:enabled")], at = all.indexOf(document.activeElement);
  if (e.key === "Escape") closeMenu();
  else if (e.key === "ArrowDown") all[(at + 1) % all.length]?.focus();
  else if (e.key === "ArrowUp") all[(at - 1 + all.length) % all.length]?.focus();
  else if (e.key !== "Enter" && e.key !== " " && e.key !== "Tab") return;
  if (e.key !== "Enter" && e.key !== " ") { e.preventDefault(); e.stopImmediatePropagation(); }
}, true);
addEventListener("blur", closeMenu);

// ---------------------------------------------------------------- for the editors: keeping a project
// "Save project", or the name it was saved under, which can then be changed. Returns a function that draws it anew.
function keeper(button, { can, kept, title, save }) {
  let writing = false;
  const draw_ = () => { if (writing) return; button.hidden = !can(); const name = kept(); put(button, name || "Save project"); button.title = name ? "Saved as a project, with every change. Click to rename it" : `Save it as a project, to go on with later${keyHint("save")}`; button.classList.toggle("quiet", !!name); };
  const write = () => {
    if (writing || !can()) return; writing = true;
    const i = make("input", { value: kept() || title(), spellcheck: false }); i.setAttribute("aria-label", "Name of the project"); i.style.width = "220px"; button.hidden = true; button.after(i); i.focus(); i.select();
    let done = false;
    const end_ = async (keep) => { if (done) return; done = true; const name = i.value.trim(); i.remove(); writing = false; if (keep && name) { try { await save(name); } catch (e) { hint(e.message); } } draw_(); };
    i.onblur = () => end_(true); i.onkeydown = (e) => { if (e.key === "Enter") end_(true); if (e.key === "Escape") end_(false); };
  };
  button.onclick = write;
  draw_.kept = kept;
  draw_.save = () => { if (!kept()) return write(); put(button, "Saved"); setTimeout(draw_, 1200); };    // it's kept with each change already
  return draw_;
}
async function projectMenu(at, first, open_now, open) {
  const all = (await api.list_projects() || []).filter((p) => !open_now || p.own !== open_now), row = (p) => [`${p.title} · ${new Date(p.at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`, () => open(p.id)], saved = all.filter((p) => p.kept).slice(0, 10), others = all.filter((p) => !p.kept).slice(0, 6);
  showMenu(at, [...first, saved.length && "-", ...saved.map(row), others.length && "-", others.length && ["Not saved", null], ...others.map(row)]);
}

// ---------------------------------------------------------------- for the editors: words as a picture, and the parts of the side panel
const FONTS = ["Arial", "Arial Black", "Impact", "Verdana", "Trebuchet MS", "Georgia", "Times New Roman", "Courier New", "Comic Sans MS", "Segoe UI", "Bahnschrift", "Inter"];
const newId = () => Math.random().toString(36).slice(2, 9);
const surface = (w, h) => { const c = document.createElement("canvas"); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; };
const measure = surface(8, 8).getContext("2d");
function textLook(l, k = 1) {   // words as a picture, k times as big
  const t = k === 1 ? l.text : { ...l.text, size: l.text.size * k, outline: l.text.outline * k }, font = `${t.italic ? "italic " : ""}${t.bold ? "bold " : ""}${t.size}px "${t.font}", Arial, sans-serif`;
  measure.font = font;
  const lines = t.words.split("\n"), tall = t.size * 1.2, pad = Math.ceil(t.size * 0.18 + t.outline + (t.shadow ? t.size * 0.12 : 0));
  const wide = Math.max(t.size * 0.3, ...lines.map((x) => measure.measureText(x).width));
  const c = surface(wide + pad * 2, lines.length * tall + pad * 2), g = c.getContext("2d");
  if (t.box) { g.fillStyle = t.boxColor; g.beginPath(); g.roundRect(0, 0, c.width, c.height, t.size * 0.16); g.fill(); }
  g.font = font; g.textAlign = t.align; g.textBaseline = "middle"; g.lineJoin = "round";
  const x = { left: pad, center: c.width / 2, right: c.width - pad }[t.align];
  lines.forEach((line, i) => {
    const y = pad + tall * (i + 0.5);
    g.save();
    if (t.shadow) { g.shadowColor = "rgb(0 0 0 / 0.55)"; g.shadowBlur = t.size * 0.08; g.shadowOffsetY = t.size * 0.05; }
    if (t.outline) { g.strokeStyle = t.outlineColor; g.lineWidth = t.outline * 2; g.strokeText(line, x, y); g.shadowColor = "transparent"; }
    g.fillStyle = t.color; g.fillText(line, x, y);
    g.restore();
  });
  return c;
}
// These expect the page to have draw() (show it again), commit() (a change is finished) and panel() (the side panel again).
const line = (name, ...parts) => { const p = make("label", { className: "p" }, make("span", { textContent: name })); parts.length > 1 ? p.append(make("div", { className: "row" }, ...parts)) : p.append(parts[0]); return p; };
function slide(name, value, low, high, change, step = 1) {
  const i = make("input", { type: "range", min: low, max: high, step }); i.value = value;
  i.oninput = () => { change(+i.value); draw(); }; i.onchange = () => commit(); i.ondblclick = () => { if (low < 0) { i.value = 0; i.oninput(); i.onchange(); } };
  const n = make("output", { className: "n" }), say = () => put(n, String(+(+i.value).toFixed(step < 1 ? 2 : 0))); say(); i.addEventListener("input", say); i.setAttribute("aria-label", name); i.title = low < 0 ? "Double-click for the middle" : "";
  return line(name, i, n);
}
// The side panel's parts: a row of tabs, and cards to press.
let sideTab = "";
function sideTabs(all) {           // [[id, icon, name], ...]; gives the one that's open
  const now = all.some(([id]) => id === sideTab) ? sideTab : all[0][0], box = make("div", { className: "sides" }); box.setAttribute("role", "tablist");
  for (const [id, icon, name] of all) { const b = make("button", { type: "button", innerHTML: shape(icon), className: id === now ? "on" : "" }, make("span", { textContent: name })); b.setAttribute("role", "tab"); b.setAttribute("aria-selected", id === now); b.onclick = () => { sideTab = id; panelAgain(); }; box.append(b); }
  return [now, box];
}
function cards(all) {              // [[icon, name, what it does, whether it's on, a longer explanation], ...]
  const box = make("div", { className: "cards" });
  for (const [icon, name, what, on, more] of all.filter(Boolean)) { const b = make("button", { type: "button", innerHTML: shape(icon), className: on ? "on" : "", disabled: !what, title: more || name }, make("span", { textContent: name })); if (on !== undefined) b.setAttribute("aria-pressed", !!on); b.onclick = () => what(b); box.append(b); }
  return box;
}
// ---- colors, for a video and for a picture
const TONES = [["light", "Brightness"], ["contrast", "Contrast"], ["color", "Color"], ["warm", "Warmth"], ["tint", "Tint"], ["shadows", "Shadows"], ["highlights", "Highlights"], ["fade", "Faded"]];
const LOOKS = [["None", {}], ["Vivid", { contrast: 14, color: 32 }], ["Warm", { warm: 34, color: 8, shadows: 8 }], ["Cool", { warm: -34, contrast: 6 }], ["Film", { contrast: 10, color: -12, warm: 12, shadows: 14, highlights: -14, fade: 32 }], ["Faded", { contrast: -8, color: -18, fade: 60 }],
  ["Night", { light: -14, contrast: 12, warm: -44, color: -16, tint: 8 }], ["Black & white", { color: -100, contrast: 12 }], ["Old", { color: -55, warm: 52, fade: 48, contrast: -6 }]];
const unit = (v) => Math.min(1, Math.max(0, v));
function toneOf(l) {               // what becomes of a brightness from 0 to 1, for red, green and blue (0, 1, 2)
  const n = (k) => (l[k] || 0) / 100, b = 1 + n("light"), c = 1 + n("contrast"), s = n("shadows") * 0.9, h = n("highlights") * 0.9, f = n("fade"), gain = [1 + 0.18 * n("warm"), 1 - 0.12 * n("tint"), 1 - 0.18 * n("warm")];
  return (v, ch) => { v = unit((unit(v * b) - 0.5) * c + 0.5); v = unit(v + s * v * (1 - v) ** 3 + h * v ** 3 * (1 - v)); return unit(v * gain[ch]) * (1 - 0.25 * f) + 0.12 * f; };
}
const toned = new Map();
function toneFilter(l) {           // the same as something a canvas can draw through
  const key = TONES.map(([k]) => l?.[k] || 0).join(); if (!/[1-9]/.test(key)) return "";
  if (!toned.has(key)) {
    if (toned.size > 60) { toned.clear(); $("tones")?.replaceChildren(); }
    const NS = "http://www.w3.org/2000/svg", svg = $("tones") || document.body.appendChild(Object.assign(document.createElementNS(NS, "svg"), { id: "tones" })); svg.setAttribute("style", "position:absolute;width:0;height:0"); svg.setAttribute("aria-hidden", "true");
    const id = `tone${toned.size}-${newId()}`, t = toneOf(l), s = 1 + (l.color || 0) / 100, [r, g, b] = [0.213, 0.715, 0.072], table = (ch) => Array.from({ length: 65 }, (_, i) => t(i / 64, ch).toFixed(4)).join(" ");
    const f = document.createElementNS(NS, "filter"); f.id = id; f.setAttribute("color-interpolation-filters", "sRGB"); for (const [k, v] of [["x", "0"], ["y", "0"], ["width", "1"], ["height", "1"]]) f.setAttribute(k, v);
    f.innerHTML = `<feComponentTransfer>${["R", "G", "B"].map((c, i) => `<feFunc${c} type="table" tableValues="${table(i)}"/>`).join("")}</feComponentTransfer><feColorMatrix type="matrix" values="${[r + (1 - r) * s, g - g * s, b - b * s, 0, 0, r - r * s, g + (1 - g) * s, b - b * s, 0, 0, r - r * s, g - g * s, b + (1 - b) * s, 0, 0, 0, 0, 0, 1, 0].map((v) => v.toFixed(5)).join(" ")}"/>`;
    svg.append(f); toned.set(key, `url(#${id})`);
  }
  return toned.get(key);
}
function looksGrid(now, paint_, pick_) {      // small pictures of each look; paint_(context, width, height) draws what it's for
  const box = make("div", { className: "looks" }), same = (a, b) => TONES.every(([k]) => (a?.[k] || 0) === (b?.[k] || 0));
  const small = surface(160, 90); paint_(small.getContext("2d"), 160, 90);
  for (const [name, l] of LOOKS) { const c = surface(160, 90), g = c.getContext("2d"), f = toneFilter(l); if (f && "filter" in g) g.filter = f; g.drawImage(small, 0, 0); const b = make("button", { type: "button", className: same(now, l) ? "on" : "" }, c, make("span", { textContent: name })); b.setAttribute("aria-pressed", same(now, l)); b.onclick = () => pick_({ ...l }); box.append(b); }
  return box;
}
// Something that needs a part that's downloaded once: asks first. Gives whether it's there now.
async function withPart(name, button, why) {
  const left = await api.part(name); if (left === undefined) return false; if (!left) return true;
  return new Promise((done) => { showMenu(button, [[why, null], [`It needs a ${left} MB part, downloaded once. It then works on this computer, without internet.`, null], "-", ["Download it", async () => { try { await quietly.get_part(name); done(true); } catch (e) { hint(e.message); done(false); } }], ["Not now", () => done(false)]]); });
}
function pickColor(name, value, change, ...more) { const i = make("input", { type: "color", value }); i.setAttribute("aria-label", name); i.oninput = () => { change(i.value); draw(); }; i.onchange = () => commit(); return line(name, i, ...more); }
function choice(name, value, options, change) { const s = make("select"); fill(s, options); s.value = value; s.onchange = () => change(s.value); return line(name, s); }
function toggle(text, on, change) { const b = make("button", { type: "button", className: `plain${on ? " on" : ""}`, textContent: text }); b.setAttribute("aria-pressed", !!on); b.onclick = () => { change(!on); commit(); panel(); }; return b; }
const press = (text, what) => { const b = make("button", { type: "button", className: "plain", textContent: text }); b.onclick = what; return b; };
const amount = (value, change, low, high) => { const i = make("input", { type: "number", min: low, max: high, value: Math.round(value) }); i.onchange = () => change(clamp(Math.round(+i.value) || value, low, high)); return i; };


// ---------------------------------------------------------------- folders, in the Library and in the editor's media
function folderTile(f, go) {
  const sheet = make("span", { className: "sheet" }), b = make("button", { type: "button" }, make("span", { className: "rear" }), sheet, make("span", { className: "front" }, make("b", { className: "title", textContent: f.name }), make("i", { textContent: f.count || "" })));
  label(b, `${f.name}, ${f.count === 1 ? "1 file" : f.count ? `${f.count} files` : "empty"}`); b.title = f.path === "*" ? "Files you added one by one" : f.path; b.onclick = () => go(f.path);
  if (f.cover) quietly.thumb(f.cover).then((t) => { if (t.src) sheet.style.backgroundImage = `url("${t.src}")`; }, () => {});
  const all = make("div", { className: `fold${f.count ? "" : " none"}` }, b);
  all.oncontextmenu = (e) => { if (f.path !== "*") showMenu({ x: e.clientX, y: e.clientY }, [["Open", b.onclick], ["Show in folder", () => api.open_place(f.path)], f.yours && ["Stop showing it here", () => api.drop_folder(f.path)]]); };
  return all;
}
function wayBar(box, way, go) {     // Library > Clips > ...
  const step = (name, path) => { const b = make("button", { type: "button", className: "plain", textContent: name }); b.onclick = () => go(path); return b; }, arrow = () => make("template", { innerHTML: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>' }).content.firstChild, here = (name) => make("b", { textContent: name });
  box.replaceChildren(way.length ? step("Library", "") : here("Library"), ...way.flatMap((w, i) => [arrow(), i === way.length - 1 ? here(w.name) : step(w.name, w.path)]));
}
function dayOf(at) { const n = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(at * 1000).setHours(0, 0, 0, 0)) / 864e5); return n <= 0 ? "Today" : n === 1 ? "Yesterday" : n < 7 ? "This week" : new Date(at * 1000).toLocaleDateString(undefined, { month: "long", year: "numeric" }); }
function newest(box, room, words) { // how many of the newest: whole rows, as many as there's room for, with a place for the +. `words`: how tall what's under a picture is
  const wide = getComputedStyle(box).gridTemplateColumns.split(" ").length, tall = box.clientWidth / wide * 9 / 16 + words;
  return Math.max(2, wide * clamp(Math.floor(room / tall), 1, 4) - 1);
}

// An export's folder: the usual one, unless another is picked for this one time.
function placer(shown, button) {
  let other = "";
  const draw_ = () => { put(shown, other ? other.split(/[\\/]/).filter(Boolean).at(-1) || other : view.folder_name); shown.title = other || view.options.folder; };
  button.onclick = async () => { const found = await api.choose_elsewhere(); if (found) other = found; draw_(); };
  return { fresh: () => { other = ""; draw_(); }, other: () => !!other, draw: draw_ };
}
const STEPS = [["0", "Best"], ["1", "Good, smaller file"], ["2", "Smallest file"]];
const busyWithDialog = () => !!document.querySelector("dialog[open]");
