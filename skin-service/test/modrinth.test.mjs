import test from "node:test";
import assert from "node:assert/strict";
import { catalog } from "../api/modrinth.mjs";

const request = params => new Request("https://launcher.test/api/modrinth?" + new URLSearchParams(params));
const args = { kind: "mod", loader: "fabric", version: "1.21.1", offset: 20, sort: "relevance", q: "map & hud" };
const hit = { project_id: "ABcd1234", title: "Test", project_type: "mod", icon_url: "https://cdn.modrinth.com/test.png" };

test("searches only Modrinth with the correct loader, version and category for each tab", async () => {
  for (const kind of ["mod", "modpack", "resourcepack", "shader"]) {
    let url, options;
    const response = await catalog(request({ ...args, kind, category: "512x+" }), async (target, init) => {
      url = target;
      options = init;
      return Response.json({ hits: [{ ...hit, project_type: kind, versions: ["ignored"] }], total_hits: 32 });
    });
    assert.equal(url.origin + url.pathname, "https://api.modrinth.com/v2/search");
    const params = url.searchParams, facets = JSON.parse(params.get("facets")).flat();
    assert.equal(params.get("index"), "relevance");
    assert.equal(params.get("query"), args.q);
    assert.equal(params.get("offset"), "20");
    assert.equal(params.get("limit"), "20");
    assert(facets.includes("project_type:" + kind));
    assert(facets.includes("categories:512x+"));
    assert.equal(facets.includes("categories:fabric"), kind === "mod");
    assert.equal(facets.includes("environment!=server_only"), kind === "mod");
    assert.equal(facets.includes("versions:1.21.1"), kind !== "modpack");
    assert.match(options.headers["User-Agent"], /MinecraftLauncher/);
    assert.match(response.headers.get("Vercel-CDN-Cache-Control"), /s-maxage=/);
    const data = await response.json();
    assert.equal(data.total_hits, 32);
    assert.equal(data.hits[0].versions, undefined);
    assert.equal(data.hits[0].icon_url, hit.icon_url);
  }
});

test("returns project descriptions and gallery pictures without unrelated hosts or downloads", async () => {
  const response = await catalog(request({ project: hit.project_id }), async url => {
    assert.equal(url.href, "https://api.modrinth.com/v2/project/ABcd1234");
    return Response.json({ id: hit.project_id, project_type: "mod", title: hit.title, body: "# Details",
      gallery: [{ url: hit.icon_url }, { url: "https://cdn.modrinth.com.example.org/test.png" }], files: ["ignored"] });
  });
  const item = await response.json();
  assert.equal(item.body, "# Details");
  assert.equal(item.project_id, hit.project_id);
  assert.deepEqual(item.gallery, [{ url: hit.icon_url }]);
  assert.equal(item.files, undefined);
});

test("rejects malformed queries and does not cache upstream failures", async () => {
  for (const invalid of [{ project: "../users" }, { offset: -1 }, { q: "x".repeat(161) }, { loader: "unknown" },
    { version: "1:or" }, { category: "x:invalid" }, { kind: "unknown" }, { sort: "invalid" }]) {
    const result = await catalog(request({ ...args, ...invalid }), () => assert.fail("unexpected fetch"));
    assert.equal(result.status, 400);
  }
  assert.equal((await catalog(new Request(request(args), { method: "POST" }))).status, 405);
  const failed = await catalog(request(args), async () => new Response(null, { status: 429 }));
  assert.equal(failed.status, 503);
  assert.equal(failed.headers.get("Cache-Control"), "no-store");
});
