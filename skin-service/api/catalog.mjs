import { createCatalogHandler } from "../lib/catalog.mjs";
import { blobStorage } from "../lib/storage.mjs";

export default {
  fetch: createCatalogHandler(blobStorage),
};
