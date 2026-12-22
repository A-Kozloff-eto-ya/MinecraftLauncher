import { initLibrary, invoke } from "./library.js";
import { source } from "./modrinth.js";
import { applyTheme } from "./ui/themes.js";

await initLibrary();
window.pywebview = { api: { invoke } };
const { s, navigate, artwork, closeModal, notify } = await import("./ui/launcher.js");
const routes = { builds: "home", catalog: "discover", character: "skins" };

function syncParent() {
  const screen = Object.keys(routes).find(key => routes[key] === s.route);
  window.frameElement?.dispatchEvent(new CustomEvent("launcher-view", {
    detail: { screen: s.route === "detail" ? "builds" : screen, theme: s.theme,
      source: screen === "catalog" && s.catalog.visibility !== "installed" ? source : "" }
  }));
}

window.addEventListener("catalog-source", syncParent);
document.addEventListener("change", event => {
  if (event.target.id === "catalog-visibility") syncParent();
});
new MutationObserver(syncParent).observe(document.querySelector("#main"), { childList: true });
new MutationObserver(syncParent).observe(document.documentElement, { attributeFilter: ["data-theme"] });

function dismiss() {
  if (document.querySelector("#dialog").open) closeModal();
  for (const menu of document.querySelectorAll(":popover-open")) menu.hidePopover();
  document.querySelector("#update-dialog[open]")?.close();
}

window.launcherDemo = {
  async show({ screen, theme }) {
    if (theme) {
      await invoke("theme", { theme });
      s.theme = theme;
      applyTheme(theme);
      artwork.sync();
      for (const radio of document.querySelectorAll('[name="launcher-theme"]')) radio.checked = radio.value === theme;
    }
    if (screen && Object.hasOwn(routes, screen)) {
      dismiss();
      await navigate(routes[screen]);
    }
    syncParent();
  }
};

document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !document.querySelector("dialog[open], :popover-open")) {
    window.frameElement?.dispatchEvent(new Event("launcher-exit"));
  }
}, true);
const needsDesktop = new Set([
  "importBuild", "exportBuild", "importMods", "exportMods", "importPreferences", "exportPreferences",
  "folder", "modFolder", "packFolder", "skinCape", "pickJava", "updateRelease"
]);
document.addEventListener("click", event => {
  const action = event.target.closest("[data-do]")?.dataset.do;
  const play = action === "play" || action === "playWithoutSkins";
  if (!play && !needsDesktop.has(action)) return;
  event.stopPropagation();
  dismiss();
  notify(play ? "Для запуска игры скачай лаунчер для Windows. В демо можно настроить сборку и выбрать моды."
    : action === "updateRelease" ? "Ссылка на релиз есть вверху страницы рядом с номером версии."
    : "Работа с файлами компьютера доступна в лаунчере для Windows.");
}, true);
syncParent();
window.frameElement?.dispatchEvent(new Event("launcher-ready"));
