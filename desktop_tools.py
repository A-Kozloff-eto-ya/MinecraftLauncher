"""Build tools for the desktop bridge."""
import logging
import os
import re
import shutil
import time
from pathlib import Path

from launcher_core import LauncherError, read_json, write_json
from world_backups import WorldBackups, find_world, retention_policy
from worlds import import_world, saved_worlds, world_compatibility


def java_choices(game, configured):
    paths = [configured, shutil.which("java")]
    if home := os.getenv("JAVA_HOME"):
        paths.append(Path(home) / "bin/java.exe")
    roots = [game.shared / "runtime"]
    for folder in ("ProgramFiles", "ProgramFiles(x86)"):
        if directory := os.getenv(folder):
            roots.extend(Path(directory) / vendor for vendor in ("Java", "Eclipse Adoptium", "Microsoft", "Amazon Corretto"))
    for root in roots:
        if root.is_dir():
            pattern = "*/*/*/bin/java.exe" if root == roots[0] else "*/bin/java.exe"
            paths.extend(root.glob(pattern))
    choices = {}
    for exe in paths:
        if not exe or not Path(exe).is_file():
            continue
        path = Path(exe)
        try:
            with (path.parent.parent / "release").open("r", encoding="utf-8") as file:
                props = dict(re.findall(r'^(\w+)="([^"\n]*)"', file.read(32768), re.M))
        except (OSError, UnicodeError):
            props = {}
        choices[path] = dict(path=str(path), version=props.get("JAVA_VERSION", "версия неизвестна"),
                             vendor=props.get("IMPLEMENTOR", ""), arch=props.get("OS_ARCH", ""))
    return list(choices.values())


