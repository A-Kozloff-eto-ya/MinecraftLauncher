// CLI deployments run from skin-service, while repository builds can see desktop_ui directly.
import { access, copyFile, mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const source = fileURLToPath(new URL("../../desktop_ui/", import.meta.url));
const out = fileURLToPath(new URL("../public/demo/ui/", import.meta.url));
const exists = path => access(path).then(() => true, () => false);
if (await exists(source)) {
  const version = (await readFile(join(source, "../launcher_version.py"), "utf8")).match(/VERSION = "([\d.]+)"/)[1];
  await mkdir(out, { recursive: true });
  for (const dir of ["", "brand", "catalog", "covers", "fonts", "vendor"]) {
    await mkdir(join(out, dir), { recursive: true });
    for (const entry of await readdir(join(source, dir), { withFileTypes: true })) {
      if (!entry.isFile() || entry.name.startsWith("already-open") ||
          !/\.(js|css|svg|png|webp|otf|ttf|txt|LICENSE)$/.test(entry.name)) continue;
      await copyFile(join(source, dir, entry.name), join(out, dir, entry.name));
    }
  }
  const html = await readFile(join(source, "index.html"), "utf8");
  if (!html.includes('src="launcher.js"')) throw Error("Launcher entry point changed");
  await writeFile(join(out, "index.html"), html.replace('src="launcher.js"', 'src="../demo.js"')
    .replace("</head>", '  <link rel="stylesheet" href="../demo.css">\n</head>'));
  const code = await readFile(join(source, "launcher.js"), "utf8");
  await writeFile(join(out, "launcher.js"), code + "\nexport {s, navigate, artwork, closeModal, notify};\n");
  await writeFile(join(out, "version.js"), `export default "${version}";\n`);
}

for (const name of ["index.html", "version.js", "launcher.js", "themes.css", "covers/0.webp", "vendor/marked.esm.js"]) {
  if (!await exists(join(out, name))) throw Error("Missing launcher UI. Run npm run build from skin-service before deploying.");
}
