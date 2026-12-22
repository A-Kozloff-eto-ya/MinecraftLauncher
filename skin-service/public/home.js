// Preserve links to the old gallery anchor.
function followCatalogLink() {
  if (location.hash === "#catalog") location.replace("/skins");
}
window.addEventListener("hashchange", followCatalogLink);
followCatalogLink();

const screens = document.querySelectorAll("[data-screen]");
const themes = document.querySelectorAll("[data-theme]");
const demo = document.querySelector("#demo");
const viewport = document.querySelector(".demo-scroll");
const canvas = document.querySelector(".demo-canvas");
const frame = demo.querySelector("iframe");
const label = document.querySelector("#demo-label");
const expand = document.querySelector("#expand-demo");
const pan = document.querySelector(".pan");
const initial = { screen: "builds", theme: "default" };
let queued = {}, ready = false, expanded = false, catalogSource = "";

function updateLabel() {
  if (!ready) return;
  const text = catalogSource ? "Демо · " + catalogSource : !pan.hidden
    ? "Листай стрелками или поверни экран."
    : "Демо · Открывай меню и меняй настройки";
  if (label.textContent !== text) label.textContent = text;
}

function mark({ screen, theme, source = "" }) {
  catalogSource = source;
  updateLabel();
  for (const button of screens) button.setAttribute("aria-pressed", button.dataset.screen === screen);
  for (const button of themes) button.setAttribute("aria-pressed", button.dataset.theme === theme);
}

function show(command) {
  if (ready) frame.contentWindow.launcherDemo.show(command);
  else {
    Object.assign(queued, command);
    frame.loading = "eager";
    mark({ ...initial, ...queued });
  }
}

function fit() {
  // Give desktop CSS its normal layout width. In expanded portrait mode allow panning.
  const available = viewport.clientWidth;
  const width = Math.max(900, available);
  const scale = Math.max(expanded ? .8 : 0, available / width);
  const height = expanded ? Math.max(600, Math.floor(viewport.clientHeight / scale))
    : Math.max(640, Math.round(width * 801 / 1264));
  canvas.style.width = Math.floor(width * scale) + "px";
  canvas.style.height = Math.floor(height * scale) + "px";
  frame.style.width = width + "px";
  frame.style.height = height + "px";
  frame.style.transform = "scale(" + scale + ")";
  pan.hidden = scale * width <= available + 1;
  updateLabel();
}

function setExpanded(value) {
  expanded = value;
  document.body.classList.toggle("demo-open", expanded);
  demo.classList.toggle("expanded", expanded);
  expand.setAttribute("aria-expanded", expanded);
  expand.querySelector("span").textContent = expanded ? "Свернуть" : "Развернуть";
  for (const node of document.querySelectorAll("header, .hero, .features, .preview-bar, .demo-note, .guide, footer")) {
    node.inert = expanded;
  }
  fit();
  viewport.scrollTo(0, 0);
  expand.focus({ preventScroll: true });
}

function onReady() {
  ready = true;
  fit();
  show(queued);
  queued = {};
}

frame.addEventListener("launcher-ready", onReady);
frame.addEventListener("launcher-view", event => mark(event.detail));
frame.addEventListener("launcher-exit", () => { if (expanded) setExpanded(false); });
frame.addEventListener("load", () => {
  if (frame.contentWindow.launcherDemo) {
    if (!ready) onReady();
  } else label.textContent = "Не удалось открыть демо. Нажми «Сбросить».";
});
if (frame.contentWindow.launcherDemo) onReady();
new ResizeObserver(fit).observe(viewport);
fit();
for (const button of pan.children) button.addEventListener("click", () => {
  viewport.scrollLeft += Number(button.dataset.pan) * viewport.clientWidth * .85;
});

for (const button of screens) button.addEventListener("click", () => {
  show({ screen: button.dataset.screen });
  demo.scrollIntoView({ block: "nearest" });
});
for (const button of themes) button.addEventListener("click", () => show({ theme: button.dataset.theme }));
expand.addEventListener("click", () => setExpanded(!expanded));
document.addEventListener("keydown", event => {
  if (expanded && event.key === "Escape") setExpanded(false);
});
document.querySelector("#reset-demo").addEventListener("click", () => {
  ready = false;
  queued = {};
  mark(initial);
  label.textContent = "Загрузка демоверсии…";
  viewport.scrollTo(0, 0);
  frame.src = "/demo/ui/index.html";
});
