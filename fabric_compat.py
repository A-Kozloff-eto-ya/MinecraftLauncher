"""Check Fabric dependencies from client mod manifests without running any JAR."""
from __future__ import annotations

import json
import re
import tempfile
from collections import defaultdict
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from build_profiles import is_link
from launcher_core import LauncherError, ModFileConflict, display_mod_version
from operation import checkpoint

MAX_MANIFEST = 256 * 1024
MAX_INSPECTION_DOWNLOAD = 32 * 1024**2
SEMVER = re.compile(r"([0-9]+(?:\.[0-9]+)*)(?:-([0-9A-Za-z.-]*))?(?:\+[^\s]+)?")
MOD_ID = re.compile(r"[a-z][a-z0-9_-]{1,63}")
WILDCARD = re.compile(r"([0-9]+(?:\.[0-9]+)*)\.[xX*](?:\.[xX*])*")
OPERATOR = re.compile(r"(>=|<=|>|<|=|~|\^)?(.+)")


def components(text):
    parts = text.split(".")
    if any(len(part) > 10 or int(part) >= 2**31 for part in parts):
        return None
    return tuple(map(int, parts))


def semantic(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 180:
        return None
    match = SEMVER.fullmatch(value)
    if not match or (parts := components(match[1])) is None:
        return None
    prerelease = match[2]
    if prerelease is None:
        pre = (2, ())  # Released builds sort after pre-releases.
    elif prerelease == "":
        pre = (0, ())  # Fabric's empty pre-release is the lower bound for all pre-releases.
    else:
        ids = prerelease.split(".")
        if not all(ids):
            return None
        pre = (1, tuple((0, len(x), x) if re.fullmatch(r"0|[1-9][0-9]*", x) else (1, x) for x in ids))
    return parts, pre


def padded(parts, size):
    return parts + (0,) * max(size - len(parts), 0)


def term_matches(term, value):
    if term == "*":
        return True
    match = OPERATOR.fullmatch(term)
    if not match:
        return None
    op, target_text = match[1] or "=", match[2]
    if wildcard := WILDCARD.fullmatch(target_text):
        prefix = components(wildcard[1])
        if prefix is None or op != "=" or value is None:
            return None
        return padded(value[0], len(prefix))[:len(prefix)] == prefix
    target = semantic(target_text)
    if target is None or value is None:
        return None  # Do not relax a catalog requirement on syntax we cannot verify.
    size = max(len(value[0]), len(target[0]), 2)
    a, b = padded(value[0], size), padded(target[0], size)
    lhs, rhs = (a, value[1]), (b, target[1])
    if op in {"~", "^"}:
        size = 2 if op == "~" else 1
        return lhs >= rhs and a[:size] == b[:size]
    return {"=": lhs == rhs, ">": lhs > rhs, ">=": lhs >= rhs,
            "<": lhs < rhs, "<=": lhs <= rhs}[op]


def matches(rule, version):
    """True or False for supported clauses, None if a verdict cannot be established."""
    alternatives = rule if isinstance(rule, list) else [rule]
    if not alternatives or any(not isinstance(item, str) or len(item) > 512 for item in alternatives):
        return None
    value = semantic(version)
    result = []
    for alternative in alternatives:
        terms = [term_matches(term.strip(), value) for term in alternative.split(" ") if term.strip()]
        result.append(None if None in terms else all(terms))
    if None in result:
        return None
    return any(result)


def read_manifest(path):
    checkpoint()
    with ZipFile(path) as jar:
        info = jar.getinfo("fabric.mod.json")
        if info.file_size > MAX_MANIFEST:
            return None
        with jar.open(info) as stream:
            payload = stream.read(MAX_MANIFEST + 1)
    checkpoint()
    if len(payload) > MAX_MANIFEST:
        return None
    # Some working Fabric JARs contain literal newlines in their descriptions.
    data = json.loads(payload, strict=False)
    if (not isinstance(data, dict) or data.get("schemaVersion") != 1 or
            data.get("environment", "*") not in {"*", "client"} or
            not isinstance(data.get("id"), str) or not MOD_ID.fullmatch(data["id"]) or
            not isinstance(data.get("version"), str) or not 1 <= len(data["version"]) <= 180 or
            any(not isinstance(data.get(key, {}), dict) for key in ("depends", "breaks", "conflicts"))):
        return None
    fields = ("id", "name", "version", "depends", "breaks", "conflicts", "provides", "jars")
    return {key: data[key] for key in fields if key in data}


def nested_libraries(path, doc, budget, depth=0):
    """Bound recursion, expanded bytes and entry count for embedded dependencies."""
    from io import BytesIO
    if not doc.get("jars"):
        return
    if depth >= 4 or not isinstance(doc["jars"], list):
        raise ValueError
    with ZipFile(path) as jar:
        for entry in doc["jars"]:
            checkpoint()
            info = jar.getinfo(entry["file"])
            budget[0] -= info.file_size
            budget[1] -= 1
            if min(budget) < 0:
                raise ValueError
            stream = BytesIO(jar.read(info))
            child = read_manifest(stream)
            if not child:
                raise ValueError
            yield child
            yield from nested_libraries(stream, child, budget, depth+1)


def compatible(dependent, pinned, candidate):
    if not all((dependent, pinned, candidate)):
        return False
    if not all(semantic(doc["version"]) is not None for doc in (dependent, pinned, candidate)):
        return False
    host_id, dep_id = dependent["id"], candidate["id"]
    if pinned["id"] != dep_id or host_id == dep_id:
        return False
    required = dependent.get("depends", {}).get(dep_id)
    if required is None or matches(required, candidate["version"]) is not True:
        return False
    for first, second in ((dependent, candidate), (candidate, dependent)):
        mod, version = second["id"], second["version"]
        if mod in first.get("depends", {}) and matches(first["depends"][mod], version) is not True:
            return False
        for field in ("breaks", "conflicts"):
            if mod in first.get(field, {}) and matches(first[field][mod], version) is not False:
                return False
    return True


class FabricChecks:
    def __init__(self, profile, api, catalog=None, cache=None):
        self.profile, self.api = profile, api
        self.catalog = {} if catalog is None else catalog
        self.cache = {} if cache is None else cache
        self.accepted = set()
        self.notices = set()
        self.installed = None

    def local_manifest(self, name):
        path = self.profile.mods_dir / name
        if is_link(self.profile.mods_dir) or is_link(path):
            return None
        stat = path.stat()
        key = path, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino
        if key not in self.cache:
            self.cache[key] = self._read(path)
        return self.cache[key]

    @staticmethod
    def _read(path):
        try:
            return read_manifest(path)
        except (OSError, ValueError, BadZipFile, KeyError, TypeError, RuntimeError, NotImplementedError):
            return None

    def _manifest(self, project, version_id):
        if self.installed is None:
            self.installed = self.api.installed(self.profile)
        current = self.installed.get(project)
        if current and current.get("version_id") == version_id:
            path = self.api.file_path(self.profile, current["filename"])
            return self.local_manifest(path.name)

        version = self.api.read_version(version_id, self.catalog)
        if version.get("id") != version_id or version.get("project_id") != project or not self.api.is_compatible(self.profile, version):
            return None
        files = [file for file in version["files"] if file["filename"].lower().endswith(".jar")]
        if not files:
            return None
        file = next((file for file in files if file.get("primary")), files[0])
        return self.remote_manifest(file)

    def remote_manifest(self, file):
        if type(file.get("size")) is not int or not 0 < file["size"] <= MAX_INSPECTION_DOWNLOAD:
            return None
        digest = file.get("hashes", {}).get("sha512")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{128}", digest):
            return None
        key = "catalog-jar", digest.lower(), file["size"]
        if key not in self.cache:
            with tempfile.TemporaryDirectory(prefix=".launcher-fabric-check-", dir=self.profile.directory, ignore_cleanup_errors=True) as tmp:
                path = Path(tmp) / "inspect.jar"
                self.api.download(file, path)
                self.cache[key] = self._read(path)
        return self.cache[key]

    def validates_local_changes(self, existing, installed, removed, switches, downloads, *, projects=None):
        """Check hard rules on affected pairs involving a file not identified by the catalog.

        `downloads` maps final filenames to catalog file records. `switches` pairs old and
        new filenames. Disabled JARs never participate in the final active set.
        """
        if self.profile.loader != "fabric":
            return
        active = lambda name: name.lower().endswith(".jar")
        managed = {item["filename"].casefold() for item in installed.values() if item.get("version_id")}
        moved = {target: source for source, target in switches if active(target)}
        fetched = {name: file for name, file in downloads.items() if active(name)}
        changed = moved.keys() | fetched.keys()
        if not changed:
            return
        skipped = set(removed) | {source for source, _ in switches}
        kept = {name: name for name in existing if active(name) and name not in skipped}
        paths = kept | moved
        local = {name for name in paths if name.casefold() not in managed}
        if not local:
            return

        manifests = {}
        unreadable = set()
        for name in sorted(local):
            checkpoint()
            try:
                doc = self.local_manifest(paths[name])
            except OSError:
                doc = None
            if doc:
                manifests[name] = doc
            else:
                unreadable.add(name)
        if manifests:
            targets = (paths.keys() | fetched.keys()) - local if local & changed else changed - local
            for name in sorted(targets):
                checkpoint()
                try:
                    doc = self.remote_manifest(fetched[name]) if name in fetched else self.local_manifest(paths[name])
                except (LauncherError, OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
                    raise LauncherError(f"Не удалось проверить манифест «{name}». Повтори проверку.") from exc
                if doc:
                    manifests[name] = doc
                else:
                    unreadable.add(name)
            self._check_local_pairs(manifests, local, changed, paths, projects or {})
        if unreadable:
            items = ", ".join(sorted(unreadable)[:3])
            extra = f" и ещё {len(unreadable) - 3}" if len(unreadable) > 3 else ""
            self.notices.add(f"Не удалось прочитать правила Fabric для файлов: {items}{extra}.")

    def check_import(self, incoming, *, preview=False, scan=False, violations=None):
        """Check the final active set, including other files in the same import."""
        existing = {}
        for path in (() if scan else self.profile.mods_dir.glob("*.jar")):
            checkpoint()
            if path.is_file():
                existing[path.name] = self.local_manifest(path.name)
        additions = {}
        for name, path in incoming.items():
            if violations is not None and path.parent == self.profile.mods_dir:
                additions[name] = self.local_manifest(path.name)
            else:
                additions[name] = self._read(path)
        full = existing | additions
        docs = {name: doc for name, doc in full.items() if doc}
        supplied = {"minecraft", "java", "fabricloader"}
        uncertain = len(docs) != len(full)
        direct = {doc["id"] for doc in docs.values()}
        alternatives = defaultdict(list)

        def provide_aliases(mod):
            aliases = mod.get("provides")
            if isinstance(aliases, list):
                for alias in aliases:
                    if isinstance(alias, str):
                        alternatives[alias].append(mod["version"])

        budget = [128 * 1024**2, 1024]
        for name, doc in docs.items():
            supplied.add(doc["id"])
            try:
                for child in nested_libraries(incoming.get(name, self.profile.mods_dir / name), doc, budget):
                    alternatives[child["id"]].append(child["version"])
                    provide_aliases(child)
            except (OSError, KeyError, TypeError, BadZipFile, RuntimeError, ValueError, EOFError):
                uncertain = True
            provide_aliases(doc)
        supplied.update(alternatives)

        overridden = (self.profile.directory / "config" / "fabric_loader_dependencies.json").exists()
        issues = {}
        for name, doc in additions.items():
            checkpoint()
            if not doc:
                issues[name] = ("warn", "Не удалось проверить правила Fabric.")
                continue
            if not overridden:
                for dep, rule in doc.get("depends", {}).items():
                    # Direct dependencies are checked by _check_local_pairs below.
                    if dep in direct or dep not in alternatives:
                        continue
                    versions = alternatives[dep]
                    if all(matches(rule, ver) is False for ver in versions):
                        message = (f"Для «{name}» нет подходящей версии библиотеки Fabric «{dep}». "
                                   f"Доступные версии: {', '.join(versions)}.")
                        issues[name] = ("warn" if uncertain else "block", message)
                        if violations is not None:
                            violations[name, dep] = message
                missing = sorted(doc.get("depends", {}).keys() - supplied)
                if missing:
                    message = f"Для «{name}» не найдены зависимости Fabric: " + ", ".join(missing) + "."
                    if violations is not None:
                        for dep in missing:
                            violations[name, dep] = f"Для «{name}» нужна библиотека Fabric «{dep}»."
                    if uncertain:
                        issues[name] = ("warn", message + " Проверь вложенные библиотеки.")
                    else:
                        issues[name] = ("block", message)
            elif preview:
                issues[name] = ("warn", "В сборке заданы особые правила зависимостей Fabric.")
        if preview:
            def note(message, first, second):
                if violations is not None:
                    violations[first, second, message] = message
                both_new = first in additions and second in additions
                for name in (first, second):
                    if name in additions and issues.get(name, (None,))[0] != "block":
                        issues[name] = ("warn" if both_new else "block", message)
            self._check_local_pairs(docs, set(additions), set(additions), {}, {}, report=note)
            return issues
        for state, reason in issues.values():
            if state == "block":
                raise LauncherError(reason)
        self._check_local_pairs(docs, set(additions), set(additions), {k: k for k in docs}, {})

    def _check_local_pairs(self, manifests, local, changed, paths, projects, *, report=None):
        by_id = defaultdict(list)
        for name, doc in manifests.items():
            by_id[doc["id"]].append(name)
        overridden = (self.profile.directory / "config" / "fabric_loader_dependencies.json").exists()
        if overridden:
            self.notices.add("В сборке есть переопределения Fabric. Правила из манифестов не проверены.")

        def title(name):
            label = manifests[name].get("name")
            return label.strip()[:120] if isinstance(label, str) and label.strip() else name

        def conflict(message, *names):
            if report:
                report(message, *names)
                return
            raise ModFileConflict(message, files=(paths[name] for name in names if name in local),
                                  projects=(projects[name] for name in names if name in projects))

        for name, doc in manifests.items():
            checkpoint()
            for other in by_id[doc["id"]]:
                if name != other and (name in local or other in local) and (name in changed or other in changed):
                    conflict(
                        f"Файлы «{name}» и «{other}» содержат один и тот же мод Fabric ({doc['id']}). Отключи или удали один из них.",
                        name, other,
                    )
            if overridden:
                continue
            for field in ("depends", "breaks"):
                for mod_id, rule in doc.get(field, {}).items():
                    for other in by_id.get(mod_id, ()):
                        if name == other or not (name in changed or other in changed) or not (name in local or other in local):
                            continue
                        actual = manifests[other]["version"]
                        verdict = matches(rule, actual)
                        if verdict is (field == "breaks"):
                            requirement = " или ".join(rule) if isinstance(rule, list) else rule
                            author = display_mod_version(doc["version"], self.profile)
                            version = display_mod_version(actual, self.profile)
                            action = "требует" if field == "depends" else "запрещает"
                            conflict(
                                f"«{title(name)}» ({author}) {action} «{title(other)}» версии {requirement}. Выбрана версия {version}.",
                                name, other,
                            )
                        if verdict is None:
                            self.notices.add(f"Не удалось сравнить версии по правилу Fabric между «{title(name)}» и «{title(other)}».")

    def allows(self, dependent, project, required_id, found):
        if self.profile.loader != "fabric" or not dependent or not dependent.get("project_id") or not dependent.get("version_id"):
            return False
        if not found.get("version_id"):
            return False
        # An edited dependency configuration changes the effective Fabric declarations.
        if (self.profile.directory / "config" / "fabric_loader_dependencies.json").exists():
            return False
        try:
            host = self._manifest(dependent["project_id"], dependent["version_id"])
            pinned = self._manifest(project, required_id) if host else None
            candidate = self._manifest(project, found["version_id"]) if pinned else None
            if not compatible(host, pinned, candidate):
                return False
        except (LauncherError, OSError, ValueError, BadZipFile, KeyError, TypeError, RuntimeError):
            return False
        requirement = host["depends"][candidate["id"]]
        text = " или ".join(requirement) if isinstance(requirement, list) else requirement
        version = display_mod_version(candidate["version"], self.profile)
        self.accepted.add(f"По манифестам Fabric «{dependent['title']}» допускает «{found['title']}» {version} ({text}).")
        return True
