"""Preview and replace a single tracked mod, with one persistent undo per build."""
from __future__ import annotations

import re
import shutil
import tempfile
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from build_profiles import is_link
from launcher_core import LauncherError, read_json, safe_filename, write_json
from operation import checkpoint, finish_operation


def jar_name(value):
    value = safe_filename(value)
    if not value.removesuffix(".disabled").casefold().endswith(".jar"):
        raise LauncherError("Ожидалось имя файла мода.")
    return value


def ensure_plain(path):
    if (path.exists() or path.is_symlink()) and is_link(path):
        raise LauncherError(f"Лаунчер не изменяет файлы по ссылке: {path.name}.")


def inventory(directory):
    ensure_plain(directory)
    result = {}
    for path in directory.iterdir():
        checkpoint()
        if not path.name.removesuffix(".disabled").casefold().endswith(".jar"):
            continue
        ensure_plain(path)
        if not path.is_file():
            raise LauncherError(f"Ожидался файл мода: {path.name}.")
        stat = path.stat()
        result[path.name] = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
    return result


def declared_conflict(rule, project, mod, filename):
    if rule.get("project_id") or rule.get("version_id"):
        return (not rule.get("project_id") or rule["project_id"] == project) and (
            not rule.get("version_id") or rule["version_id"] == mod.get("version_id"))
    return rule.get("file_name", "").casefold() == filename.casefold()


def check_conflicts(mods, active, changed, local_names):
    active_mods = {key: mods[key] for key in active}
    for project, mod in active_mods.items():
        checkpoint()
        for rule in mod.get("incompatible", ()):
            for other, entry in active_mods.items():
                if project != other and (project in changed or other in changed) and declared_conflict(
                        rule, other, entry, entry["filename"]):
                    raise LauncherError(f"«{mod['title']}» несовместим с «{entry['title']}». Выбери другую версию.")
            if project in changed and not (rule.get("project_id") or rule.get("version_id")):
                conflict = next((name for name in local_names if declared_conflict(rule, None, {}, name)), None)
                if conflict:
                    raise LauncherError(f"«{mod['title']}» несовместим с файлом «{conflict}».")


