// Only public catalog reads. Do not proxy arbitrary URLs, cookies or download requests.
const kinds = new Set(["mod", "modpack", "shader", "resourcepack"]);
const sorts = new Set(["downloads", "relevance", "newest", "updated"]);
const loaders = new Set(["fabric", "forge", "neoforge"]);
const projectId = /^[a-zA-Z0-9]{1,16}$/;
const limit = 20;

function catalogUrl(params) {
  const project = params.get("project");
  if (project !== null) {
    return projectId.test(project) ? new URL("https://api.modrinth.com/v2/project/" + project) : null;
  }
  const kind = params.get("kind"), sort = params.get("sort"), offset = params.get("offset");
  const version = params.get("version"), loader = params.get("loader");
  const category = params.get("category"), query = (params.get("q") || "").trim();
  if (!kinds.has(kind) || !sorts.has(sort) || !/^\d{1,6}$/.test(offset) || query.length > 160 ||
      (category && !/^[a-z0-9_+-]{1,48}$/.test(category))) return null;

  const facets = [["project_type:" + kind]];
  if (kind === "mod") {
    if (!loaders.has(loader)) return null;
    facets.push(["categories:" + loader]);
    for (const env of ["dedicated_server_only", "server_only", "server_only_client_optional"]) {
      facets.push(["environment!=" + env]);
    }
  }
  if (kind !== "modpack") {
    if (!version || !/^[a-zA-Z0-9._-]{1,32}$/.test(version)) return null;
    facets.push(["versions:" + version]);
  }
  if (category) facets.push(["categories:" + category]);
  const url = new URL("https://api.modrinth.com/v2/search");
  url.search = new URLSearchParams({ query, facets: JSON.stringify(facets), limit, offset, index: sort });
  return url;
}

function image(url) {
  return typeof url === "string" && url.startsWith("https://cdn.modrinth.com/") ? url : "";
}

function summary(item) {
  const id = item.project_id ?? item.id;
  if (!id || !projectId.test(id) || !kinds.has(item.project_type) || typeof item.title !== "string") {
    throw Error("Unexpected project");
  }
  return {
    project_id: id, project_type: item.project_type, slug: item.slug, title: item.title,
    description: item.description, author: item.author, organization: item.organization,
    downloads: item.downloads, display_categories: item.display_categories ?? item.categories ?? [],
    icon_url: image(item.icon_url)
  };
}

export async function catalog(request, fetchApi = fetch) {
  if (request.method !== "GET") return new Response(null, { status: 405, headers: { Allow: "GET" } });
  const url = catalogUrl(new URL(request.url).searchParams);
  if (!url) return new Response(null, { status: 400 });
  try {
    const response = await fetchApi(url, {
      headers: { "User-Agent": "A-Kozloff-eto-ya/MinecraftLauncher-Demo (https://minecraftlauncher-app.vercel.app)" },
      redirect: "error", signal: AbortSignal.timeout(5000)
    });
    if (!response.ok) throw Error("Catalog unavailable");
    const data = await response.json();
    let result;
    if (url.pathname === "/v2/search") {
      if (!Number.isSafeInteger(data.total_hits)) throw Error("Invalid search result");
      result = { hits: data.hits.slice(0, limit).map(summary), total_hits: data.total_hits };
    } else {
      result = { ...summary(data), body: (data.body || "").slice(0, 150000),
        gallery: (data.gallery || []).slice(0, 24).map(p => ({ url: image(p.url) })).filter(p => p.url) };
    }
    return Response.json(result, { headers: {
      "Cache-Control": "public, max-age=60",
      "Vercel-CDN-Cache-Control": "public, s-maxage=600, stale-while-revalidate=1800"
    } });
  } catch {
    return Response.json({ unavailable: true }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}

export default { fetch: request => catalog(request) };
