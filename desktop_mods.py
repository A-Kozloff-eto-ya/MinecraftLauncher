"""Desktop commands for catalog searches, local files and mod update transactions."""
import os
import uuid
from urllib.parse import quote

from desktop_files import destination, open_file
from launcher_core import (MODRINTH_API, LauncherError, ModDependencyUnavailable, ModFileConflict,
                           ModVersionConflict, display_mod_version, fetch_json, mod_filename, read_json, write_json)
from local_mods import export_mods, import_preview
from mod_sources import recognize_local_mods
from mod_versioning import ModVersionChanges
from operation import Operation, finish_operation, operation_context
from mod_cache import ModCache, image_data


class ModCommands:
    @staticmethod
    def _active_mod_count(profile):
        try:
            with os.scandir(profile.mods_dir) as files:
                return sum(1 for item in files if item.name.lower().endswith(".jar")
                           and item.is_file(follow_symlinks=False))
        except FileNotFoundError:
            return 0
        except OSError:
            return None

    def _cmd_catalog_library(self, action="list", project="", title=""):
        path = self.base / "catalog-library.json"
        with self.library_lock:
            library = read_json(path, {"favorites": {}, "recent": {}})
            if action == "list":
                return library
            if action == "clear":
                library["recent"] = {}
            elif action in {"view", "favorite"} and isinstance(project, str) and 0 < len(project) <= 128:
                name = str(title or project)[:160]
                if action == "view":
                    recent = {project: name, **{k: v for k, v in library["recent"].items() if k != project}}
                    library["recent"] = dict(list(recent.items())[:30])
                elif project in library["favorites"]:
                    del library["favorites"][project]
                else:
                    library["favorites"][project] = name
            else:
                raise LauncherError("Неизвестное действие каталога.")
            write_json(path, library)
            return library

    def _cmd_search(self, identifier=None, query="", offset=0, sort=None, request=None, category="", kind="mod"):
        operation = Operation() if request else None
        if operation is not None:
            with self.search_lock:
                self.searches[request] = operation
        try:
            with operation_context(operation):
                query = query.strip()[:160]
                offset = max(0, int(offset))
                limit = 20
                if kind == "mod":
                    profile = self._profile(identifier)
                    self.api.require_loader(profile)
                    options = {"category": category} if category else {}
                    results = self.api.search(profile, query, offset, limit=limit, sort=sort, **options)
                    installed = list(self.api.installed(profile))
                else:
                    target = self._pack_target(kind, identifier)
                    facets = [["project_type:" + kind]]
                    if target:
                        facets.append(["versions:" + target.version])
                    results = self.api.search_projects(facets, query, offset, limit, sort, category)
                    installed = self._installed_packs(target, kind) if target else []
                finish_operation()
                return results | {"installed": installed}
        finally:
            if operation is not None:
                operation.close()
                with self.search_lock:
                    if self.searches.get(request) is operation:
                        self.searches.pop(request)

    def _cmd_cancel_search(self, request):
        with self.search_lock:
            operation = self.searches.get(request)
            return bool(operation and operation.request_cancel())

    def _cmd_project(self, project):
        return self._job("Загружаю страницу проекта…",
                         lambda: fetch_json(f"{MODRINTH_API}/project/{quote(project, safe='')}"),
                         cancellable=True, allow_running=True)

    def _cmd_install(self, identifier, project, title):
        profile = self._profile(identifier)

        def plan():
            checks = self.api.dependency_checks(profile)
            resolved, files = self.api.plan_install(profile, {"project_id": project, "title": title}, checks=checks)
            if not resolved:
                return {"existing": True, "installed": list(self.api.installed(profile)),
                        "modCount": self._active_mod_count(profile)}
            changes, install_plan = self.api.plan_enable(
                profile, [key for mod in resolved.values() for key in mod["requires"]], resolved=resolved, files=files,
                checks=checks,
            )
            install_mods, install_files = install_plan
            installed = self.api.installed(profile)
            checks.validates_local_changes(
                (name for name, _, _ in self.api.list_files(profile, installed=installed)), installed, (),
                [(source.name, target.name) for source, target in changes],
                {mod["filename"]: install_files[key] for key, mod in install_mods.items()},
            )

            def install(_):
                self._protect(profile)
                self.api.toggle(profile, changes, install_plan, self._status)
                return {"installed": list(self.api.installed(profile)), "modCount": self._active_mod_count(profile)}

            return self._confirm(
                install,
                title="Установить " + title, label="Установить",
                lines=[f"{profile.name} · {profile.edition}"] +
                [f"{item['title']} · {display_mod_version(item['version'], profile)}" for item in install_mods.values()] +
                ["Включить: " + target.name for _, target in changes] + sorted(checks.accepted | checks.notices),
            )
        return self._job("Подбираю совместимую версию и зависимости…", plan, cancellable=True)

    def _cmd_mods(self, identifier, include_undo=False, lazy_icons=False, catalog_only=False):
        profile = self._profile(identifier)
        if profile.loader == "vanilla":
            return {"mods": [], "undo": None} if include_undo else []
        installed = self.api.installed(profile)
        by_file = {item["filename"].casefold(): (key, item) for key, item in installed.items()}
        result = []
        files = self.api.list_files(profile, installed=installed)
        defer = lazy_icons and len(files) > 100
        with self.library_lock:
            if identifier not in self.mod_caches:
                if len(self.mod_caches) >= 4:
                    self.mod_caches.pop(next(iter(self.mod_caches)))
                self.mod_caches[identifier] = ModCache(self.base / "mod-cache" / (profile.id + ".json"))
            cache = self.mod_caches[identifier]
            rows = cache.inspect(profile.mods_dir, files)
        for filename, title, version, local in rows:
            original = mod_filename(filename)
            project, remote = by_file.get(original.casefold(), (None, {}))
            if catalog_only and not project:
                continue
            icon = remote.get("icon_url")
            local_icon = not icon and local and local.icon and len(local.icon) < 500_000
            if local_icon and not defer:
                icon = image_data(local.icon)
            result.append({"file": filename, "name": remote.get("title") or (local.title if local else title),
                           "version": display_mod_version((local.version if local else None) or version, profile), "enabled": filename == original,
                           "icon": icon, "lazyIcon": bool(defer and local_icon),
                           "project": project, "versioned": bool(remote.get("version_id"))})
        return {"mods": result, "undo": ModVersionChanges(profile, self.api).undo_info()} if include_undo else result

    def _cmd_mod_icons(self, identifier, names):
        self._profile(identifier)
        if not isinstance(names, list) or len(names) > 24 or not all(isinstance(n, str) for n in names):
            raise LauncherError("Некорректный запрос иконок модов.")
        with self.library_lock:
            cache = self.mod_caches.get(identifier)
            icons = cache.icons(names) if cache else {}
        return {name: image_data(png) for name, png in icons.items() if png and len(png) < 500_000}

    def _cmd_mod_versions(self, identifier, project):
        changes = ModVersionChanges(self._profile(identifier), self.api)
        return self._job("Получаю совместимые версии мода…", lambda: changes.versions(project), cancellable=True)

    def _cmd_mod_recognize(self, identifier, filename):
        profile = self._profile(identifier)
        self.api.require_loader(profile)
        return self._job("Ищу исходную версию файла в каталоге…",
                         lambda: recognize_local_mods(profile, self.api, filename=filename), cancellable=True)

    def _cmd_mod_version_plan(self, identifier, project, version):
        profile = self._profile(identifier)
        changes = ModVersionChanges(profile, self.api)

        def preview():
            plan = changes.plan(project, version)
            lines = [f"Сборка «{profile.name}» · {profile.edition}"]
            if not plan["enabled"]:
                lines.append("Мод останется отключённым.")
            lines.extend(f"Добавить{' отключённую' if not plan['enabled'] else ''} зависимость: {name}"
                         for name in plan["dependencies"])
            lines.extend(f"Включить зависимость: {target}" for _, target in plan["switches"])
            lines.extend(plan["fabric_checks"])
            lines.append("Лаунчер меняет только файлы модов. Миры и конфиги не входят в откат.")
            return self._confirm(lambda _: self._protected(profile, lambda: changes.apply(plan, self._status)),
                                 title=f"Сменить версию «{plan['title']}»", label="Применить версию",
                                 modVersion={"old": plan["old"], "new": plan["new"]}, lines=lines)

        return self._job("Проверяю версию, зависимости и конфликты…", preview, cancellable=True)

    def _cmd_mod_history(self, identifier):
        return ModVersionChanges(self._profile(identifier), self.api).snapshots()

    def _cmd_mod_version_undo(self, identifier, key=None):
        changes = ModVersionChanges(self._profile(identifier), self.api)
        return self._job("Готовлю откат мода…", lambda: self._protected(changes.profile, lambda: changes.undo(self._status, key)), cancellable=True)

    def _cmd_mod_updates(self, identifier):
        profile = self._profile(identifier)
        changes = ModVersionChanges(profile, self.api)

        def scan():
            self.mod_update_scan = None
            self.mod_test_offers.clear()

            def progress(done, total):
                self._max(total)
                self._progress(done)
                if total:
                    self._status(f"Проверяю установленные моды · {done} из {total}")

            def identify(done, total):
                self._max(total)
                self._progress(done)
                self._status(f"Распознаю файлы модов · {done} из {total}" if total else "Проверяю связь модов с каталогом…")

            sources = recognize_local_mods(profile, self.api, progress=identify)
            catalog = {}
            results = changes.updates(progress, catalog=catalog)
            if sources["duplicateProjects"]:
                ambiguous = set(sources["duplicateProjects"])
                results["updates"] = [row for row in results["updates"] if row["project"] not in ambiguous]
            finish_operation()
            token = uuid.uuid4().hex
            self.mod_update_scan = (token, identifier, {row["project"]: row for row in results["updates"]}, catalog, {})
            return {**results, "token": token, "sources": sources}

        return self._job("Проверяю обновления модов…", scan, cancellable=True)

    def _mod_update_options(self, identifier, scan):
        current = self.mod_update_scan
        if current is None or current[:2] != (scan, identifier):
            raise LauncherError("Список обновлений устарел. Проверь обновления ещё раз.")
        return current[2], current[3], current[4]

    def _cmd_mod_update_notes(self, identifier, scan, project, version):
        options, _, _ = self._mod_update_options(identifier, scan)
        row = options.get(project)
        if row is None or not any(choice["id"] == version for choice in row["choices"]):
            raise LauncherError("Эта версия не входит в список найденных обновлений.")
        info = self.api.version_data(version)
        if info.get("project_id") != project or info.get("id") != version:
            raise LauncherError("Выбранная версия не принадлежит этому моду.")
        return (info.get("changelog") or "")[:8000]

    def _mod_update_selection(self, identifier, scan, selected):
        options, catalog, manifest_cache = self._mod_update_options(identifier, scan)
        if not isinstance(selected, dict):
            raise LauncherError("Некорректный выбор обновлений.")
        expected = {}
        for project, version in selected.items():
            row = options.get(project)
            if row is None or not any(choice["id"] == version for choice in row["choices"]):
                raise LauncherError("В выборе есть версия вне списка обновлений. Проверь обновления ещё раз.")
            expected[project] = row["currentId"]
        return options, catalog, manifest_cache, {key: selected[key] for key in options if key in selected}, expected

    def _mod_test_permissions(self, scan, selected, test_dependencies):
        if test_dependencies is None:
            return frozenset()
        if not isinstance(test_dependencies, list) or len(test_dependencies) > 100:
            raise LauncherError("Некорректное разрешение на бета-версию.")
        permitted = set()
        for token in test_dependencies:
            offer = self.mod_test_offers.get(token) if isinstance(token, str) else None
            if not offer or offer[0] != scan or selected.get(offer[1]) != offer[2]:
                raise LauncherError("Разрешение на бета-версию устарело. Проверь выбранные обновления ещё раз.")
            permitted.add(offer[1:])
        return frozenset(permitted)

    def _cmd_mod_updates_preflight(self, identifier, scan, selected, test_dependencies=None):
        options, catalog, manifest_cache, ordered, expected = self._mod_update_selection(identifier, scan, selected)
        permitted = self._mod_test_permissions(scan, ordered, test_dependencies)
        changes = ModVersionChanges(self._profile(identifier), self.api, manifest_cache)
        betas = []
        try:
            if ordered:
                plan = changes.plan_updates(ordered, expected, catalog=catalog, test_dependencies=permitted)
                checked = plan["fabric_checks"]
                betas = [item["name"] for item in plan["extras"] if item["channel"] == "beta"]
            else:
                checked = changes.check_installed(catalog)
        except ModDependencyUnavailable as exc:
            update = exc.update if exc.update and ordered.get(exc.update[0]) == exc.update[1] else None
            owner = exc.dependent.get("project_id")
            actions = self._mod_conflict_actions(changes.profile, ordered, (update[0],) if update else (owner,),
                                                 show_projects=(owner, update[0]) if update else (owner,))
            if exc.beta and update:
                # The UI can authorize only a version actually offered for the current scan and update.
                offer = (scan, *update, exc.project, exc.beta["id"])
                token = next((token for token, value in self.mod_test_offers.items() if value == offer), None)
                if token is None:
                    token = uuid.uuid4().hex
                    self.mod_test_offers[token] = offer
                actions["beta"] = {"token": token, "project": update[0], "version": update[1], "title": exc.title,
                                   "number": display_mod_version(exc.beta["version_number"], changes.profile)}
            return {"problem": str(exc), "hint": "", **actions}
        except ModVersionConflict as exc:
            repair, hint = changes.suggest(exc, options, catalog)
            preserve = (exc.project, exc.dependent_project) if repair and repair["keep"] else (
                exc.dependent_project, exc.project)
            focus = (exc.project, exc.dependent_project) if exc.dependent_project in ordered and exc.project not in ordered else (
                exc.dependent_project, exc.project)
            actions = self._mod_conflict_actions(changes.profile, ordered, preserve,
                                                 show_projects=focus)
            return {"problem": str(exc), "details": exc.details, "repair": repair, "hint": hint, **actions}
        except ModFileConflict as exc:
            return {"problem": str(exc), "repair": None, "hint": "",
                    **self._mod_conflict_actions(changes.profile, ordered, exc.projects, files=exc.files)}
        except LauncherError as exc:
            return {"problem": str(exc), "repair": None, "hint": ""}
        return {"problem": None, "fabricChecks": checked, "testDependencies": betas}

    def _mod_conflict_actions(self, profile, selected, projects, *, files=(), show_projects=None):
        installed = self.api.installed(profile)
        keep = next((key for key in projects if key in selected and key in installed), None)
        result = {}
        if keep:
            entry = installed[keep]
            result["keep"] = {"project": keep, "title": entry["title"],
                              "version": display_mod_version(entry["version"], profile)}
        filename = None
        if files:
            existing = {name.casefold(): name for name, _, _ in self.api.list_files(profile, installed=installed)}
            filename = next((existing[name.casefold()] for name in files if name.casefold() in existing), None)
        if filename is None:
            for key in projects if show_projects is None else show_projects:
                if key in installed:
                    filename = self.api.file_path(profile, installed[key]["filename"]).name
                    break
        if filename is not None:
            result["targetFile"] = filename
        return result

    def _cmd_mod_updates_plan(self, identifier, scan, selected, test_dependencies=None):
        profile = self._profile(identifier)
        def preview():
            _, catalog, manifest_cache, ordered, expected = self._mod_update_selection(identifier, scan, selected)
            changes = ModVersionChanges(profile, self.api, manifest_cache)
            permitted = self._mod_test_permissions(scan, ordered, test_dependencies)
            plan = changes.plan_updates(ordered, expected, catalog=catalog, test_dependencies=permitted)
            lines = [f"Сборка «{profile.name}» · {profile.edition}"]
            lines.extend(f"Добавить{' отключённую' if not item['enabled'] else ''} зависимость: {item['name']}"
                         f"{' (бета, разрешена для этого обновления)' if item['channel'] == 'beta' else ''}"
                         for item in plan["extras"])
            lines.extend(f"Включить зависимость: {target}" for _, target in plan["switches"])
            lines.extend(plan["fabric_checks"])
            lines.append("Будут применены все выбранные версии вместе. Миры и конфиги не меняются.")

            def apply(_):
                self._protect(profile)
                self._max(len(plan["downloads"]))
                changes.apply(plan, self._status, self._progress)
                self.mod_update_scan = None
                self.mod_test_offers.clear()

            return self._confirm(apply, title="Применить обновления модов", label="Обновить выбранные",
                                 modUpdates=plan["versions"], lines=lines)

        return self._job("Проверяю выбранные версии и зависимости…", preview, cancellable=True)

    def _cmd_toggle_mod(self, identifier, filename):
        profile = self._profile(identifier)

        def plan():
            changes, actions = self.api.plan_toggle(profile, filename)
            checks = self.api.dependency_checks(profile)
            if filename.casefold().endswith(".disabled"):
                installed = self.api.installed(profile)
                checks.validates_local_changes(
                    (name for name, _, _ in self.api.list_files(profile, installed=installed)), installed, (),
                    [(source.name, target.name) for source, target in changes],
                    {mod["filename"]: actions[1][key] for key, mod in actions[0].items()},
                )
            if len(changes) <= 1 and not actions[0] and not checks.notices:
                self._protected(profile, lambda: self.api.toggle(profile, changes, actions, self._status))
                return None
            return self._confirm(
                lambda _: self._protected(profile, lambda: self.api.toggle(profile, changes, actions, self._status)),
                title="Изменить состояние модов", label="Применить",
                lines=[target.name for _, target in changes] + [item["title"] for item in actions[0].values()] + sorted(checks.notices),
            )
        return self._job("Проверяю зависимости…", plan, cancellable=True)

    def _cmd_remove_mod(self, identifier, filename):
        profile = self._profile(identifier)
        return self._job("Удаляю мод…", lambda: self._protected(profile, lambda: self.api.remove(profile, filename)), cancellable=True)

    def _cmd_import_mods(self, identifier, paths):
        profile = self._profile(identifier)
        self.api.require_loader(profile)
        files = [open_file("mod_import", path) for path in paths or ()]
        if not files:
            return None

        def plan():
            pending = import_preview(profile, files, self._status)
            return self._confirm(lambda values: self._protected(profile, lambda: pending.apply(values["selected"])), cleanup=pending.close,
                                 title="Проверка импорта модов", label="Импортировать",
                                 entries=[{"name": e.relative.as_posix(), "reason": e.reason, "state": e.state}
                                          for e in pending.entries])
        return self._job("Проверяю файлы…", plan, cancellable=True)

    def _cmd_export_mods(self, identifier, names, path, overwrite=False):
        profile = self._profile(identifier)
        if not names:
            raise LauncherError("Укажи моды для экспорта.")
        target = destination("mod_export", path, overwrite)
        self._job("Экспортирую моды…", lambda: export_mods(profile, names, target, self._status, overwrite=overwrite),
                  cancellable=True)
        return target.name
