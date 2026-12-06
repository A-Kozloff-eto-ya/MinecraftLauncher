import { createHash } from "node:crypto";
import pngjs from "pngjs";

const { PNG } = pngjs;
const PNG_SIGNATURE = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
export const MAX_IMAGE_BYTES = 1_500_000;

export class InputError extends Error {}

function prepareCape(image) {
  const scale = image.width / 64;
  const panelWidth = 10 * scale;
  const leftX = scale;
  const rightX = 12 * scale;
  const panelBottom = 17 * scale;
  const pixel = (x, y) => (y * image.width + x) * 4;

  function hasArtwork(startX) {
    for (let y = scale; y < panelBottom; y++) {
      for (let x = startX; x < startX + panelWidth; x++) {
        if (image.data[pixel(x, y) + 3] !== 0) return true;
      }
    }
    return false;
  }

  const leftHasArt = hasArtwork(leftX);
  const rightHasArt = hasArtwork(rightX);
  if (leftHasArt === rightHasArt) return;
  const from = leftHasArt ? leftX : rightX;
  const to = leftHasArt ? rightX : leftX;
  for (let y = scale; y < panelBottom; y++) {
    image.data.copy(image.data, pixel(to, y), pixel(from, y), pixel(from + panelWidth, y));
  }
}

export function readTexture(encoded, kind) {
  if (typeof encoded !== "string" || !encoded || encoded.length > Math.ceil(MAX_IMAGE_BYTES / 3) * 4) {
    throw new InputError("Выбери PNG размером до 1,5 МБ.");
  }
  const bytes = Buffer.from(encoded, "base64");
  if (bytes.toString("base64") !== encoded) throw new InputError("Не удалось прочитать данные PNG.");
  if (bytes.length < 33 || !bytes.subarray(0, 8).equals(PNG_SIGNATURE)
      || bytes.readUInt32BE(8) !== 13 || bytes.toString("ascii", 12, 16) !== "IHDR") {
    throw new InputError("Файл должен быть изображением PNG.");
  }
  const width = bytes.readUInt32BE(16);
  const height = bytes.readUInt32BE(20);
  const squareSkin = kind === "skin" && height === width;
  if (width < 64 || width > 1024 || width % 64 !== 0 || (!squareSkin && height * 2 !== width)) {
    const sizes = kind === "skin" ? "64×64 или 64×32" : "64×32";
    throw new InputError(`Используй PNG ${sizes} или кратный размер до 1024 пикселей по ширине.`);
  }
  let image;
  try {
    image = PNG.sync.read(bytes);
  } catch {
    throw new InputError("Не удалось прочитать PNG. Проверь файл и попробуй снова.");
  }
  if (kind === "cape") prepareCape(image);
  const png = PNG.sync.write(image, { colorType: 6 });
  return { id: createHash("sha256").update(png).digest("hex"), png, squareSkin };
}
