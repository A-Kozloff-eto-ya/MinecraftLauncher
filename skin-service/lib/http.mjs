import { createHash, timingSafeEqual } from "node:crypto";
import { InputError, MAX_IMAGE_BYTES, readTexture } from "./textures.mjs";
import { ProfileConflict } from "./storage.mjs";

const noCache = { "Cache-Control": "no-store" };
const profileCache = { "Cache-Control": "no-store, max-age=0" };
const failure = (status, error, head = false) => head
  ? new Response(null, { status, headers: { ...noCache, "Content-Type": "application/json" } })
  : Response.json({ error }, { status, headers: noCache });
const nicknamePattern = /^[A-Za-z0-9_]{3,16}$/;
const maxRequestBytes = Math.ceil(MAX_IMAGE_BYTES / 3) * 8 + 512;

async function readUpload(request) {
  if (!request.body) return { status: 400 };
  const reader = request.body.getReader();
  const chunks = [];
  let length = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > maxRequestBytes) {
        await reader.cancel().catch(() => {});
        return { status: 413 };
      }
      chunks.push(value);
    }
    return { payload: JSON.parse(Buffer.concat(chunks, length).toString("utf8")) };
  } catch {
    return { status: 400 };
  } finally {
    reader.releaseLock();
  }
}

async function publish(request, nickname, storage) {
  if (!nickname || !nicknamePattern.test(nickname)) return failure(400, "Введи игровой ник.");
  const token = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(request.headers.get("authorization") ?? "")?.[1];
  if (!token) return failure(401, "Лаунчер не отправил ключ публикации.");
  if (Number(request.headers.get("content-length")) > maxRequestBytes) {
    return failure(413, "Каждый PNG должен весить до 1,5 МБ.");
  }
  const ownerHash = createHash("sha256").update(token).digest("hex");
  const previous = await storage.readProfile(nickname);
  if (previous && !timingSafeEqual(Buffer.from(previous.record.ownerHash, "hex"), Buffer.from(ownerHash, "hex"))) {
    return failure(403, "Этот ник уже публиковал текстуры с другой копии лаунчера.");
  }
  const { payload, status } = await readUpload(request);
  if (status === 413) return failure(413, "Каждый PNG должен весить до 1,5 МБ.");
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return failure(400, "Не удалось прочитать запрос загрузки.");
  }
  const hasSkin = Object.hasOwn(payload, "skin");
  const hasCape = Object.hasOwn(payload, "cape");
  const skin = hasSkin && payload.skin !== null ? readTexture(payload.skin, "skin") : null;
  const cape = hasCape && payload.cape !== null ? readTexture(payload.cape, "cape") : null;
  if (!hasSkin && !hasCape) return failure(400, "Выбери скин или плащ.");
  if (!previous && !skin && !cape) return Response.json({ username: nickname, textures: {} }, { headers: noCache });
  const model = payload.model;
  if (skin && model !== "default" && model !== "slim") {
    return failure(400, "Выбери модель рук для скина.");
  }

  const textures = { ...previous?.record.profile.textures };
  if (hasSkin) {
    delete textures.default;
    delete textures.slim;
    if (skin) textures[skin.squareSkin ? model : "default"] = skin.id;
  }
  if (hasCape) {
    if (cape) textures.cape = cape.id;
    else delete textures.cape;
  }

  await Promise.all([skin, cape].filter(Boolean).map(({ id, png }) => storage.writeTexture(id, png)));
  const profile = { username: nickname, textures };
  await storage.writeProfile(nickname, { ownerHash, profile }, previous?.etag);
  return Response.json(profile, { headers: noCache });
}

async function download(request, storage, profileName, textureId) {
  const head = request.method === "HEAD";
  if (textureId && /^[a-f0-9]{64}$/.test(textureId)) {
    const result = await storage.readTexture(textureId);
    if (!result) return failure(404, "Текстура не найдена.", head);
    if (head) await result.stream.cancel();
    return new Response(head ? null : result.stream, {
      headers: {
        "Content-Type": "image/png",
        "Content-Length": String(result.blob.size),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "public, max-age=31536000, immutable",
      },
    });
  }
  const nickname = /^([A-Za-z0-9_]{3,16})\.json$/.exec(profileName ?? "")?.[1];
  if (!nickname) return failure(404, "Профиль не найден.", head);
  const result = await storage.readProfile(nickname);
  if (!result || Object.keys(result.record.profile.textures).length === 0) {
    return failure(404, "Профиль не найден.", head);
  }
  return head
    ? new Response(null, { headers: { ...profileCache, "Content-Type": "application/json" } })
    : Response.json(result.record.profile, { headers: profileCache });
}

export function createHandler(storage) {
  return async (request) => {
    const url = new URL(request.url);
    try {
      if (request.method === "PUT") {
        const publishPrefix = "/csl/publish/";
        if (url.pathname.startsWith(publishPrefix)) {
          return await publish(request, url.pathname.slice(publishPrefix.length), storage);
        }
        if (url.pathname === "/api/skins") {
          return await publish(request, url.searchParams.get("nickname"), storage);
        }
      }
      if (request.method !== "GET" && request.method !== "HEAD") {
        return new Response(null, { status: 405, headers: { Allow: "GET, HEAD, PUT" } });
      }

      const readRoute = /^\/csl\/(?:(textures)\/)?([^/]+)$/.exec(url.pathname);
      if (readRoute) {
        const [, textureRoute, value] = readRoute;
        return await download(request, storage, textureRoute ? null : value, textureRoute ? value : null);
      }
      if (url.pathname === "/api/skins") {
        return await download(request, storage, url.searchParams.get("profile"), url.searchParams.get("texture"));
      }
      return failure(404, "Страница не найдена.", request.method === "HEAD");
    } catch (error) {
      if (error instanceof InputError) return failure(400, error.message);
      if (error instanceof ProfileConflict) return failure(409, error.message);
      console.error("Skin service error", error.name);
      return failure(503, "Хранилище скинов сейчас недоступно.", request.method === "HEAD");
    }
  };
}
