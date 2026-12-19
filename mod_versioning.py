"""Preview and replace tracked mods, with persistent undo history per build."""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from datetime import datetime
from itertools import islice
from pathlib import Path
from urllib.error import HTTPError
from uuid import uuid4
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from build_profiles import is_link
from launcher_core import LauncherError, ModFileConflict, display_mod_version, mod_filename, read_json, safe_filename, write_json
from mod_sources import matches_receipt
from operation import checkpoint, finish_operation, stream_digest


def jar_name(value):
    value = safe_filename(value)
    if not mod_filename(value).casefold().endswith(".jar"):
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
        if not mod_filename(path.name).casefold().endswith(".jar"):
            continue
        ensure_plain(path)
        if not path.is_file():
            raise LauncherError(f"Ожидался файл мода: {path.name}.")
        stat = path.stat()
        result[path.name] = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
    return result


def snapshot_digest(path):
    ensure_plain(path)
    with path.open("rb") as stream:
        return stream_digest(stream, "sha512")


def verify_outgoing(path, expected):
    if not isinstance(expected, str) or snapshot_digest(path) != expected.lower():
        raise LauncherError(f"Файл «{path.name}» изменился или нет контрольной суммы для проверки. Откат остановлен.")


def verify_original(path, expected):
    """Old snapshots may only have a catalog digest, or no digest at all."""
    try:
        digest = snapshot_digest(path)
        if expected is not None:
            if isinstance(expected, str) and digest == expected.lower():
                return digest
        else:
            with ZipFile(path) as jar:
                if jar.infolist() and jar.testzip() is None:
                    return digest
    except (OSError, BadZipFile, EOFError, RuntimeError, ZlibError):
        pass
    raise LauncherError(f"Файл «{path.name}» в снимке повреждён или изменился. Откат остановлен.")


def declared_conflict(rule, project, mod, filename):
    if rule.get("project_id") or rule.get("version_id"):
        return (not rule.get("project_id") or rule["project_id"] == project) and (
            not rule.get("version_id") or rule["version_id"] == mod.get("version_id"))
    return rule.get("file_name", "").casefold() == filename.casefold()


def catalog_conflicts(mods, active, changed, local_names, *, added_files=()):
    active_mods = {key: entry for key, entry in mods.items() if key in active}
    tracked = {entry["filename"].casefold() for entry in active_mods.values()}
    for project, mod in active_mods.items():
        checkpoint()
        title = mod.get("title") or mod["filename"]
        for rule in mod.get("incompatible", ()):
            for other, entry in active_mods.items():
                if project != other and (project in changed or other in changed) and declared_conflict(
                        rule, other, entry, entry["filename"]):
                    other_title = entry.get("title") or entry["filename"]
                    yield ModFileConflict(f"«{title}» несовместим с «{other_title}». Выбери другую версию.",
                                          projects=(project, other))
            if not (rule.get("project_id") or rule.get("version_id")):
                candidates = local_names if project in changed else added_files
                conflict = next((name for name in candidates if name.casefold() not in tracked
                                 and declared_conflict(rule, None, {}, name)), None)
                if conflict:
                    yield ModFileConflict(f"«{title}» несовместим с файлом «{conflict}».",
                                          files=(conflict,), projects=(project,))


def check_conflicts(mods, active, changed, local_names, *, added_files=()):
    for conflict in catalog_conflicts(mods, active, changed, local_names, added_files=added_files):
        raise conflict


