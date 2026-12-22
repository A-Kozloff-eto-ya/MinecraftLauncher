const gallery = document.querySelector("#gallery");
const status = document.querySelector("#status");
const more = document.querySelector("#more");
const search = document.querySelector("#search");
const queryInput = document.querySelector("#query");
const template = document.querySelector("#player-card");
const details = document.querySelector("#details");
const views = document.querySelector("#views");
const downloads = document.querySelector("#downloads");

const textureUrl = (id) => `/csl/textures/${id}`;
let query = "";
let cursor = null;
let activeRequest;

async function loadTexture(id) {
  const image = new Image();
  image.src = textureUrl(id);
  await image.decode();
  return image;
}

function drawSkin(canvas, image, { slim, back }) {
  const legacy = image.naturalWidth !== image.naturalHeight;
  const scale = image.naturalWidth / 64;
  const arm = slim && !legacy ? 3 : 4;
  canvas.width = (8 + 2 * arm) * scale;
  canvas.height = 32 * scale;
  const context = canvas.getContext("2d");
  const parts = [
    { x: 0, y: 8, w: arm, h: 12, d: 4, uv: [40, 16], outer: [40, 32] },
    { x: arm, y: 8, w: 8, h: 12, d: 4, uv: [16, 16], outer: [16, 32] },
    { x: arm + 8, y: 8, w: arm, h: 12, d: 4, uv: [32, 48], outer: [48, 48], legacyUv: [40, 16] },
    { x: arm, y: 20, w: 4, h: 12, d: 4, uv: [0, 16], outer: [0, 32] },
    { x: arm + 4, y: 20, w: 4, h: 12, d: 4, uv: [16, 48], outer: [0, 48], legacyUv: [0, 16] },
    { x: arm, y: 0, w: 8, h: 8, d: 8, uv: [0, 0], outer: [32, 0] },
  ];

  function face(part, [u, v], mirror) {
    const { x, y, w, h, d } = part;
    const left = back ? canvas.width - (x + w) * scale : x * scale;
    context.save();
    context.translate(left + (mirror ? w * scale : 0), y * scale);
    if (mirror) context.scale(-1, 1);
    context.drawImage(image, (u + (back ? 2 * d + w : d)) * scale, (v + d) * scale,
      w * scale, h * scale, 0, 0, w * scale, h * scale);
    context.restore();
  }

  for (const part of parts) {
    const legacyUv = legacy ? part.legacyUv : undefined;
    face(part, legacyUv ?? part.uv, Boolean(legacyUv));
    if (!legacy || part.y === 0) face(part, part.outer, false);
  }
}

function drawCape(canvas, image) {
  const scale = image.naturalWidth / 64;
  canvas.width = 10 * scale;
  canvas.height = 16 * scale;
  canvas.getContext("2d").drawImage(image, 12 * scale, scale, canvas.width, canvas.height,
    0, 0, canvas.width, canvas.height);
}

function renderPreview(stage, texture, draw) {
  const canvas = document.createElement("canvas");
  const message = document.createElement("small");
  canvas.setAttribute("aria-hidden", "true");
  message.textContent = "Загружаем…";
  stage.replaceChildren(message);
  texture.then((image) => {
    draw(canvas, image);
    stage.replaceChildren(canvas);
  }).catch(() => {
    message.textContent = "PNG недоступен";
  });
}

function showPlayer(player) {
  document.querySelector("#player-title").textContent = player.username;
  views.replaceChildren();
  downloads.replaceChildren();
  const { default: classic, slim, cape } = player.textures;
  const skin = slim || classic;

  function addView(label, texture, draw) {
    const figure = document.createElement("figure");
    const stage = document.createElement("div");
    const caption = document.createElement("figcaption");
    stage.className = "stage";
    caption.textContent = label;
    renderPreview(stage, texture, draw);
    figure.append(stage, caption);
    views.append(figure);
  }

  function addDownload(id, kind, label) {
    const link = document.createElement("a");
    link.href = textureUrl(id);
    link.download = `${player.username}-${kind}.png`;
    link.textContent = label;
    downloads.append(link);
  }

  if (skin) {
    const texture = loadTexture(skin);
    addView("Спереди", texture, (canvas, image) => drawSkin(canvas, image, { slim: Boolean(slim), back: false }));
    addView("Сзади", texture, (canvas, image) => drawSkin(canvas, image, { slim: Boolean(slim), back: true }));
    addDownload(skin, "skin", "Скачать скин");
  }
  if (cape) {
    addView("Плащ", loadTexture(cape), drawCape);
    addDownload(cape, "cape", "Скачать плащ");
  }
  details.showModal();
}

function addPlayer(player) {
  const card = template.content.cloneNode(true);
  const { default: classic, slim, cape } = player.textures;
  const skin = slim || classic;
  card.querySelector(".player-name").textContent = player.username;
  card.querySelector(".player-kind").textContent = skin ? (cape ? "Скин и плащ" : "Скин") : "Плащ";
  renderPreview(card.querySelector(".stage"), loadTexture(skin || cape),
    skin ? (canvas, image) => drawSkin(canvas, image, { slim: Boolean(slim), back: false }) : drawCape);
  card.querySelector("button").addEventListener("click", () => showPlayer(player));
  gallery.append(card);
}

function setStatus(message) {
  status.textContent = message;
  status.hidden = !message;
}

async function loadPage() {
  activeRequest?.abort();
  const request = new AbortController();
  activeRequest = request;
  more.disabled = true;
  setStatus("Загружаем каталог…");
  try {
    let page;
    let next = cursor;
    do {
      const params = new URLSearchParams({ q: query });
      if (next) params.set("cursor", next);
      const response = await fetch(`/api/catalog?${params}`, { signal: request.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      page = await response.json();
      next = page.nextCursor;
    } while (next && page.players.length === 0);

    if (request.signal.aborted) return;
    cursor = next;
    for (const player of page.players) addPlayer(player);
    setStatus(gallery.children.length ? "" : (query ? "Игроки с таким началом ника не найдены." : "Пока никто не опубликовал скин или плащ."));
    more.hidden = !cursor;
    more.textContent = "Показать ещё";
  } catch {
    if (request.signal.aborted) return;
    setStatus("Не удалось загрузить каталог.");
    more.hidden = false;
    more.textContent = "Повторить";
  } finally {
    if (!request.signal.aborted) more.disabled = false;
  }
}

function startSearch() {
  query = queryInput.value.trim();
  cursor = null;
  gallery.replaceChildren();
  more.hidden = true;
  if (!/^[a-zA-Z0-9_]{0,16}$/.test(query)) {
    activeRequest?.abort();
    setStatus("Введи латинские буквы, цифры или знак подчёркивания.");
    return;
  }
  loadPage();
}

search.addEventListener("submit", (event) => {
  event.preventDefault();
  startSearch();
});
queryInput.addEventListener("input", () => {
  if (!queryInput.value && query) startSearch();
});
more.addEventListener("click", loadPage);

startSearch();
