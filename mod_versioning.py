"""Preview and replace tracked mods, with one persistent undo per build."""
from __future__ import annotations

import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime
from itertools import islice
from pathlib import Path
from urllib.error import HTTPError
from uuid import uuid4

from build_profiles import is_link
from launcher_core import LauncherError, ModFileConflict, display_mod_version, read_json, safe_filename, write_json
from mod_sources import matches_receipt
from operation import checkpoint, finish_operation


def jar_name(value):
    value = safe_filename(value)
    if not value.removesuffix(".disabled").casefold().endswith(".jar"):
        raise LauncherError("Ожидалось имя файла мода.")
    return value


def version_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9]{1,64}", value))


def has_jar(item):
    return any(file["filename"].lower().endswith(".jar") for file in item["files"])


def published(item):
    return datetime.fromisoformat(item["date_published"])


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
    active_mods = {key: entry for key, entry in mods.items() if key in active}
    for project, mod in active_mods.items():
        checkpoint()
        for rule in mod.get("incompatible", ()):
            for other, entry in active_mods.items():
                if project != other and (project in changed or other in changed) and declared_conflict(
                        rule, other, entry, entry["filename"]):
                    raise ModFileConflict(f"«{mod['title']}» несовместим с «{entry['title']}». Выбери другую версию.",
                                          projects=(project, other))
            if project in changed and not (rule.get("project_id") or rule.get("version_id")):
                conflict = next((name for name in local_names if declared_conflict(rule, None, {}, name)), None)
                if conflict:
                    raise ModFileConflict(f"«{mod['title']}» несовместим с файлом «{conflict}».",
                                          files=(conflict,), projects=(project,))