class ModVersionChanges:
    def __init__(self, profile, api, manifest_cache=None):
        self.profile, self.api = profile, api
        self.manifest_cache = manifest_cache
        self.history = profile.directory / ".launcher-mod-version-history"
        self.marker = self.history / "latest.json"
        self.pending = self.history / "pending.json"

    def recover(self):
        """Undo interrupted moves unless the new marker was already committed."""
        if not self.pending.is_file():
            return False
        ensure_plain(self.history)
        ensure_plain(self.pending)
        record = read_json(self.pending, None)
        backup = self._bucket(record)
        if record.get("undo"):
            self._resume_undo(record)
            return True
        marker = self._read_marker()
        if marker and marker.get("key") == record["key"]:
            self._finish_update(record)
            return False
        directory = self.profile.mods_dir
        active = inventory(directory)
        originals = inventory(backup)
        previous, staged = record["originals"], record["staged"]
        ensure_plain(self.profile.mods_receipt)
        if read_json(self.profile.mods_receipt, {}) not in (record["before"], record["after"]):
            raise LauncherError("Список модов изменился после сбоя. Проверь резервную копию в папке сборки.")
        replace = []
        restore = []
        for name in previous.keys() | staged.keys():
            jar_name(name)
            if name in previous and originals.get(name) == previous[name]:
                if "sha512" in record:
                    verify_original(backup / name, record["sha512"][name])
                restore.append(name)
            elif name in previous and active.get(name) == previous[name]:
                continue
            elif name in previous:
                raise LauncherError(f"Исходный файл «{name}» изменился. Автоматическое восстановление остановлено.")
            if name in active:
                if active[name] != staged.get(name):
                    raise LauncherError(f"Файл «{name}» изменился после сбоя. Он сохранён без изменений.")
                replace.append(name)
        # Retain interrupted downloads. Repeating recovery after another crash is safe.
        retained = backup / "interrupted"
        ensure_plain(retained)
        retained.mkdir(exist_ok=True)
        for name in replace:
            (directory / name).rename(retained / name)
        for name in restore:
            (backup / name).rename(directory / name)
        write_json(self.profile.mods_receipt, record["before"])
        self.pending.unlink()
        return True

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
        local = sum(mod_filename(name).casefold() not in known_files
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
                    "enabled": api.file_path(profile, entry["filename"]).name.casefold().endswith(".jar"),
                    "choices": [{"id": item["id"], "version": display_mod_version(item["version_number"], profile),
                                 "date": item["date_published"][:10]}
                                for item in newer]}, None, versions

        rows, unavailable = [], []
        items = iter(sorted(installed.items(), key=lambda pair: pair[1]["title"].casefold()))
        done = 0
        progress(done, len(installed))
        if installed:
            with ThreadPoolExecutor(max_workers=4) as pool:
                jobs = {pool.submit(copy_context().run, find, pair) for pair in islice(items, 4)}
                while jobs:
                    checkpoint()
                    completed, jobs = wait(jobs, timeout=.2, return_when=FIRST_COMPLETED)
                    for job in completed:
                        checkpoint()
                        row, missing, versions = job.result()
                        if (pair := next(items, None)) is not None:
                            jobs.add(pool.submit(copy_context().run, find, pair))
                        if catalog is not None:
                            catalog.update((item["id"], item) for item in versions)
                        if row:
                            rows.append(row)
                        if missing:
                            unavailable.append(missing)
                        done += 1
                        progress(done, len(installed))
        rows.sort(key=lambda row: row["title"].casefold())
        unavailable.sort(key=str.casefold)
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
                  if self.api.file_path(self.profile, entry["filename"]).name.casefold().endswith(".jar")}
        checks = self.api.dependency_checks(self.profile, catalog, self.manifest_cache)
        self._check_pins(installed, active, (), catalog, check_all=True, checks=checks)
        check_conflicts(installed, active, active, [
            name for name, _, _ in self.api.list_files(self.profile, installed=installed)
            if name.casefold().endswith(".jar")
        ])
        return sorted(checks.accepted)

    def suggest(self, conflict, options, catalog):
        project, wanted = conflict.project, conflict.version_id
        entry = self.api.installed(self.profile).get(project)
        if not entry:
            return None, ""
        title, current_id = entry["title"], entry.get("version_id")
        current_version = display_mod_version(entry["version"], self.profile)
        enabled = self.api.file_path(self.profile, entry["filename"]).name.casefold().endswith(".jar")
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
            if path.name.casefold().endswith(".jar"):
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
        # Windows can open a file by its receipt spelling. Undo needs the actual directory entry.
        actual = {os.path.normcase(name): name for name in data}
        def existing(name):
            found = actual.get(os.path.normcase(name))
            if found is None:
                raise LauncherError("Файлы сборки изменились. Проверь версии ещё раз.")
            return found

        switches = [(existing(src.name), dst.name) for src, dst in switches]
        downloads = {key: jar_name(item["filename"] + ("" if key in active_dependencies else ".disabled"))
                     for key, item in resolved.items()}
        removed = [*(existing(name) for name in prior.values()), *(jar_name(src) for src, _ in switches)]
        added = list(downloads.values()) + [jar_name(dst) for _, dst in switches]
        occupied = {mod_filename(name).casefold(): name for name in data if name not in removed}
        download_projects = {name: key for key, name in downloads.items()}
        for name in added:
            stem = mod_filename(name).casefold()
            if stem in occupied:
                existing = occupied[stem]
                raise ModFileConflict(f"В сборке уже есть файл «{name}». Лаунчер не будет его заменять.",
                                      files=(existing,), projects=(download_projects[item] for item in (name, existing)
                                                                   if item in download_projects))
            occupied[stem] = name
        final_mods = installed | resolved
        changed = set(resolved) | {key for key, mod in installed.items()
                                   if mod["filename"] in {dst for _, dst in switches}}
        active = {key for key, mod in installed.items()
                  if os.path.normcase(mod["filename"]) in actual and key not in selected} | active_dependencies
        self._check_pins(final_mods, active, selected, catalog, check_all=stable_only, checks=checks)
        check_conflicts(final_mods, active, changed,
                        [name for name in data if name not in removed and name.casefold().endswith(".jar")]
                        + [name for name in added if name.casefold().endswith(".jar")])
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
        self.recover()
        directory = self.profile.mods_dir
        if not self._state_matches(plan["before"], plan["inventory"]):
            raise LauncherError("Файлы сборки изменились. Проверь версии ещё раз.")
        prior = self._chain()
        linked = bool(prior and prior[0].get("state") == plan["inventory"])
        retired = prior[9:] if linked else prior
        key = uuid4().hex
        backup = self.history / key
        backup.mkdir(parents=True)
        keep = False
        operations = []
        try:
            with tempfile.TemporaryDirectory(prefix="mod-download-", dir=self.profile.directory, ignore_cleanup_errors=True) as tmp:
                stage = Path(tmp)
                for index, (project, name) in enumerate(plan["downloads"].items(), 1):
                    status(f"Скачиваю {mod_filename(name)}…")
                    self.api.download(plan["files"][project], stage / name)
                    if progress:
                        progress(index)
                from local_mods import check_mod_changes
                additions = {name: stage / name for name in plan["downloads"].values()}
                additions.update({target: directory / source for source, target in plan["switches"]})
                check_mod_changes(self.profile, plan["removed"], additions)
                if not self._state_matches(plan["before"], plan["inventory"]):
                    raise LauncherError("Файлы сборки изменились. Проверь версии ещё раз.")
                hashes = {name: snapshot_digest(directory / jar_name(name)) for name in plan["removed"]}
                added_hashes = {name: snapshot_digest(path) for name, path in additions.items()}
                if not self._state_matches(plan["before"], plan["inventory"]):
                    raise LauncherError("Файлы сборки изменились во время проверки.")
                finish_operation()
                status("Применяю изменения в сборке…")
                record = {field: plan[field] for field in ("title", "old", "new", "versions", "removed", "added", "before", "after")}
                record["key"] = key
                record["sha512"] = hashes
                record["added_sha512"] = added_hashes
                record["date"] = int(datetime.now().timestamp())
                if linked:
                    write_json(backup / "previous.json", prior[0])
                for name, target in plan["switches"]:
                    shutil.copy2(directory / name, stage / target)
                journal = {
                    "key": key, "before": plan["before"], "after": plan["after"], "sha512": hashes,
                    "originals": {name: plan["inventory"][name] for name in plan["removed"]},
                    "staged": inventory(stage),
                    "retired": [{"key": item["key"], "removed": item["removed"]} for item in retired],
                    "trim": prior[8]["key"] if linked and retired else None,
                }
                write_json(self.pending, journal)
                keep = True
                try:
                    for name in plan["removed"]:
                        self._move(directory / name, backup / name, operations)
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
                    self.pending.unlink()
                    keep = False
                    raise
                self._finish_update(journal)
        finally:
            if not keep:
                shutil.rmtree(backup, ignore_errors=True)

    def _finish_update(self, journal):
        # Called only after latest.json has committed. Never scan arbitrary history
        # folders for deletion: interrupted updates may hold the only surviving JAR.
        if journal.get("trim"):
            (self._bucket({"key": journal["trim"]}) / "previous.json").unlink(missing_ok=True)
        for item in journal.get("retired", []):
            try:
                folder = self._bucket(item)
                if not folder.is_dir():
                    continue
                allowed = {jar_name(name) for name in item["removed"]} | {"previous.json"}
                files = list(folder.iterdir())
                if any(f.name not in allowed or is_link(f) or not f.is_file() for f in files):
                    continue
                for path in files:
                    path.unlink(missing_ok=True)
                folder.rmdir()
            except (OSError, LauncherError):
                logging.warning("Could not retire mod snapshot %s", item.get("key"), exc_info=True)
        self.pending.unlink()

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

    def _chain(self, limit=10):
        result = []
        record = self._read_marker()
        seen = set()
        while record and len(result) < limit:
            folder = self._bucket(record)
            if folder in seen or not folder.is_dir():
                break
            seen.add(folder)
            result.append(record)
            previous = folder / "previous.json"
            ensure_plain(previous)
            record = read_json(previous, None)
        return result

    def snapshots(self):
        return [dict(key=r["key"], title=r["title"], date=r.get("date"), versions=r.get("versions", []),
                     old=r["old"], new=r["new"]) for r in self._chain()]

    def _resume_undo(self, journal):
        """Finish a started undo in place. Each move can be replayed independently."""
        backup = self._bucket(journal)
        directory = self.profile.mods_dir
        trash = backup / "undone"
        ensure_plain(trash)
        ensure_plain(self.profile.mods_receipt)
        current = read_json(self.profile.mods_receipt, {})
        if current not in (journal["before"], journal["after"]):
            raise LauncherError("Метаданные изменились во время отката.")
        trash.mkdir(exist_ok=True)
        active, moved, saved = inventory(directory), inventory(trash), inventory(backup)
        for name, identity in journal["out"].items():
            jar_name(name)
            location = trash if name in moved else directory
            if moved.get(name, active.get(name)) != identity:
                raise LauncherError(f"Файл «{name}» изменился во время отката.")
            if "added_sha512" in journal:
                verify_outgoing(location / name, journal["added_sha512"].get(name))
        for name, identity in journal["back"].items():
            jar_name(name)
            if active.get(name) == identity:
                verify_original(directory / name, journal.get("sha512", {}).get(name))
                continue
            if saved.get(name) != identity or (name in active and name not in journal["out"]):
                raise LauncherError(f"Нельзя вернуть «{name}». Проверь копию модов.")
            verify_original(backup / name, journal.get("sha512", {}).get(name))
        for name in journal["out"]:
            if name not in moved:
                self._move(directory / name, trash / name, [])
        for name in journal["back"]:
            if name in saved:
                self._move(backup / name, directory / name, [])
        write_json(self.profile.mods_receipt, journal["after"])
        if journal["previous"]:
            write_json(self.marker, journal["previous"])
        else:
            self.marker.unlink(missing_ok=True)
        self.pending.unlink()
        shutil.rmtree(backup, ignore_errors=True)

    def undo(self, status, key=None):
        self.recover()
        chain = self._chain()
        if not chain:
            raise LauncherError("Нет смены версии, которую можно откатить.")
        if key is None:
            key = chain[0]["key"]
        if not any(item["key"] == key for item in chain):
            raise LauncherError("Снимок устарел. Открой историю заново.")
        directory = self.profile.mods_dir
        ensure_plain(self.profile.mods_receipt)
        current, state = read_json(self.profile.mods_receipt, {}), inventory(directory)
        # A later undo step may remove a file restored from an earlier step.
        sources = {name: directory / name for name in state}
        steps = []
        for i, record in enumerate(chain):
            before, after = record["before"], record["after"]
            changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
            if state != record["state"] or any(current.get(k) != after.get(k) for k in changed):
                raise LauncherError("Список или файлы модов изменились после обновления. Откат не будет их перезаписывать.")
            restored = {k: entry for k, entry in current.items() if k not in changed}
            restored.update({k: before[k] for k in changed if k in before})
            saved = inventory(self._bucket(record))
            if any(jar_name(name) not in saved for name in record["removed"]):
                raise LauncherError("В снимке не хватает исходного файла мода.")
            catalog = {entry["filename"]: entry.get("sha512") for entry in before.values()}
            hashes = {}
            for name in record["removed"]:
                expected = record.get("sha512", {}).get(name, catalog.get(mod_filename(name)))
                hashes[name] = verify_original(self._bucket(record) / name, expected)
            installed = {entry["filename"]: entry.get("sha512") for entry in after.values()}
            outgoing = {}
            for name in record["added"]:
                jar_name(name)
                expected = record.get("added_sha512", {}).get(name, installed.get(mod_filename(name)))
                verify_outgoing(sources.pop(name), expected)
                outgoing[name] = expected
            out = {name: state.pop(name) for name in outgoing}
            back = {name: saved[name] for name in record["removed"]}
            sources.update({name: self._bucket(record) / name for name in back})
            state.update(back)
            steps.append(dict(key=record["key"], undo=True, before=current, after=restored, out=out, back=back, sha512=hashes,
                              added_sha512=outgoing,
                              previous=chain[i+1] if i+1 < len(chain) else None))
            current = restored
            if record["key"] == key:
                break
        status("Возвращаю прежние версии модов…")
        finish_operation()
        for step in steps:
            write_json(self.pending, step)
            self._resume_undo(step)
