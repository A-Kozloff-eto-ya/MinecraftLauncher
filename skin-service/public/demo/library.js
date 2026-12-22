import version from "./ui/version.js";
import projects from "./projects.js";
import samples from "./looks.js";

// Only this tab owns the simulated launcher data. Never forward a command to a desktop or skin service.
const now = Math.floor(Date.now() / 1000);
const names = { fabric: "Fabric", forge: "Forge", neoforge: "NeoForge", vanilla: "Vanilla" };
const releases = ["1.21.4", "1.21.1", "1.21", "1.20.6", "1.20.4", "1.20.1", "1.19.4", "1.19.2"];
const profiles = [], trash = [], activity = {};
const state = {
  profiles, activity, nickname: "Player", memory: "4096", recommendedMemory: 6144, java: "",
  theme: "default", autoUpdate: false, reduceMotion: false, recent: [], skinService: false,
  launcherUpdate: { current: version, supported: true, phase: "current" }
};
const library = { favorites: {}, recent: {} };
const sessions = new Map(), contents = new Map();
const recent = [{ title: "Проверка файлов", outcome: "Готово", date: now - 900, seconds: 12 }];
const backups = [];
let retention = { count: 5, days: 30, mib: 2048 };
const find = id => profiles.find(p => p.id === id);
let serial = 0;
const take = (rows, id) => {
  const index = rows.findIndex(row => row.id === id);
  if (index < 0) throw Error("Объект не найден.");
  return rows.splice(index, 1)[0];
};

function create({ name, loader, version }, copy) {
  if (!name.trim()) throw Error("Введи название сборки.");
  const id = "build-" + ++serial;
  const data = copy ? structuredClone(copy) : { mods: [], worlds: [], packs: [], history: [] };
  profiles.push({ id, name: name.trim(), version, loader, edition: version + " · " + names[loader],
    memory: null, installed: true, modCount: data.mods.length });
  contents.set(id, data);
  state.selected = id;
  return id;
}

function mod(item, version = "1.0.0") {
  return { name: item.title, project: item.project_id, file: item.slug + ".jar",
    enabled: true, version, versioned: true, icon: item.icon_url };
}

// The demo catalogue is intentionally local. Use the same pixel art as the launcher.
export async function initLibrary() {
  const sheet = new Image();
  sheet.src = "theme-items.svg";
  await sheet.decode();
  const surface = document.createElement("canvas");
  surface.width = surface.height = 52;
  const ctx = surface.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  projects.forEach((project, i) => {
    ctx.fillStyle = ["#34464c", "#405d3c", "#46486b", "#573d38"][i % 4];
    ctx.fillRect(0, 0, 52, 52);
    ctx.drawImage(sheet, (i % 6) * 13, 0, 13, 13, 6, 6, 39, 39);
    project.icon_url = surface.toDataURL();
  });
  const builds = [
    ["Тихая долина", "fabric", "1.21.1", 3],
    ["Мастерская Create", "forge", "1.20.1", 5],
    ["Небесный остров", "neoforge", "1.21.1", 4],
    ["Сакура", "vanilla", "1.21.4", 0],
    ["Зимняя долина", "fabric", "1.20.1", 2]
  ];
  for (const [i, [name, loader, version, count]] of builds.entries()) {
    const id = create({ name, loader, version });
    const data = contents.get(id);
    data.mods = projects.slice(0, count).map((item, index) => mod(item, ["0.110.0","0.6.1","1.8.1","1.7.2","15.0.1"][index]));
    if (count > 2) data.mods[2].enabled = false;
    data.worlds = ["Северный порт", "Город в горах", "Острова"].slice(0, i ? 1 : 3)
      .map((title, j) => ({ title, folder: title, date: now - j * 86400, version, state: "ok", message: "" }));
    const lastPlayed = now - (i + 1) * 86400;
    Object.assign(find(id), { lastPlayed, log: true, modCount: count });
    sessions.set(id, { date: lastPlayed, count: 17 - i * 3, seconds: 93200 - i * 21000, duration: 1740 });
  }
  trash.push(profiles.pop());
  state.recent = profiles.slice(0, 2).map(p => p.id);
  state.selected = state.recent[0];
  const first = profiles[0];
  for (const w of contents.get(first.id).worlds) backup(first, w);
}

function backup(p, world) {
  backups.unshift({ ...world, key: "backup-" + ++serial, profile: p.id, build: p.name,
    reason: "Вручную", size: 32 * 1024 ** 2, contentIndex: true, date: now });
}

const looks = Object.entries(samples).map(([id, s]) => ({
  id, name: s.name, thumbnail: s.thumbnail, model: s.model, custom: false, cape: false
}));
function copyLook(look, name) {
  const id = "look-" + ++serial;
  samples[id] = { ...samples[look.id] };
  looks.unshift({ ...look, id, name, custom: true });
  return id;
}
copyLook(looks.find(l => l.id === "game-noor"), "Путешественник");
const appearance = { looks, active: "game-steve", shared: false, enabled: true, needsConsent: false };

