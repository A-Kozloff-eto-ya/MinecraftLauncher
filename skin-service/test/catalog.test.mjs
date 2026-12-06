import assert from "node:assert/strict";
import test from "node:test";
import { createCatalogHandler } from "../lib/catalog.mjs";

test("lists published textures from existing profiles without exposing private fields", async () => {
  const skin = "a".repeat(64);
  const cape = "b".repeat(64);
  const record = (username, textures) => ({
    record: { ownerHash: "private", profile: { username, textures, privateField: true } },
    etag: "private",
  });
  const calls = [];
  const handle = createCatalogHandler({
    async listProfiles(query, cursor) {
      calls.push({ query, cursor });
      if (cursor) return { profiles: [record("Builder", { cape })], nextCursor: null };
      return {
        profiles: [record("Block", { slim: skin, cape: "bad", secret: cape }), record("Brick", {}), null],
        nextCursor: "next/page+=",
      };
    },
  });
  const first = await handle(new Request("https://test.example/api/catalog?q=B"));
  assert.equal(first.status, 200);
  assert.equal(first.headers.get("cache-control"), "no-store");
  assert.deepEqual(await first.json(), {
    players: [{ username: "Block", textures: { slim: skin } }],
    nextCursor: "next/page+=",
  });
  const next = await handle(new Request("https://test.example/api/catalog?q=b&cursor=next%2Fpage%2B%3D"));
  assert.deepEqual(await next.json(), {
    players: [{ username: "Builder", textures: { cape } }],
    nextCursor: null,
  });
  assert.equal((await handle(new Request("https://test.example/api/catalog?q=..%2F"))).status, 400);
  assert.equal((await handle(new Request("https://test.example/api/catalog", { method: "PUT" }))).status, 405);
  assert.deepEqual(calls, [{ query: "b", cursor: undefined }, { query: "b", cursor: "next/page+=" }]);
});
