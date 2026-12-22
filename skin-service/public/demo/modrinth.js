import samples from "./projects.js";
import { marked } from "./ui/vendor/marked.esm.js";

// Keep the site's image policy when rendering project descriptions. The shared
// renderer still rebuilds all content using its normal tag and URL allowlists.
marked.use({
  walkTokens(token) {
    if (token.type === "html") token.text = token.text.replace(/\sstyle(?=\s*=)/gi, " data-style");
  },
  hooks: {
    postprocess(html) {
      const template = document.createElement("template");
      template.innerHTML = html;
      for (const img of template.content.querySelectorAll("img")) {
        if (!img.getAttribute("src")?.startsWith("https://cdn.modrinth.com/")) {
          img.replaceWith(img.alt || "");
        }
      }
      return template.innerHTML;
    }
  }
});

const projects = new Map(samples.map(item => [item.project_id, item]));
const requests = new Map();
export const byProject = id => projects.get(id);
export let source = "";

async function read(params, signal) {
  const response = await fetch("/api/modrinth?" + new URLSearchParams(params), {
    credentials: "omit", signal: signal || AbortSignal.timeout(6500)
  });
  if (!response.ok) throw Error("Каталог временно недоступен.");
  const data = await response.json();
  if (data.unavailable) throw Error("Каталог временно недоступен.");
  return data;
}

function localResults({ kind, category, query, sort }) {
  const hits = samples.filter(x => x.project_type === kind &&
    (!category || x.categories.includes(category)) &&
    [x.title, x.author, x.description].some(v => v.toLowerCase().includes(query.toLowerCase())));
  if (sort === "downloads") hits.sort((x, y) => y.downloads - x.downloads);
  if (sort === "newest" || sort === "updated") hits.reverse();
  return { hits, total_hits: hits.length };
}

export function cancelSearch(request) {
  requests.get(request)?.abort();
}

export async function search(args, profile) {
  const { kind, sort, category, query, offset, request } = args;
  const params = { kind, sort, offset, category, q: query.slice(0, 160) };
  if (kind !== "modpack") params.version = profile.version;
  if (kind === "mod") params.loader = profile.loader;
  const controller = new AbortController();
  requests.set(request, controller);
  let result;
  try {
    result = await read(params, AbortSignal.any([controller.signal, AbortSignal.timeout(6500)]));
    controller.signal.throwIfAborted();
    for (const hit of result.hits) projects.set(hit.project_id, hit);
    source = "Modrinth";
  } catch (error) {
    // A failed next page must not mix in examples or replace the live results.
    if (controller.signal.aborted) throw error;
    if (offset) throw Error("Не удалось загрузить следующую страницу.");
    result = localResults(args);
    source = "Modrinth недоступен · Показаны примеры";
  } finally {
    requests.delete(request);
  }
  window.dispatchEvent(new Event("catalog-source"));
  return result;
}

export async function project(id) {
  const item = byProject(id);
  try {
    return await read({ project: id });
  } catch {
    if (!item) throw Error("Не удалось загрузить проект. Попробуй ещё раз.");
    return { ...item, body: "Полное описание временно недоступно.\n\n" +
      (item.author ? "**Автор** · " + item.author + "\n\n" : "") +
      "**Категории** · " + item.display_categories.join(", ") };
  }
}
