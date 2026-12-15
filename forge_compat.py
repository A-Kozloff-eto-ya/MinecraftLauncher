"""Check local Forge/NeoForge mod IDs and client dependency rules."""
import tomllib
from zipfile import ZipFile, BadZipFile
from collections import defaultdict

from build_profiles import is_link
from launcher_core import LauncherError
from operation import checkpoint


def manifests(path, loader):
    if is_link(path):
        return []
    try:
        with ZipFile(path) as jar:
            name = "META-INF/neoforge.mods.toml" if loader == "neoforge" and "META-INF/neoforge.mods.toml" in jar.NameToInfo else "META-INF/mods.toml"
            if jar.getinfo(name).file_size > 512 * 1024:
                return []
            doc = tomllib.loads(jar.read(name).decode("utf-8-sig"))
            return [(m["modId"], m.get("version"), doc.get("dependencies", {}).get(m["modId"], []))
                    for m in doc["mods"] if isinstance(m.get("modId"), str)]
    except (OSError, KeyError, TypeError, AttributeError, BadZipFile, ValueError, RuntimeError):
        return []


def check_forge(profile, files, incoming, preview, *, violations=None, cache=None):
    from local_mods import matches_version
    docs, suppliers, issues = {}, defaultdict(list), {}
    for name, path in files.items():
        checkpoint()
        if cache is None:
            docs[name] = manifests(path, profile.loader)
        else:
            if path not in cache:
                cache[path] = manifests(path, profile.loader)
            docs[name] = cache[path]
        for mod, version, _ in docs[name]:
            suppliers[mod].append((name, version))

    def issue(name, message, other=None, uncertain=False):
        if violations is not None and not uncertain:
            violations[name, other, message] = message
        for target in (name, other):
            if target not in incoming or issues.get(target, ("",))[0] == "block":
                continue
            warn = uncertain or (preview and name in incoming and other in incoming)
            issues[target] = ("warn" if warn else "block", message)

    uncertain = any(not data for data in docs.values())
    for name, entries in docs.items():
        if not entries:
            issue(name, "Правила зависимостей не удалось прочитать.", uncertain=True)
        for mod, _, rules in entries:
            for other, _ in suppliers[mod]:
                if other != name:
                    issue(name, f"Дубликат {mod} в {name} и {other}.", other)
            if not isinstance(rules, list):
                continue
            for rule in rules:
                if not isinstance(rule, dict) or rule.get("side") == "SERVER":
                    continue
                dep = rule.get("modId")
                if not isinstance(dep, str) or dep in ("minecraft", "forge", "neoforge", "java"):
                    continue
                mode = rule.get("type", "required" if rule.get("mandatory") else "optional")
                if mode not in ("required", "incompatible"):
                    continue
                if mode == "required" and not suppliers[dep]:
                    if violations is not None:
                        violations[name, dep] = f"Для «{name}» нужна библиотека «{dep}»."
                    issue(name, f"Для {mod} не найдена зависимость {dep}.", uncertain=uncertain)
                for other, version in suppliers[dep]:
                    rule_range = rule.get("versionRange") or "*"
                    match = matches_version(str(version), rule_range)
                    if match is None:
                        issue(name, f"Проверь версию {dep} для {mod} ({rule_range}).", other, True)
                    elif match == (mode == "incompatible"):
                        verb = "несовместим с" if match else "требует"
                        issue(name, f"{mod} {verb} {dep} {rule_range}. Установлено {version}.", other)
    if not preview:
        for state, reason in issues.values():
            if state == "block":
                raise LauncherError(reason)
    return issues
