const cacheHeaders = { "Cache-Control": "no-store" };
const texturePattern = /^[a-f0-9]{64}$/;

export function createCatalogHandler(storage) {
  return async (request) => {
    if (request.method !== "GET") {
      return new Response(null, { status: 405, headers: { Allow: "GET" } });
    }
    const params = new URL(request.url).searchParams;
    const query = params.get("q") ?? "";
    const cursor = params.get("cursor") || undefined;
    if (!/^[a-zA-Z0-9_]{0,16}$/.test(query) || (cursor && cursor.length > 1024)) {
      return Response.json({ error: "Некорректный запрос каталога." }, { status: 400, headers: cacheHeaders });
    }

    try {
      const { profiles, nextCursor } = await storage.listProfiles(query.toLowerCase(), cursor);
      const players = [];
      for (const result of profiles) {
        const profile = result?.record?.profile;
        if (!/^[a-zA-Z0-9_]{3,16}$/.test(profile?.username ?? "")) continue;
        const textures = {};
        for (const kind of ["default", "slim", "cape"]) {
          const id = profile.textures?.[kind];
          if (typeof id === "string" && texturePattern.test(id)) textures[kind] = id;
        }
        if (Object.keys(textures).length) players.push({ username: profile.username, textures });
      }
      return Response.json({ players, nextCursor }, { headers: cacheHeaders });
    } catch (error) {
      console.error("Skin catalog error", error.name);
      return Response.json({ error: "Хранилище скинов сейчас недоступно." }, { status: 503, headers: cacheHeaders });
    }
  };
}
