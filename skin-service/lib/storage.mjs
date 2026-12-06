import { BlobPreconditionFailedError, get, list, put } from "@vercel/blob";

const profilePath = (nickname) => `profiles/${nickname.toLowerCase()}.json`;
const texturePath = (id) => `textures/${id}.png`;
const privateAccess = { access: "private" };

export class ProfileConflict extends Error {}

export const blobStorage = {
  async listProfiles(query, cursor) {
    const page = await list({ prefix: `profiles/${query}`, cursor, limit: 24 });
    const nicknames = page.blobs.flatMap(({ pathname }) => {
      const match = /^profiles\/([a-z0-9_]{3,16})\.json$/.exec(pathname);
      return match ? [match[1]] : [];
    });
    const profiles = await Promise.all(nicknames.map((nickname) => this.readProfile(nickname)));
    return { profiles, nextCursor: page.hasMore ? page.cursor : null };
  },

  async readProfile(nickname) {
    const result = await get(profilePath(nickname), { ...privateAccess, useCache: false });
    if (!result) return null;
    return { record: await new Response(result.stream).json(), etag: result.blob.etag };
  },

  async writeProfile(nickname, record, etag) {
    try {
      await put(profilePath(nickname), JSON.stringify(record), {
        ...privateAccess,
        contentType: "application/json",
        addRandomSuffix: false,
        allowOverwrite: Boolean(etag),
        ifMatch: etag,
      });
    } catch (error) {
      if (error instanceof BlobPreconditionFailedError || (!etag && await this.readProfile(nickname))) {
        throw new ProfileConflict("Профиль обновился. Повтори загрузку.");
      }
      throw error;
    }
  },

  async writeTexture(id, png) {
    await put(texturePath(id), png, {
      ...privateAccess,
      contentType: "image/png",
      addRandomSuffix: false,
      allowOverwrite: true,
    });
  },

  readTexture(id) {
    return get(texturePath(id), privateAccess);
  },
};
