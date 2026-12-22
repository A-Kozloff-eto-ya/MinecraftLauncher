// Preserve links to the old gallery anchor.
function followCatalogLink() {
  if (location.hash === "#catalog") location.replace("/skins");
}
window.addEventListener("hashchange", followCatalogLink);
followCatalogLink();

const screens = document.querySelectorAll("[data-screen]");
const themes = document.querySelectorAll("[data-theme]");
const title = document.querySelector("#screen-title");
const picture = document.querySelector(".preview img");
const labels = { builds: "Темы лаунчера", catalog: "Каталог модов", character: "Персонаж" };
let theme = themes[0];

function show(screen) {
  for (const button of screens) button.setAttribute("aria-pressed", button.dataset.screen === screen);
  for (const button of themes) button.setAttribute("aria-pressed", button === theme);
  title.textContent = labels[screen];
  document.querySelector(".themes").hidden = screen !== "builds";
  document.querySelector(".preview-bar a").hidden = screen !== "character";
  const name = screen === "builds" ? theme.dataset.theme : screen;
  picture.src = picture.parentElement.href = "/screens/" + name + ".png";
  picture.alt = screen === "builds" ? "Тема лаунчера · " + theme.textContent : labels[screen];
}

for (const button of screens) button.addEventListener("click", () => show(button.dataset.screen));
for (const button of themes) button.addEventListener("click", () => {
  theme = button;
  show("builds");
});