let pending;
function plan(title, label, apply, details = {}) {
  const token = "plan-" + ++serial;
  pending = { token, apply };
  return { token, title, label, lines: ["Изменения действуют только в демоверсии."], ...details };
}

function changeVersions(data, selected) {
  const changes = data.mods.filter(m => selected[m.project]).map(m => ({
    title: m.name, project: m.project, old: m.version, new: selected[m.project], enabled: m.enabled
  }));
  return plan("Изменить версии модов", "Применить", () => {
    for (const change of changes) data.mods.find(m => m.project === change.project).version = change.new;
    data.history.unshift({ ...changes[0], changes, key: String(++serial), date: now });
  }, { modUpdates: changes });
}

function run(cmd, a) {
  const id = a.identifier || state.selected;
  const p = find(id), data = contents.get(id);
  const item = projects.find(x => x.project_id === a.project);
  const look = looks.find(l => l.id === a.look);
  const installed = () => data ? [...data.mods.map(m => m.project), ...data.packs] : [];
  switch (cmd) {
    case "snapshot": return state;
    case "activity": return activity;
    case "select": state.selected = id; return;
    case "theme": state.theme = a.theme; return a.theme;
    case "settings":
      if (!/^[a-z0-9_]{3,16}$/i.test(a.nickname)) throw Error("Введи ник из 3–16 латинских букв, цифр или знаков подчёркивания.");
      if (!(Number(a.memory) >= 1024 && Number(a.memory) <= 32768)) throw Error("Укажи от 1024 до 32768 МБ памяти.");
      Object.assign(state, { nickname: a.nickname, memory: a.memory, java: a.java, reduceMotion: a.reduce_motion });
      return;
    case "auto_update": return state.autoUpdate = a.enabled;
    case "update_status": case "update_check": return state.launcherUpdate;
    case "versions": return { versions: releases.map(id => ({ id, type: "release" })).concat({ id: "24w33a", type: "snapshot" }),
      loaders: { fabric: releases, forge: releases, neoforge: releases } };
    case "statistics": return profiles.map(p => ({ name: p.name, live: 0, ...sessions.get(p.id) }));
    case "downloads": return { active: activity, recent };
    case "create": return create(a);
    case "edit":
      if (!a.name.trim()) throw Error("Введи название сборки.");
      p.name = a.name.trim(); p.memory = Number(a.memory) || null; return;
    case "copy": {
      const copy = create({ ...p, name: a.name }, data);
      if (!a.worlds) contents.get(copy).worlds = [];
      find(copy).cover = p.cover;
      return copy;
    }
    case "delete":
      trash.unshift(take(profiles, id));
      state.recent = state.recent.filter(key => key !== id);
      if (state.selected === id) state.selected = profiles[0]?.id;
      return;
    case "trash": return trash;
    case "restore_build": profiles.push(take(trash, id)); state.selected = id; return;
    case "purge_build": take(trash, id); contents.delete(id); return;
    case "cover_shots": return [];
    case "cover_save":
      p.cover = { ...a.style, icon: a.icon === "" ? null : a.icon ? "brand/256.png" : a.style.icon };
      return;
    case "cover_preview": return a.icon ? "brand/256.png" : "covers/8.webp";
    case "cover_image": return "covers/8.webp";
    case "file_places": return [{ name: "Примеры", path: "Демо" }];
    case "file_browse": {
      const name = a.purpose === "cover" ? "Горное озеро.webp" : "Путник.png";
      return { path: "Демо", parent: null, entries: [{ name, path: "Демо/" + name, folder: false }] };
    }
    case "appearance": return appearance;
    case "avatar_textures": return { ...samples[a.look], slim: (a.model || look.model) === "slim" };
    case "skin_equip": appearance.active = a.look; appearance.enabled = a.enabled; return;
    case "skin_add": return copyLook(looks.find(l => l.id === "game-kai"), "Путник");
    case "skin_copy_default": return copyLook(look, look.name + " · копия");
    case "skin_edit": Object.assign(look, { name: a.name, model: a.model }); return;
    case "skin_delete":
      take(looks, a.look); delete samples[a.look];
      if (appearance.active === a.look) appearance.active = "game";
      return;
    case "catalog_library":
      if (a.action === "clear") library.recent = {};
      if (a.action === "view") library.recent[a.project] = a.title;
      if (a.action === "favorite") {
        if (Object.hasOwn(library.favorites, a.project)) delete library.favorites[a.project];
        else library.favorites[a.project] = a.title;
      }
      return library;
    case "project": return { ...item, body: "**Автор** · " + item.author + "\n\n**Категории** · " + item.display_categories.join(", ") };
    case "search": {
      const hits = projects.filter(x => x.project_type === a.kind &&
        (!a.category || x.categories.includes(a.category)) &&
        [x.title, x.author, x.description].some(v => v.toLowerCase().includes(a.query.toLowerCase())));
      if (a.sort === "downloads") hits.sort((x, y) => y.downloads - x.downloads);
      if (a.sort === "newest" || a.sort === "updated") hits.reverse();
      return { hits: hits.slice(a.offset), total_hits: hits.length, installed: installed() };
    }
    case "cancel_search": return;
    case "install": case "pack_plan": return plan("Установить " + item.title, "Установить", () => {
      if (a.kind === "modpack") {
        return { confirm: true, ...plan("Создать сборку", "Создать", values =>
          create({ name: values.name, loader: "fabric", version: "1.21.1" }), { name: item.title }) };
      }
      if (cmd === "install") {
        if (!installed().includes(a.project)) data.mods.push(mod(item));
        p.modCount = data.mods.length;
        return { installed: installed(), modCount: p.modCount };
      }
      data.packs.push(a.project);
      return { installed: item.title };
    });
    case "commit": {
      if (!pending || pending.token !== a.token) throw Error("Выбери действие ещё раз.");
      const { apply } = pending;
      pending = null;
      return apply(a.values);
    }
    case "cancel": if (pending?.token === a.token) pending = null; return;
    case "mods": return { mods: data.mods, undo: data.history[0] };
    case "mod_icons": return {};
    case "toggle_mod": {
      const m = data.mods.find(m => m.file === a.filename);
      m.enabled = !m.enabled;
      return;
    }
    case "remove_mod":
      data.mods = data.mods.filter(m => m.file !== a.filename);
      p.modCount = data.mods.length; return;
    case "mod_history": return data.history;
    case "mod_versions": {
      const m = data.mods.find(m => m.project === a.project);
      return { title: m.name, current: m.version, currentId: m.version,
        versions: ["1.0.0","1.1.0","1.2.0"].map(version => ({ version, id: version, channel: "release", notes: "Пример совместимой версии." })) };
    }
    case "mod_updates": return { token: "scan", checked: data.mods.length, local: 0, unavailable: [],
      updates: data.mods.filter(m => m.version !== "1.2.0").map(m => ({ project: m.project, title: m.name, current: m.version,
        enabled: m.enabled, choices: [{ id: "1.2.0", version: "1.2.0" }] })) };
    case "mod_update_notes": return "Пример совместимой версии.";
    case "mod_updates_preflight": return {};
    case "mod_updates_plan": return changeVersions(data, a.selected);
    case "mod_version_plan": return changeVersions(data, { [a.project]: a.version });
    case "mod_version_undo":
      for (const record of data.history.splice(0, a.key ? data.history.findIndex(x => x.key === a.key) + 1 : 1)) {
        for (const change of record.changes) {
          const m = data.mods.find(m => m.project === change.project);
          if (m) m.version = change.old;
        }
      }
      return;
    case "worlds": return { quick: true, worlds: data.worlds };
    case "world_backup": backup(p, data.worlds.find(w => w.folder === a.folder)); return;
    case "backups": return backups;
    case "verify_backup": return true;
    case "repair": return { messages: ["Проверка выполнена на демонстрационных данных."] };
    case "delete_backup": backups.splice(backups.findIndex(b => b.key === a.key), 1); return;
    case "retention":
      if (!a.policy) return retention;
      if (a.save) retention = a.policy;
      return { count: 0, size: 0 };
    case "world_copy": case "restore_world": {
      const original = a.key ? backups.find(b => b.key === a.key) : data.worlds.find(w => w.folder === a.folder);
      contents.get(a.target || id).worlds.push({ ...original, title: a.name, folder: a.name });
      return;
    }
    case "health": return { runtime: names[p.loader], java: "Java 21 · x64", issues: [], worlds: data.worlds.length,
      enabled: data.mods.filter(m => m.enabled).length, mods: data.mods.length, free: 48 * 1024 ** 3 };
    case "compare": return data.mods.map((m, i) => ({ left: m.name, right: contents.get(a.other).mods[i]?.name || "—" }));
    case "java_list": return [21, 17, 8].map(n => ({ version: String(n), vendor: "Eclipse Temurin", arch: "amd64",
      path: "demo/game/runtime/java-" + n + "/bin/javaw.exe" }));
    case "build_java": p.javaOverride = a.java; return;
    case "log": return "[Демо] " + p.name + "\nMinecraft " + p.edition + "\nИгровая сессия завершена.";
    case "play": throw Error("Запуск игры доступен в лаунчере для Windows. Выбери установщик или Portable ZIP на сайте.");
    default: throw Error("Это действие доступно в приложении для Windows. Демо не обращается к файлам компьютера.");
  }
}

export async function invoke(cmd, args = {}) {
  try {
    return { ok: true, data: structuredClone(run(cmd, args)) };
  } catch (error) {
    return { ok: false, error: error.message };
  }
}