class ModVersionChanges:
    def __init__(self, profile, api, manifest_cache=None):
        self.profile, self.api = profile, api
        self.manifest_cache = manifest_cache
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
        return {"current": display_mod_version(entry["version"], self.profile), "currentId": entry["version_id"], "title": entry["title"],
                "versions": [{"id": item["id"], "version": display_mod_version(item["version_number"], self.profile),
                              "channel": item.get("version_type"), "date": item["date_published"][:10],
                              "notes": (item.get("changelog") or "")[:8000]}
                             for item in versions if has_jar(item)]}

    def updates(self, progress, *, catalog=None):
        profile, api = self.profile, self.api
        installed = {key: item for key, item in api.installed(profile).items() if item.get("version_id")}
        known_files = {item["filename"].casefold() for item in installed.values()}
        local = sum(name.removesuffix(".disabled").casefold() not in known_files
                    for name, _, _ in api.list_files(profile, installed=installed))

        def find(pair):
            project, entry = pair
            try:
                versions = api.project_versions(profile, project, changelog=False)
            except LauncherError as exc:
                if isinstance(exc.__cause__, HTTPError) and exc.__cause__.code == 404:
                    return None, entry["title"], []
                raise
            current = next((item for item in versions if item["id"] == entry["version_id"]), None)
            try:
                since = published(current or entry)
            except (KeyError, TypeError, ValueError):
                return None, entry["title"], versions
            newer = sorted((item for item in versions if item.get("version_type") == "release" and has_jar(item)
                            and published(item) > since), key=published, reverse=True)
            if not newer:
                return None, None, versions
            return {"project": project, "title": entry["title"], "current": display_mod_version(entry["version"], profile),
                    "currentId": entry["version_id"],
                    "enabled": not api.file_path(profile, entry["filename"]).name.endswith(".disabled"),
                    "choices": [{"id": item["id"], "version": display_mod_version(item["version_number"], profile),
                                 "date": item["date_published"][:10]}
                                for item in newer]}, None, versions

        rows, unavailable = [], []
        items = iter(sorted(installed.items(), key=lambda pair: pair[1]["title"].casefold()))
        done = 0
        progress(done, len(installed))
        if installed:
            with ThreadPoolExecutor(max_workers=4) as pool:
                while batch := list(islice(items, 4)):
                    checkpoint()
                    jobs = [pool.submit(copy_context().run, find, pair) for pair in batch]
                    for job in jobs:
                        row, missing, versions = job.result()
                        if catalog is not None:
                            catalog.update((item["id"], item) for item in versions)
                        if row:
                            rows.append(row)
                        if missing:
                            unavailable.append(missing)
                        done += 1
                        progress(done, len(installed))
        return {"updates": rows, "unavailable": unavailable, "local": local, "checked": done}

    def plan(self, project, version):
        return self._plan({project: version}, stable_only=False)

    def plan_updates(self, selected, expected, *, catalog=None, test_dependencies=()):
        return self._plan(selected, expected=expected, stable_only=True, catalog=catalog,
                          test_dependencies=test_dependencies)

    @staticmethod
    def _pins(entry, catalog):
        result = dict(entry.get("required_versions", {}))
        raw = (catalog or {}).get(entry.get("version_id"), {})
        for rule in raw.get("dependencies", []):
            if rule.get("dependency_type") == "required" and rule.get("version_id"):
                exact = rule["version_id"]
                project = rule.get("project_id") or catalog.get(exact, {}).get("project_id")
                if project:
                    result[project] = exact
        return result

    def _check_pins(self, mods, active, selected, catalog, *, check_all, checks):
        for key in mods:
            if key not in active:
                continue
            checkpoint()
            entry = mods[key]
            for project, wanted in self._pins(entry, catalog).items():
                if (project in active and project != key and (check_all or project in selected or key in selected)
                        and wanted != mods[project].get("version_id")
                        and not checks.allows(entry | {"project_id": key}, project, wanted, mods[project])):
                    raise self.api.version_conflict(project, wanted, mods[project], entry | {"project_id": key},
                                                    catalog, profile=self.profile)

    def check_installed(self, catalog):
        installed = self.api.installed(self.profile)
        active = {key for key, entry in installed.items()
                  if not self.api.file_path(self.profile, entry["filename"]).name.endswith(".disabled")}
        checks = self.api.dependency_checks(self.profile, catalog, self.manifest_cache)
        self._check_pins(installed, active, (), catalog, check_all=True, checks=checks)
        return sorted(checks.accepted)

    def suggest(self, conflict, options, catalog):
        project, wanted = conflict.project, conflict.version_id
        entry = self.api.installed(self.profile).get(project)
        if not entry:
            return None, ""
        title, current_id = entry["title"], entry.get("version_id")
        current_version = display_mod_version(entry["version"], self.profile)
        enabled = not self.api.file_path(self.profile, entry["filename"]).name.endswith(".disabled")
        if current_id == wanted:
            return {"project": project, "version": wanted, "keep": True,
                    "label": f"Оставить {title} {current_version}"}, ""
        exact = conflict.exact
        if not exact:
            return None, "Не удалось получить эту версию из каталога. Попробуй другую версию мода, которому она нужна."
        if not self.api.is_compatible(self.profile, exact) or not has_jar(exact):
            return None, f"У нужной версии нет подходящего файла для {self.profile.edition}. Выбери другую версию мода, которому она нужна."
        if exact.get("version_type") != "release":
            return None, "Нужная версия тестовая. Её можно выбрать через «Сменить версию» с включённым показом тестовых версий."
        if not enabled:
            return None, f"«{title}» отключён. Включи его во вкладке «Контент» или измени выбор версий."
        proposed = display_mod_version(exact["version_number"], self.profile)
        row = options.setdefault(project, {"project": project, "title": title, "current": current_version,
                                           "currentId": current_id, "enabled": enabled, "choices": []})
        if not any(choice["id"] == wanted for choice in row["choices"]):
            row["choices"].append({"id": wanted, "version": proposed, "date": exact["date_published"][:10],
                                   "required": True})
        return {"project": project, "version": wanted, "keep": False, "row": row,
                "label": f"Выбрать {title} {proposed}"}, ""

    def _plan(self, selected, *, stable_only, expected=None, catalog=None, test_dependencies=()):
        profile, api = self.profile, self.api
        installed = api.installed(profile)
        if not selected:
            raise LauncherError("Отметь хотя бы один мод.")
        roots, enabled_roots, prior = [], set(), {}
        for project, version in selected.items():
            current = installed.get(project)
            if not current or not current.get("version_id") or expected is not None and current["version_id"] != expected[project]:
                raise LauncherError("Список установленных версий изменился. Проверь обновления ещё раз.")
            if not version_id(version) or version == current["version_id"]:
                raise LauncherError("Выбери другую версию мода.")
            path = api.file_path(profile, current["filename"])
            if not matches_receipt(path, current):
                raise LauncherError(f"Файл «{current['title']}» не совпадает с зарегистрированной версией. Запусти «Обновить всё», чтобы распознать его заново.")
            prior[project] = jar_name(path.name)
            if not path.name.endswith(".disabled"):
                enabled_roots.add(project)
            roots.append({"project_id": project, "version_id": version,
                          "title": current["title"], "icon_url": current.get("icon_url")})
        data = inventory(profile.mods_dir)
        ensure_plain(profile.mods_receipt)
        receipt = read_json(profile.mods_receipt, {})
        checks = api.dependency_checks(profile, catalog, self.manifest_cache)
        resolved, files = api.plan_projects(profile, roots, replacing=selected, stable_only=stable_only, catalog=catalog,
                                            checks=checks, test_dependencies=test_dependencies)
        switches, active_dependencies = [], set()
        if enabled_roots:
            switches, (resolved, files) = api.plan_enable(profile, (key for key in selected if key in enabled_roots),
                resolved=resolved, files=files, replacing=selected, visited=active_dependencies, stable_only=stable_only,
                catalog=catalog, checks=checks, test_dependencies=test_dependencies, updates=selected)
        for key in selected:
            if key in active_dependencies and key not in enabled_roots:
                raise LauncherError(f"Включённому моду нужен отключённый «{installed[key]['title']}». Включи его или измени выбор обновлений.")
        switches = [(src.name, dst.name) for src, dst in switches]
        downloads = {key: jar_name(item["filename"] + ("" if key in active_dependencies else ".disabled"))
                     for key, item in resolved.items()}
        removed = [*prior.values(), *(jar_name(src) for src, _ in switches)]
        added = list(downloads.values()) + [jar_name(dst) for _, dst in switches]
        occupied = {name.removesuffix(".disabled").casefold(): name for name in data if name not in removed}
        download_projects = {name: key for key, name in downloads.items()}
        for name in added:
            stem = name.removesuffix(".disabled").casefold()
            if stem in occupied:
                existing = occupied[stem]
                raise ModFileConflict(f"В сборке уже есть файл «{name}». Лаунчер не будет его заменять.",
                                      files=(existing,), projects=(download_projects[item] for item in (name, existing)
                                                                   if item in download_projects))
            occupied[stem] = name
        final_mods = installed | resolved
        changed = set(resolved) | {key for key, mod in installed.items()
                                   if mod["filename"] in {dst for _, dst in switches}}
        active = {key for key, mod in installed.items() if mod["filename"] in data and key not in selected} | active_dependencies
        self._check_pins(final_mods, active, selected, catalog, check_all=stable_only, checks=checks)
        check_conflicts(final_mods, active, changed,
                        [name for name in data if name not in removed and not name.endswith(".disabled")]
                        + [name for name in added if not name.endswith(".disabled")])
        switched = {dst for _, dst in switches}
        projects = {entry["filename"]: key for key, entry in installed.items() if entry["filename"] in switched}
        projects.update(download_projects)
        checks.validates_local_changes(data, installed, removed, switches,
                                       {name: files[key] for key, name in downloads.items()}, projects=projects)
        versions = [{"title": installed[key]["title"], "old": display_mod_version(installed[key]["version"], profile),
                     "new": display_mod_version(resolved[key]["version"], profile),
                     "enabled": key in enabled_roots} for key in selected]
        extras = [{"name": f"{item['title']} · {display_mod_version(item['version'], profile)}",
                   "enabled": key in active_dependencies, "channel": item.get("version_type")}
                  for key, item in resolved.items() if key not in selected]
        return {**versions[0], "versions": versions, "extras": extras, "fabric_checks": sorted(checks.accepted | checks.notices),
                "dependencies": [item["name"] for item in extras],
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
                info = {"title": str(record["title"]), "old": display_mod_version(record["old"], self.profile),
                        "new": display_mod_version(record["new"], self.profile)}
                if record.get("versions"):
                    info["versions"] = [{**item, "old": display_mod_version(item["old"], self.profile),
                                         "new": display_mod_version(item["new"], self.profile)} for item in record["versions"]]
                return info
        except (OSError, ValueError, KeyError, LauncherError):
            pass
        return None

    def apply(self, plan, status, progress=None):
        directory = self.profile.mods_dir
        if not self._state_matches(plan["before"], plan["inventory"]):
            raise LauncherError("Файлы сборки изменились. Проверь версии ещё раз.")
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
                for index, (project, name) in enumerate(plan["downloads"].items(), 1):
                    status(f"Скачиваю {name.removesuffix('.disabled')}…")
                    self.api.download(plan["files"][project], stage / name)
                    if progress:
                        progress(index)
                if not self._state_matches(plan["before"], plan["inventory"]):
                    raise LauncherError("Файлы сборки изменились. Проверь версии ещё раз.")
                finish_operation()
                status("Применяю изменения в сборке…")
                record = {field: plan[field] for field in ("title", "old", "new", "versions", "removed", "added", "before", "after")}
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
        ensure_plain(self.profile.mods_receipt)
        current = read_json(self.profile.mods_receipt, {})
        before, after = record["before"], record["after"]
        changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
        if inventory(directory) != record["state"] or any(current.get(key) != after.get(key) for key in changed):
            raise LauncherError("Список или файлы модов изменились после обновления. Откат не будет их перезаписывать.")
        restored = {key: entry for key, entry in current.items() if key not in changed}
        restored.update((key, before[key]) for key in changed if key in before)
        for name in removed:
            ensure_plain(backup / name)
            if not (backup / name).is_file():
                raise LauncherError("В снимке не хватает исходного файла мода.")
        status("Возвращаю прежние версии модов…")
        with tempfile.TemporaryDirectory(prefix="mod-remove-", dir=self.profile.directory, ignore_cleanup_errors=True) as tmp:
            finish_operation()
            operations = []
            try:
                for name in added:
                    self._move(directory / name, Path(tmp) / name, operations)
                for name in removed:
                    self._move(backup / name, directory / name, operations)
                write_json(self.profile.mods_receipt, restored)
                self.marker.unlink()
            except Exception:
                self._reverse(operations)
                write_json(self.profile.mods_receipt, current)
                raise
        shutil.rmtree(backup, ignore_errors=True)
