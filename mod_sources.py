"""Recognize original catalog binaries by SHA-512 without replacing any mod files."""
from __future__ import annotations

import re
from collections import defaultdict
from functools import lru_cache
from http.client import HTTPException

from build_profiles import is_link
from launcher_core import LauncherError, read_json, safe_filename, write_json
from local_mods import read_mod
from operation import checkpoint, stream_digest

ID = re.compile(r"[A-Za-z0-9]{1,64}")
HASH = re.compile(r"[a-fA-F0-9]{128}")
NON_MOD_FILES = {"sources-jar", "dev-jar", "javadoc-jar", "required-resource-pack", "optional-resource-pack", "signature"}


def normalized(name):
    return name.removesuffix(".disabled")


def regular_stamp(path):
    if is_link(path) or not path.is_file():
        return None
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino


@lru_cache(maxsize=2048)
def file_hash(path, stamp):
    with path.open("rb") as stream:
        digest = stream_digest(stream, "sha512")
    if regular_stamp(path) != stamp:
        raise OSError("Mod file changed during hashing")
    return digest


def matches_receipt(path, entry):
    expected = str(entry.get("sha512", ""))
    if not HASH.fullmatch(expected):
        return True
    try:
        stamp = regular_stamp(path)
        return stamp is not None and file_hash(path, stamp) == expected.lower()
    except OSError:
        return False


def recognized_file(version, digest):
    if not isinstance(version, dict) or not all(isinstance(version.get(key), str) and ID.fullmatch(version[key])
                                                 for key in ("id", "project_id")):
        return False
    if (not isinstance(version.get("version_number"), str) or not version["version_number"] or
            not isinstance(version.get("loaders"), list) or not isinstance(version.get("game_versions"), list)
            or not isinstance(version.get("files"), list)):
        return False
    return any(isinstance(item, dict) and isinstance(item.get("filename"), str) and item["filename"].lower().endswith(".jar")
               and item.get("file_type") not in NON_MOD_FILES and isinstance(item.get("hashes"), dict)
               and str(item["hashes"].get("sha512", "")).lower() == digest for item in version.get("files", ()))


def catalog_record(version, filename, digest, known_versions, *, title=None):
    requires, pinned, incompatible = [], {}, []
    for relation in version.get("dependencies") or ():
        if not isinstance(relation, dict):
            continue
        exact = relation.get("version_id")
        project = relation.get("project_id") or known_versions.get(exact)
        if relation.get("dependency_type") == "required" and project:
            if project not in requires:
                requires.append(project)
            if exact:
                pinned[project] = exact
        if relation.get("dependency_type") == "incompatible":
            incompatible.append({key: relation[key] for key in ("project_id", "version_id", "file_name") if relation.get(key)})
    return {"title": title or version.get("name") or normalized(filename), "filename": normalized(filename),
            "version": version["version_number"], "version_id": version["id"], "sha512": digest,
            "date_published": version.get("date_published"),
            "requires": requires, "required_versions": pinned, "incompatible": incompatible}


def recognize_local_mods(profile, api, *, filename=None, progress=None):
    directory = profile.mods_dir
    report = {"linked": [], "unrecognized": 0, "duplicates": 0, "duplicateProjects": [],
              "incompatible": 0, "error": "", "changed": False}
    if not directory.is_dir() or is_link(directory):
        return report
    receipt_file = profile.mods_receipt
    if (receipt_file.exists() or receipt_file.is_symlink()) and is_link(receipt_file):
        raise LauncherError("Список установленных модов находится по ссылке. Распознавание отменено.")
    receipt = read_json(receipt_file, {})
    installed = api.installed(profile)
    by_name = {item["filename"].casefold(): (key, item) for key, item in installed.items()}
    names = [name for name, _, _ in api.list_files(profile, installed=installed)]
    if filename is not None:
        filename = safe_filename(filename)
        if filename not in names:
            raise LauncherError("Файл мода не найден.")
        project, item = by_name.get(normalized(filename).casefold(), (None, {}))
        if project and item.get("version_id") and matches_receipt(directory / filename, item):
            report["linked"].append({"project": project, "file": filename})
            return report
    # Legacy receipt entries are kept. Imported files with no version and records with a known
    # checksum get checked. A changed binary can no longer inherit a catalog identity by filename.
    candidates = []
    for name in names:
        _, item = by_name.get(normalized(name).casefold(), (None, {}))
        if not item.get("version_id") or HASH.fullmatch(str(item.get("sha512", ""))):
            candidates.append(name)
    groups, remove, snapshots = defaultdict(list), set(), {}
    if progress:
        progress(0, len(candidates))
    for index, name in enumerate(candidates, 1):
        checkpoint()
        path = directory / name
        try:
            stamp = regular_stamp(path)
            if stamp is None:
                raise OSError("Not a regular mod file")
            digest = file_hash(path, stamp)
        except OSError:
            report["unrecognized"] += int(filename is None or filename == name)
        else:
            project, old = by_name.get(normalized(name).casefold(), (None, {}))
            if project and old.get("version_id") and str(old.get("sha512", "")).lower() == digest:
                if name == filename:
                    report["linked"].append({"project": project, "file": name})
            else:
                if project and (filename is None or filename == name):
                    remove.add(project)
                snapshots[name] = stamp
                groups[digest].append(name)
        if progress:
            progress(index, len(candidates))
    hits = {}
    digests = list(groups)
    for offset in range(0, len(digests), 100):
        checkpoint()
        try:
            result = api.versions_by_hash(digests[offset:offset + 100])
        except (LauncherError, OSError, ValueError, HTTPException) as exc:
            report["error"] = str(exc)
            break
        for digest in digests[offset:offset + 100]:
            version = result.get(digest)
            if recognized_file(version, digest):
                hits[digest] = version
    # A failed batch may hide another version of the same project among its files.
    if report["error"]:
        return report

    matched = defaultdict(list)
    for digest, files in groups.items():
        version = hits.get(digest)
        relevant = len(files) if filename is None else int(filename in files)
        if not version:
            report["unrecognized"] += relevant
            continue
        if not api.is_compatible(profile, version):
            report["incompatible"] += relevant
            continue
        matched[version["project_id"]].extend((name, digest, version) for name in files)

    updated = {key: item for key, item in receipt.items() if key not in remove}
    known_versions = {item["version_id"]: key for key, item in installed.items()
                      if key not in remove and item.get("version_id")}
    known_versions.update((item["id"], item["project_id"]) for item in hits.values())
    for project, files in matched.items():
        checkpoint()
        if filename is not None and not any(name == filename for name, _, _ in files):
            continue
        # If more than one file belongs to this project, never guess which should be updated.
        if len(files) != 1 or (project in installed and project not in remove):
            report["duplicates"] += len(files)
            report["duplicateProjects"].append(project)
            continue
        name, digest, version = files[0]
        local = read_mod(directory / name)
        if (current := updated.get(project)) and current.get("filename") != normalized(name):
            # A stale entry for a removed file is safe to replace only when not present on disk.
            if api.file_path(profile, current["filename"]).is_file():
                report["duplicates"] += 1
                continue
        updated[project] = catalog_record(version, name, digest, known_versions, title=local.title)
        report["linked"].append({"project": project, "file": name})

    if updated != receipt:
        if read_json(receipt_file, {}) != receipt or any(regular_stamp(directory / name) != stamp for name, stamp in snapshots.items()):
            raise LauncherError("Файлы модов изменились во время проверки. Запусти её снова.")
        checkpoint()
        write_json(receipt_file, updated)
        report["changed"] = True
    return report
