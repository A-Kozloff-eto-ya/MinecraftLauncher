// Run with Node.js 22+ to rebuild the launcher assets and export all choices to build/icons.
const active = 'cartographer';
// Pixel art on three 16 x 16 faces. Coordinates are in a 256px square.
// The two horizontal axes project to (+/-120, 55.25) and the vertical to (0, 145.5).
const fs = require('node:fs');
const {join} = require('node:path');
const {crc32, deflateSync} = require('node:zlib');

function texture(palette, rows) {
  const pixels = rows;
  if (pixels.length !== 16 || pixels.some(row => row.length !== 16)) {
    throw Error('Expected 16x16: ' + pixels.filter(row => row.length !== 16).join(', '));
  }
  return pixels.flatMap(row => Array.from(row, key => {
    if (!palette[key]) throw Error('Unknown color ' + key);
    return palette[key].match(/../g).map(pair => parseInt(pair, 16));
  }));
}

function chunk(name, data) {
  const buffer = Buffer.alloc(12 + data.length);
  buffer.writeUInt32BE(data.length, 0);
  buffer.write(name, 4);
  data.copy(buffer, 8);
  buffer.writeUInt32BE(crc32(buffer.subarray(4, -4)), buffer.length - 4);
  return buffer;
}

function render({top, left, right}, size) {
  const slope = 55.25 / 120;
  function sample(x, y) {
    const dx = x - 128, rise = Math.abs(dx) * slope;
    if (Math.abs(dx) >= 120 || y < rise || y >= 256 - rise) return;
    if (y < 110.5 - rise) {
      const col = Math.floor(8 * (y / 55.25 + dx / 120));
      const row = Math.floor(8 * (y / 55.25 - dx / 120));
      return top[row * 16 + col];
    }
    const col = Math.floor((dx < 0 ? x - 8 : dx) * 16 / 120);
    const row = Math.floor((y + rise - 110.5) * 16 / 145.5);
    return (dx < 0 ? left : right)[row * 16 + col];
  }
  // Sample the projected faces directly at each Windows size, including at the silhouette.
  const steps = Math.max(4, Math.ceil(384 / size)), scale = 256 / size;
  const raw = Buffer.alloc(size * (4 * size + 1));
  let offset = 0;
  for (let y = 0; y < size; ++y) {
    offset++;
    for (let x = 0; x < size; ++x) {
      let red = 0, green = 0, blue = 0, hits = 0;
      for (let j = 0; j < steps; ++j) {
        for (let i = 0; i < steps; ++i) {
          const rgb = sample((x + (i + .5) / steps) * scale, (y + (j + .5) / steps) * scale);
          if (!rgb) continue;
          red += rgb[0]; green += rgb[1]; blue += rgb[2]; hits++;
        }
      }
      if (hits) {
        raw[offset] = Math.round(red / hits);
        raw[offset + 1] = Math.round(green / hits);
        raw[offset + 2] = Math.round(blue / hits);
        raw[offset + 3] = Math.round(255 * hits / (steps * steps));
      }
      offset += 4;
    }
  }
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header[8] = 8; header[9] = 6;
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'), chunk('IHDR', header),
    chunk('IDAT', deflateSync(raw, {level: 9})), chunk('IEND', Buffer.alloc(0))]);
}

// PNG-compressed icon entries, including the fractional scaling steps used by Windows.
function pack(images) {
  const header = Buffer.alloc(6 + 16 * images.size);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(images.size, 4);
  let pos = 6, offset = header.length;
  for (const [width, data] of images) {
    header[pos] = header[pos + 1] = width % 256;
    header.writeUInt16LE(1, pos + 4);
    header.writeUInt16LE(32, pos + 6);
    header.writeUInt32LE(data.length, pos + 8);
    header.writeUInt32LE(offset, pos + 12);
    pos += 16;
    offset += data.length;
  }
  return Buffer.concat([header, ...images.values()]);
}

const designs = require('./blocks.json');
const root = join(__dirname, '..');
const sizes = [16, 20, 24, 28, 32, 40, 48, 64, 96, 128, 256];
const output = join(root, 'build/icons');
const brand = join(root, 'desktop_ui/brand');
if (!Object.hasOwn(designs, active)) throw Error('Unknown block: ' + active);
fs.mkdirSync(output, {recursive: true});
fs.mkdirSync(brand, {recursive: true});
for (const [name, {palette, top, left, right}] of Object.entries(designs)) {
  const face = rows => texture(palette, rows);
  const block = {top: face(top), left: face(left), right: face(right)};
  const images = new Map(sizes.map(size => [size, render(block, size)]));
  const ico = pack(images);
  fs.writeFileSync(join(output, name + '.ico'), ico);
  fs.writeFileSync(join(output, name + '.png'), images.get(256));
  if (name === active) {
    fs.writeFileSync(join(root, 'assets/launcher.ico'), ico);
    for (const size of [16, 32, 48, 128, 256]) {
      fs.writeFileSync(join(brand, size + '.png'), images.get(size));
    }
  }
}