class BuildTools:
    def _init_tools(self):
        self.stats_path = self.base / "sessions.json"
        try:
            stats = read_json(self.stats_path, {})
            self.stats = {k: row for k, row in stats.items() if isinstance(row, dict)
                          and all(type(row.get(field, 0)) is int for field in ("count", "seconds", "date", "duration"))
                          and (row.get("last") is None or isinstance(row.get("last"), dict))} if isinstance(stats, dict) else {}
        except (ValueError, OSError):
            self.stats = {}
            logging.warning("Unreadable session statistics")
        self.started = None
        self.downloads = []
        self.backups = WorldBackups(self.base)
        if "retention" in self.settings:
            try:
                self.backups.policy = retention_policy(self.settings["retention"])
            except LauncherError:
                logging.warning("Invalid backup retention settings. Cleanup disabled.")

    def _cmd_retention(self, policy=None, save=False):
        if policy is None:
            return self.backups.policy

        def update():
            checked = retention_policy(policy)
            candidates = self.backups.candidates(checked)
            if save:
                write_json(self.settings_path, self.settings | {"retention": checked})
                self.settings["retention"] = checked
                self.backups.policy = checked
            return dict(count=len(candidates), size=sum(r["size"] for r in candidates))

        return self._job("Проверяю правила хранения…", update)

    def _track(self, identifier, *, start):
        now = time.monotonic()
        old = self.stats.get(identifier, {})
        if start:
            self.started = now
            old = dict(old, count=old.get("count", 0) + 1, date=int(time.time()),
                       last=getattr(self.game, "last_launch", None))
        elif self.started is not None:
            duration = max(0, round(now - self.started))
            old = dict(old, seconds=old.get("seconds", 0) + duration, duration=duration)
            self.started = None
        self.stats[identifier] = old
        try:
            write_json(self.stats_path, self.stats)
        except OSError:
            logging.exception("Could not save session statistics")

    def _cmd_statistics(self):
        with self.process_lock:
            self._reap_game()
            return [dict(self.stats.get(p.id, {}), name=p.name, id=p.id,
                         live=int(time.monotonic()-self.started) if self.running == p.id and self.started else 0)
                    for p in list(self.profiles.values())]

    def _cmd_downloads(self):
        return dict(active=self._activity(), recent=list(self.downloads), update=self.updater.snapshot())

    def _cmd_java_list(self):
        return java_choices(self.game, self.settings["java_path"])

    def _java(self, profile):
        return self.settings.get("build_java", {}).get(profile.id, self.settings["java_path"])

    def _cmd_build_java(self, identifier, java=None):
        def save():
            self._profile(identifier)
            paths = self.settings["build_java"].copy()
            if java is None:
                paths.pop(identifier, None)
            else:
                paths[identifier] = self.game.custom_java(java) or ""
            self._save(build_java=paths)
        return self._job("Сохраняю Java…", save)

    def _protect(self, profile, reason="Перед изменением модов"):
        self.backups.protect(profile, self._status, reason)

    def _protected(self, profile, action):
        self._protect(profile)
        return action()

    def _cmd_worlds(self, identifier):
        profile = self._profile(identifier)
        items = []
        for world in saved_worlds(profile):
            state, message = world_compatibility(self.game, profile, world)
            items.append(dict(folder=world.directory.name, title=world.title, date=int(world.modified),
                              version=world.version, state=state, message=message, damaged=world.damaged))
        return dict(worlds=items, quick=self.game.quick_play_supported(profile))

    def _cmd_world_copy(self, identifier, folder, target, name):
        def copy():
            world = find_world(self._profile(identifier), folder)
            profile = self._profile(target)
            state, message = world_compatibility(self.game, profile, world)
            if state == "block":
                raise LauncherError(message)
            import_world(profile, world, name)
        return self._job("Копирую мир…", copy, cancellable=True)

    def _cmd_world_backup(self, identifier, folder):
        profile = self._profile(identifier)
        return self._job("Создаю копию…", lambda: self.backups.save(
            profile, find_world(profile, folder), "Вручную", self._status), cancellable=True)

    def _cmd_backups(self):
        return self.backups.list()

    def _cmd_world_recovery(self, identifier, folder, preferred=None):
        return self._job("Ищу и проверяю копии мира…", lambda: self.backups.recovery(
            self.game, self._profile(identifier), folder, preferred), cancellable=True)

    def _cmd_verify_backup(self, key):
        return self._job("Проверяю архив мира…", lambda: self.backups.verify(key), cancellable=True,
                         allow_running=True)

    def _cmd_restore_world(self, identifier, key, name):
        return self._job("Восстанавливаю мир…", lambda: self.backups.restore(
            self.game, self._profile(identifier), key, name), cancellable=True)

    def _cmd_delete_backup(self, key):
        return self._job("Удаляю копию…", lambda: self.backups.path(key).unlink())

    def _cmd_compare(self, identifier, other):
        def index(key):
            rows = self._cmd_mods(key, lazy_icons=True)
            return {(m["project"] or m["file"].casefold().removesuffix(".disabled")): m for m in rows}
        a, b = index(identifier), index(other)
        def label(m):
            if not m:
                return "—"
            return " ".join(filter(None, (m["name"], m["version"], "" if m["enabled"] else "(отключён)")))
        return [dict(left=label(a.get(k)), right=label(b.get(k))) for k in sorted(a.keys() | b.keys())
                if label(a.get(k)) != label(b.get(k)) or a.get(k, {}).get("file") != b.get(k, {}).get("file")]

    def _cmd_health(self, identifier):
        p = self._profile(identifier)
        runtime = self._runtime(p, repair=True)
        issues = []
        try:
            if not self.game.installed_version(runtime):
                issues.append("Игра ещё не установлена или файлы требуют проверки.")
            self.game.custom_java(self._java(p))
        except (LauncherError, OSError, ValueError) as error:
            issues.append(str(error))
        mods = self._cmd_mods(identifier, lazy_icons=True)
        if mods:
            from local_mods import check_manifests
            from mod_versioning import catalog_conflicts
            active = {m["file"]: p.mods_dir / m["file"] for m in mods if m["enabled"]}
            projects = {m["project"] for m in mods if m["enabled"] and m["project"]}
            issues.extend(str(exc) for exc in catalog_conflicts(self.api.installed(p), projects, projects, active))
            by_reason = {}
            for name, (_, reason) in check_manifests(p, active, preview=True, scan=True).items():
                by_reason.setdefault(reason, []).append(name)
            for reason, names in by_reason.items():
                if len(names) == 1:
                    issues.append(names[0] + " · " + reason)
                else:
                    issues.append(f"{reason} Файлов — {len(names)}. " + ", ".join(names[:3]) +
                                  ("…" if len(names) > 3 else ""))
        return dict(issues=issues, mods=len(mods), enabled=sum(m["enabled"] for m in mods),
                    worlds=len(saved_worlds(p)), free=shutil.disk_usage(p.directory).free,
                    java=self._java(p) or "Автоматически", runtime=runtime.loader)
