import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import test from "node:test";
import pngjs from "pngjs";
import { createHandler } from "../lib/http.mjs";
import { ProfileConflict } from "../lib/storage.mjs";

const { PNG } = pngjs;

function memoryStorage() {
  const profiles = new Map();
  const textures = new Map();
  let version = 0;
  return {
    async readProfile(nickname) {
      return profiles.get(nickname.toLowerCase());
    },
    async writeProfile(nickname, record, etag) {
      const key = nickname.toLowerCase();
      if (profiles.get(key)?.etag !== etag) throw new ProfileConflict("Профиль обновился.");
      profiles.set(key, { record, etag: String(++version) });
    },
    async writeTexture(id, png) {
      textures.set(id, png);
    },
    async readTexture(id) {
      const png = textures.get(id);
      return png && { stream: new Response(png).body, blob: { size: png.length } };
    },
  };
}

function put(handle, nickname, token, body, rewritten = false) {
  const route = rewritten ? "/api/skins?nickname=" : "/csl/publish/";
  return handle(new Request(`https://test.example${route}${encodeURIComponent(nickname)}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }));
}

function image(width, height, paint) {
  const png = new PNG({ width, height });
  paint(png.data, width);
  return PNG.sync.write(png).toString("base64");
}

const opaqueSkin = image(64, 64, (data) => data.fill(255));

test("missing profiles and textures return the GET status without a body on HEAD", async () => {
  const handle = createHandler(memoryStorage());
  for (const path of ["/csl/Missing.json", "/csl/textures/" + "a".repeat(64), "/missing"]) {
    const url = "https://test.example" + path;
    const get = await handle(new Request(url));
    const head = await handle(new Request(url, { method: "HEAD" }));
    assert.equal(get.status, 404);
    assert.equal(head.status, get.status);
    assert.equal(head.headers.get("content-type"), get.headers.get("content-type"));
    assert.equal(head.body, null);
    assert.ok((await get.json()).error);
  }
});
const oneSidedCape = image(64, 32, (data, width) => {
  const firstPanelPixel = (width + 1) * 4;
  data.set([220, 100, 25, 255], firstPanelPixel);
});

test("publishes both PNGs, serves a CustomSkinAPI profile and protects nicknames", async () => {
  const handle = createHandler(memoryStorage());
  const token = randomBytes(32).toString("base64url");
  assert.equal((await handle(new Request("https://test.example/csl/Alex123.json"))).status, 404);
  const saved = await put(handle, "Alex123", token, { skin: opaqueSkin, cape: oneSidedCape, model: "slim" });
  assert.equal(saved.status, 200);
  const profile = await saved.json();
  assert.deepEqual(Object.keys(profile).sort(), ["textures", "username"]);
  assert.equal(profile.username, "Alex123");
  assert.match(profile.textures.slim, /^[a-f0-9]{64}$/);
  assert.match(profile.textures.cape, /^[a-f0-9]{64}$/);

  const caseInsensitive = await handle(new Request("https://test.example/csl/alex123.json"));
  const rewritten = await handle(new Request("https://test.example/api/skins?profile=alex123.json"));
  assert.equal(caseInsensitive.headers.get("cache-control"), "no-store, max-age=0");
  assert.deepEqual(await caseInsensitive.json(), profile);
  assert.deepEqual(await rewritten.json(), profile);
  const head = await handle(new Request("https://test.example/csl/alex123.json", { method: "HEAD" }));
  assert.equal(head.headers.get("cache-control"), "no-store, max-age=0");

  const textureUrl = `https://test.example/csl/textures/${profile.textures.cape}`;
  const texture = await handle(new Request(textureUrl));
  assert.equal(texture.headers.get("content-type"), "image/png");
  const capeBuffer = Buffer.from(await texture.arrayBuffer());
  const cape = PNG.sync.read(capeBuffer);
  assert.deepEqual(cape.data.subarray(65 * 4, 66 * 4), cape.data.subarray(76 * 4, 77 * 4));
  assert.equal(Number(texture.headers.get("content-length")), capeBuffer.length);
  assert.equal((await handle(new Request(textureUrl, { method: "HEAD" }))).status, 200);

  const duplicate = await put(handle, "aLeX123", randomBytes(32).toString("base64url"), { skin: opaqueSkin, model: "default" });
  assert.equal(duplicate.status, 403);
  const switched = await put(handle, "Alex123", token, { skin: opaqueSkin, model: "default" }, true);
  const modified = await switched.json();
  assert.equal(modified.textures.cape, profile.textures.cape);
  assert.equal(modified.textures.default, profile.textures.slim);
  assert.equal(modified.textures.slim, undefined);
});

test("rejects malformed, unauthorized and concurrent uploads without changing the saved profile", async () => {
  const storage = memoryStorage();
  const handle = createHandler(storage);
  const token = randomBytes(32).toString("base64url");
  const badSize = image(32, 32, (data) => data.fill(255));
  for (const payload of [{}, { skin: "not png" }, { cape: badSize }, { skin: opaqueSkin, model: "bad" }]) {
    assert.equal((await put(handle, "Steve", token, payload)).status, 400);
  }
  assert.equal((await put(handle, "Steve", "bad", { cape: oneSidedCape })).status, 401);
  assert.equal((await put(handle, "../Steve", token, { cape: oneSidedCape })).status, 400);
  assert.equal(await storage.readProfile("Steve"), undefined);

  const updates = await Promise.all([
    put(handle, "Steve", token, { skin: opaqueSkin, model: "slim" }),
    put(handle, "Steve", token, { cape: oneSidedCape }),
  ]);
  assert.deepEqual(updates.map((response) => response.status).sort(), [200, 409]);
  const record = (await storage.readProfile("Steve")).record;
  assert.match(record.ownerHash, /^[a-f0-9]{64}$/);
  assert.equal(Object.keys(record.profile.textures).length, 1);
});

test("enforces the upload size while reading when Content-Length is absent", async () => {
  const storage = memoryStorage();
  const handle = createHandler(storage);
  const token = randomBytes(32).toString("base64url");
  const body = new ReadableStream({
    start(controller) {
      for (let index = 0; index < 5; index++) controller.enqueue(new Uint8Array(1024 * 1024));
      controller.close();
    },
  });
  const request = new Request("https://test.example/csl/publish/TestProfile", {
    method: "PUT", headers: { Authorization: `Bearer ${token}` }, body, duplex: "half",
  });
  assert.equal((await handle(request)).status, 413);
  assert.equal(await storage.readProfile("TestProfile"), undefined);
});

test("clears selected textures without releasing the nickname", async () => {
  const storage = memoryStorage();
  const handle = createHandler(storage);
  const token = randomBytes(32).toString("base64url");
  const stranger = randomBytes(32).toString("base64url");
  const profileRequest = () => new Request("https://test.example/csl/SkinOwner.json");

  assert.equal((await put(handle, "SkinOwner", stranger, { cape: null })).status, 200);
  assert.equal(await storage.readProfile("SkinOwner"), undefined);
  assert.equal((await put(handle, "SkinOwner", token, { skin: opaqueSkin, cape: oneSidedCape, model: "slim" })).status, 200);
  assert.equal((await put(handle, "SkinOwner", stranger, { skin: null })).status, 403);
  assert.equal((await put(handle, "SkinOwner", token, { cape: null })).status, 200);
  const withoutCape = await (await handle(profileRequest())).json();
  assert.deepEqual(Object.keys(withoutCape.textures), ["slim"]);

  assert.equal((await put(handle, "SkinOwner", token, { skin: null })).status, 200);
  assert.equal((await handle(profileRequest())).status, 404);
  assert.equal((await put(handle, "SkinOwner", stranger, { cape: oneSidedCape })).status, 403);
  assert.equal((await put(handle, "SkinOwner", token, { cape: oneSidedCape })).status, 200);
  const capeOnly = await (await handle(profileRequest())).json();
  assert.deepEqual(Object.keys(capeOnly.textures), ["cape"]);
});
