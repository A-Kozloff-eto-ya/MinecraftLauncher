import { createHandler } from "../lib/http.mjs";
import { blobStorage } from "../lib/storage.mjs";

export default {
  fetch: createHandler(blobStorage),
};
