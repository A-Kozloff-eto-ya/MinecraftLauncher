"""Catalog search for builds and visual packs."""
import json
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile

from build_archives import import_build, inspect_build
from launcher_core import MODRINTH_API, LauncherError, fetch_json, safe_filename
from desktop_covers import gallery_cover
from operation import publish_output
from world_backups import plain

KINDS = {"modpack": None, "shader": "shaderpacks", "resourcepack": "resourcepacks"}


class PackCatalog:
    def _pack_target(self, kind, identifier):
        if kind not in KINDS:
            raise LauncherError("Неизвестный вид контента.")
        return self._profile(identifier) if KINDS[kind] else None

    def _cmd_pack_plan(self, kind, project, identifier=None):
        target = self._pack_target(kind, identifier)
        if not re.fullmatch(r"[a-zA-Z0-9]{1,64}", project):
            raise LauncherError("Неизвестный проект.")

        def prepare():
            url = f"{MODRINTH_API}/project/{project}"
            info = fetch_json(url)
            if info.get("project_type") != kind or info["id"] != project:
                raise LauncherError("Тип проекта изменился. Обнови каталог.")
            params = {"game_versions": json.dumps([target.version])} if target else {}
            versions = fetch_json(url + "/version", include_changelog="false", **params)
            suffix = ".zip" if target else ".mrpack"
            for version in sorted(versions, key=lambda x: x["date_published"], reverse=True):
                if version["version_type"] != "release" or version["project_id"] != project:
                    continue
                if target and target.version not in version["game_versions"]:
                    continue
                if not target and not set(version["loaders"]) & {"fabric", "forge", "neoforge", "minecraft", "vanilla"}:
                    continue
                files = [f for f in version["files"] if f["filename"].lower().endswith(suffix)]
                if files:
                    break
            else:
                raise LauncherError("Поддерживаемого стабильного выпуска не найдено.")
            file = next((f for f in files if f.get("primary")), files[0])
            filename = safe_filename(file["filename"])
            if not 0 < file["size"] <= 2 * 1024**3:
                raise LauncherError("Файл слишком большой или пустой.")
            lines = [version["version_number"] + " · " + filename, f'{file["size"]/1024**2:.1f} МБ',
                     "Minecraft " + ", ".join(version["game_versions"][:6])]
            if target:
                lines.append(f"{target.name} → {KINDS[kind]}")
                lines.append("Включи набор в настройках игры." if kind == "resourcepack" else
                             "Для шейдера нужен совместимый загрузчик шейдеров, например Iris. Включи набор в игре.")
            else:
                lines.append("Будет создана отдельная сборка. Сначала проверь состав архива.")
            def download(_):
                self._status("Загружаю " + filename + "…")
                parent = self.base
                if target:
                    if self._profile(identifier) != target:
                        raise LauncherError("Сборка изменилась. Выбери её ещё раз.")
                    parent = plain(target.directory / KINDS[kind])
                    parent.mkdir(exist_ok=True)
                    if plain(parent / filename).exists():
                        raise LauncherError("Такой файл уже установлен.")
                tmp = tempfile.TemporaryDirectory(prefix=".launcher-pack-", dir=parent)
                path = Path(tmp.name) / ("content" + suffix)
                try:
                    self.api.download(file, path)
                    if target:
                        with ZipFile(path) as archive:
                            if not archive.namelist():
                                raise LauncherError("Пустой архив.")
                        publish_output(path, parent / filename, overwrite=False)
                        tmp.cleanup()
                        return {"installed": filename}
                    pack = inspect_build(path)
                    def install(values):
                        created = import_build(self.store, pack, values["name"], self._status)
                        if info.get("gallery"):
                            self._status("Загружаю обложку проекта…")
                            gallery_cover(created, info)
                        return self._changes(created)
                    return self._confirm(
                        install,
                        cleanup=tmp.cleanup, title="Создать сборку", name=pack.name,
                        lines=[pack.metadata["version"] + " · " + pack.metadata["loader"], pack.summary],
                        label="Установить")
                except BaseException:
                    tmp.cleanup()
                    raise
            return self._confirm(download, title=info["title"], lines=lines, label="Скачать")
        return self._job("Подбираю стабильный выпуск…", prepare, cancellable=True)