class ModVersionChanges:
    def __init__(self, profile, api):
        self.profile, self.api = profile, api
        self.history = profile.directory / ".launcher-mod-version-history"
        self.marker = self.history / "latest.json"

    def _installed(self, project):
        entry = self.api.installed(self.profile).get(project)
        if not entry or not entry.get("version_id"):
            raise LauncherError("Установленная версия не связана с проектом в каталоге.")
        return entry

    def versions(self, project):
        entry = self._installed(project)
        versions = sorted(self.api.project_versions(self.profile, project),
                          key=lambda item: item["date_published"], reverse=True)
        return {"current": entry["version"], "currentId": entry["version_id"], "title": entry["title"],
                "versions": [{"id": item["id"], "version": item["version_number"],
                              "channel": item.get("version_type"), "date": item["date_published"][:10],
                              "notes": (item.get("changelog") or "")[:8000]}
                             for item in versions if any(file["filename"].lower().endswith(".jar")
                                                         for file in item["files"])]}

    def plan(self, project, version):
        profile, api = self.profile, self.api
        current = self._installed(project)
        if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", version) or version == current["version_id"]:
            raise LauncherError("Выбери другую версию мода.")
        enabled = not api.file_path(profile, current["filename"]).name.endswith(".disabled")
        data = inventory(profile.mods_dir)
        ensure_plain(profile.mods_receipt)
        receipt = read_json(profile.mods_receipt, {})
        resolved, files = api.plan_install(profile, {"project_id": project, "version_id": version,
                                                    "title": current["title"], "icon_url": current.get("icon_url")},
                                           replace_existing=True)
        switches = []
        if enabled:
            switches, (resolved, files) = api.plan_enable(profile, [project], resolved=resolved, files=files,
                                                          replacing=project)
        installed = api.installed(profile)
        switches = [(src.name, dst.name) for src, dst in switches]
        downloads = {key: jar_name(item["filename"] + ("" if enabled else ".disabled"))
                     for key, item in resolved.items()}
        prior = api.file_path(profile, current["filename"]).name
        removed = [jar_name(prior), *(jar_name(src) for src, _ in switches)]
        added = list(downloads.values()) + [jar_name(dst) for _, dst in switches]
        occupied = {name.removesuffix(".disabled").casefold() for name in data if name not in removed}
        for name in added:
            stem = name.removesuffix(".disabled").casefold()
            if stem in occupied:
                raise LauncherError(f"В сборке уже есть файл «{name}». Лаунчер не будет его заменять.")
            occupied.add(stem)
        final_mods = installed | resolved
        changed = set(resolved) | {key for key, mod in installed.items()
                                   if mod["filename"] in {dst for _, dst in switches}}
        active = {key for key, mod in installed.items() if mod["filename"] in data and key != project}
        if enabled:
            active |= changed
            for key, entry in final_mods.items():
                wanted = entry.get("required_versions", {}).get(project)
                if key != project and key in active and wanted and wanted != version:
                    raise LauncherError(f"Моду «{entry['title']}» нужна другая версия «{current['title']}».")
            check_conflicts(final_mods, active, changed,
                            [name for name in data if name not in removed and not name.endswith(".disabled")] + added)
        return {"title": current["title"], "old": current["version"], "new": resolved[project]["version"],
                "enabled": enabled, "dependencies": [f"{item['title']} · {item['version']}"
                    for key, item in resolved.items() if key != project],
                "switches": switches, "downloads": downloads, "files": files,
                "removed": removed, "added": added, "inventory": data,
                "before": receipt, "after": receipt | resolved}

    def _state_matches(self, before, state):
        ensure_plain(self.profile.mods_receipt)
        return read_json(self.profile.mods_receipt, {}) == before and inventory(self.profile.mods_dir) == state

    def _bucket(self, record):
        key = record.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
            raise LauncherError("Некорректный снимок модов.")
        path = self.history / key
        ensure_plain(path)
        return path

    def _read_marker(self):
        ensure_plain(self.history)
        ensure_plain(self.marker)
        value = read_json(self.marker, None)
        if value is not None and not isinstance(value, dict):
            raise LauncherError("Некорректный снимок модов.")
        return value

    def undo_info(self):
        try:
            record = self._read_marker()
            if record and self._bucket(record).is_dir():
                return {name: str(record[name]) for name in ("title", "old", "new")}
        except (OSError, ValueError, KeyError, LauncherError):
            pass
        return None

    def apply(self, plan, status):
        directory = self.profile.mods_dir
        old_record = self._read_marker()
        old_bucket = self._bucket(old_record) if old_record else None
        key = uuid4().hex
        backup = self.history / key
        backup.mkdir(parents=True)
        keep = False
        operations = []
        try:
            with tempfile.TemporaryDirectory(prefix="mod-download-", dir=self.profile.directory, ignore_cleanup_errors=True) as tmp:
                stage = Path(tmp)
                for project, name in plan["downloads"].items():
                    status(f"Скачиваю {name.removesuffix('.disabled')}…")
                    self.api.download(plan["files"][project], stage / name)
                if not self._state_matches(plan["before"], plan["inventory"]):
                    raise LauncherError("Файлы сборки изменились. Проверь версию ещё раз.")
                finish_operation()
                status("Применяю новую версию мода…")
                record = {field: plan[field] for field in ("title", "old", "new", "removed", "added", "before", "after")}
                record["key"] = key
                try:
                    for name in plan["removed"]:
                        self._move(directory / name, backup / name, operations)
                    for name, target in plan["switches"]:
                        # The disabled file remains backed up for undo.
                        shutil.copy2(backup / name, stage / target)
                    for name in plan["added"]:
                        self._move(stage / name, directory / name, operations)
                    record["state"] = inventory(directory)
                    write_json(self.profile.mods_receipt, plan["after"])
                    write_json(self.marker, record)
                    keep = True
                except Exception:
                    keep = True  # If restoring fails, leave the original files on disk.
                    self._reverse(operations)
                    write_json(self.profile.mods_receipt, plan["before"])
                    keep = False
                    raise
        finally:
            if not keep:
                shutil.rmtree(backup, ignore_errors=True)
        if old_bucket:
            shutil.rmtree(old_bucket, ignore_errors=True)

    @staticmethod
    def _move(src, dst, operations):
        if dst.exists() or dst.is_symlink():
            raise LauncherError(f"Файл «{dst.name}» уже существует. Замена отменена.")
        src.rename(dst)
        operations.append((src, dst))

    @staticmethod
    def _reverse(operations):
        for src, dst in reversed(operations):
            if src.exists() or src.is_symlink():
                raise LauncherError(f"Не удалось вернуть «{src.name}»: файл уже существует.")
            dst.rename(src)

    def undo(self, status):
        record = self._read_marker()
        if not record:
            raise LauncherError("Нет смены версии, которую можно откатить.")
        directory = self.profile.mods_dir
        backup = self._bucket(record)
        removed, added = [jar_name(name) for name in record["removed"]], [jar_name(name) for name in record["added"]]
        if not self._state_matches(record["after"], record["state"]):
            raise LauncherError("Список или файлы модов изменились после обновления. Откат не будет их перезаписывать.")
        for name in removed:
            ensure_plain(backup / name)
            if not (backup / name).is_file():
                raise LauncherError("В снимке не хватает исходного файла мода.")
        status("Возвращаю прежнюю версию мода…")
        with tempfile.TemporaryDirectory(prefix="mod-remove-", dir=self.profile.directory, ignore_cleanup_errors=True) as tmp:
            finish_operation()
            operations = []
            try:
                for name in added:
                    self._move(directory / name, Path(tmp) / name, operations)
                for name in removed:
                    self._move(backup / name, directory / name, operations)
                write_json(self.profile.mods_receipt, record["before"])
                self.marker.unlink()
            except Exception:
                self._reverse(operations)
                write_json(self.profile.mods_receipt, record["after"])
                raise
        shutil.rmtree(backup, ignore_errors=True)
