"""Official GitHub release updates for Windows Setup and Portable."""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from launcher_core import LauncherError, TLS_CONTEXT, USER_AGENT, read_json, safe_filename, write_json
from portable import APP as APP_NAME, ARCHIVE, MARKER, PROGRAM
from launcher_version import VERSION
from operation import Operation, OperationCancelled, checked_chunks, checkpoint, operation_context

REPO = "A-Kozloff-eto-ya/MinecraftLauncher"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
INSTALLER_NAME = "MinecraftLauncher-Setup.exe"
APP_ID = "{1BF2D7A7-C8C0-4C5F-ABD1-9E2D27DF3B6C}"
SIZE_LIMIT = 128 * 1024**2
INSTALLER_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
VERSION_PATTERN = re.compile(r"v?(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})")
WORKER_PATTERN = re.compile(r"portable-[0-9a-f]{32}")


def version_key(value):
    match = VERSION_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if not match:
        return None
    parts = tuple(map(int, match.groups()))
    return parts if max(parts) <= 65535 else None


@dataclass(frozen=True)
class Release:
    version: str
    release_url: str
    asset_url: str
    size: int
    digest: str


def parse_release(data, current=VERSION, *, portable_mode=False):
    if not isinstance(data, dict):
        raise LauncherError("GitHub вернул некорректное описание обновления.")
    tag = data.get("tag_name")
    version = version_key(tag)
    if data.get("draft") or data.get("prerelease") or not version or version <= version_key(current):
        return None
    assets = data.get("assets")
    package_name = ARCHIVE if portable_mode else INSTALLER_NAME
    matches = [item for item in assets if isinstance(item, dict) and item.get("name") == package_name
               and item.get("state") == "uploaded"] if isinstance(assets, list) else []
    if len(matches) != 1:
        raise LauncherError(f"В последнем релизе нет файла {package_name}.")
    asset = matches[0]
    size, digest = asset.get("size"), asset.get("digest")
    if type(size) is not int or not 0 < size <= SIZE_LIMIT or not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise LauncherError("Нет проверяемого размера или SHA-256. Скачай релиз вручную.")
    url = f"https://github.com/{REPO}/releases/download/{tag}/{package_name}"
    if asset.get("browser_download_url") != url:
        raise LauncherError("Неожиданный адрес обновления в релизе GitHub.")
    return Release(".".join(map(str, version)), f"https://github.com/{REPO}/releases/tag/{tag}", url, size, digest[7:])


def allowed_https(url, hosts):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.hostname in hosts and parts.port in {None, 443}
                and parts.username is None and parts.password is None)
    except ValueError:
        return False


class UpdateRedirects(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_https(newurl, self.hosts):
            raise LauncherError("GitHub перенаправил загрузку на неожиданный адрес.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_update(url, hosts, *, accept, timeout=6):
    if not allowed_https(url, hosts):
        raise LauncherError("Недопустимый адрес обновления.")
    opener = build_opener(HTTPSHandler(context=TLS_CONTEXT), UpdateRedirects(hosts))
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if hosts == {"api.github.com"}:
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    return opener.open(Request(url, headers=headers), timeout=timeout)


def fetch_release(*, portable_mode=False):
    with open_update(LATEST_URL, {"api.github.com"}, accept="application/vnd.github+json") as response:
        payload = response.read(1024**2 + 1)
    checkpoint()
    if len(payload) > 1024**2:
        raise LauncherError("Ответ GitHub слишком большой.")
    data = json.loads(payload)
    return parse_release(data, portable_mode=True) if portable_mode else parse_release(data)


def installed_directory():
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    import winreg

    executable = Path(sys.executable)
    if executable.name.casefold() != APP_NAME.casefold():
        return None
    key_path = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}_is1"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ | view) as key:
                value, _ = winreg.QueryValueEx(key, "InstallLocation")
            if Path(value).samefile(executable.parent):
                return executable.parent
        except (OSError, ValueError, TypeError):
            continue
    return None


def binary_version(path):
    dll = ctypes.windll.version
    ignored = ctypes.c_uint()
    size = dll.GetFileVersionInfoSizeW(str(path), ctypes.byref(ignored))
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not dll.GetFileVersionInfoW(str(path), 0, size, data):
        return None
    result, length = ctypes.c_void_p(), ctypes.c_uint()
    if not dll.VerQueryValueW(data, "\\", ctypes.byref(result), ctypes.byref(length)) or length.value < 52:
        return None
    fixed = ctypes.cast(result, ctypes.POINTER(ctypes.c_uint32))
    if fixed[0] != 0xFEEF04BD:
        return None
    return fixed[2] >> 16, fixed[2] & 0xFFFF, fixed[3] >> 16


def read_attempt(directory):
    try:
        data = read_json(directory / "attempt.json", {})
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def installation_running(data_dir):
    attempt = read_attempt(data_dir / "updates")
    tag, pid, started = version_key(attempt.get("version")), attempt.get("pid"), attempt.get("started")
    if (sys.platform != "win32" or not tag or tag <= version_key(VERSION) or type(pid) is not int
            or not 0 < pid < 2**32 or type(started) not in {int, float} or not 0 <= time.time() - started < 180):
        return False
    return process_running(pid)


def process_running(pid, timeout_ms=0):
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = wintypes.HANDLE, wintypes.DWORD
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel.WaitForSingleObject(handle, timeout_ms) == 258
    finally:
        kernel.CloseHandle(handle)


def portable_package(path, version, destination=None):
    """Validate the entire namespace before extracting into a new private directory."""
    try:
        with ZipFile(path) as archive:
            names = set()
            total = 0
            for entry in archive.infolist():
                checkpoint()
                name = entry.filename
                parts = name.split("/")
                total += entry.file_size
                if (name.casefold() in names or total > 512 * 1024**2
                        or (name not in (APP_NAME, MARKER) and not name.startswith("_internal/"))
                        or entry.is_dir() or entry.flag_bits & 1 or "\\" in name):
                    return False
                for part in parts:
                    safe_filename(part)
                names.add(name.casefold())
            required = {MARKER, APP_NAME, "_internal/desktop_ui/index.html"}
            if not required.issubset(archive.namelist()) or archive.getinfo(MARKER).file_size > 32:
                return False
            if archive.read(MARKER) != version.encode("ascii"):
                return False
            if destination:
                archive.extractall(destination)
        return True
    except (BadZipFile, LauncherError, KeyError, ValueError, NotImplementedError):
        return False


def replace_program(root, source):
    """Keep the original program for rollback until all replacements are in place."""
    stage = Path(tempfile.mkdtemp(prefix="swap-", dir=root / "data/updates"))
    cleanup = True
    try:
        shutil.copytree(source / "_internal", stage / "_internal")
        for name in (APP_NAME, MARKER):
            shutil.copyfile(source / name, stage / name)
        saved = []
        try:
            for name in PROGRAM:
                original = root / name
                backup = stage / ("old-" + name)
                original.rename(backup)
                saved.append((original, backup))
                (stage / name).rename(original)
        except OSError:
            # If even rollback is blocked, leave the original files available for recovery.
            cleanup = False
            for original, backup in reversed(saved):
                if original.exists():
                    original.rename(stage / original.name)
                backup.rename(original)
            cleanup = True
            raise
    finally:
        if cleanup:
            shutil.rmtree(stage, ignore_errors=True)


def apply_portable_update(worker, parent_pid):
    import msvcrt
    directory = worker.parent
    root = directory.parent.parent
    if (directory != root / "data/updates" or not WORKER_PATTERN.fullmatch(worker.name)
            or not (root / MARKER).is_file() or process_running(parent_pid, 30000)):
        return
    attempt = read_attempt(directory)
    if attempt.get("worker") != worker.name or attempt.get("version") != VERSION:
        return
    with (directory.parent / ".launcher.lock").open("a+b") as lock:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            replace_program(root, worker)
        except OSError as exc:
            (directory / "install.log").write_text(str(exc), encoding="utf-8")
            write_json(directory / "attempt.json", attempt | {"pid": None})
    subprocess.Popen([str(root / APP_NAME)], cwd=root, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


class LauncherUpdater:
    def __init__(self, data_dir, install_dir, *, portable_mode=False):
        self.install_dir = install_dir
        self.portable_mode = portable_mode
        self.directory = data_dir / "updates"
        self.package = self.directory / (ARCHIVE if portable_mode else INSTALLER_NAME)
        self.lock = threading.Lock()
        self.job = threading.Lock()
        self.operation = None
        self.release = None
        self.scheduled = None
        self.phase = "idle"
        self.progress = 0
        self.error = ""
        record = read_attempt(self.directory) if install_dir else {}
        self.attempted = record.get("version")
        worker = record.get("worker")
        if portable_mode and isinstance(worker, str) and WORKER_PATTERN.fullmatch(worker):
            pid = record.get("pid")
            if not isinstance(pid, int) or not process_running(pid, 3000):
                shutil.rmtree(self.directory / worker, ignore_errors=True)
        self.updated = False
        if install_dir and (attempted := version_key(self.attempted)):
            if attempted <= version_key(VERSION):
                self.attempted = None
                self.phase = "current"
                self.updated = attempted == version_key(VERSION)
                for path in (self.directory / "attempt.json", self.package):
                    with suppress(OSError):
                        path.unlink(missing_ok=True)
            else:
                self.phase = "retry"
                self.error = "Предыдущее автообновление не завершилось. Можно повторить установку вручную."

    def snapshot(self):
        with self.lock:
            release = self.release
            return {"supported": self.install_dir is not None, "current": VERSION, "phase": self.phase,
                    "received": self.progress, "total": release.size if release else 0,
                    "version": release.version if release else None, "error": self.error, "updated": self.updated,
                    "hasLog": bool(self.install_dir and (self.directory / "install.log").is_file())}

    def release_url(self):
        with self.lock:
            return self.release.release_url if self.release else RELEASES_URL

    def set_state(self, phase, error=""):
        with self.lock:
            self.phase, self.error = phase, error

    @contextmanager
    def operation_scope(self, phase):
        if not self.install_dir:
            raise LauncherError("Автообновление доступно только после установки лаунчера.")
        if not self.job.acquire(blocking=False):
            raise LauncherError("Обновление уже проверяется или скачивается.")
        operation = Operation()
        try:
            with self.lock:
                if self.scheduled:
                    raise LauncherError("Установщик уже запускается.")
                self.operation = operation
                self.phase, self.error, self.progress = phase, "", 0
            with operation_context(operation):
                yield
        except OperationCancelled:
            self.set_state("available" if self.release else "idle")
            raise
        except (LauncherError, OSError, ValueError, HTTPException) as exc:
            self.set_state("error", str(exc) if isinstance(exc, LauncherError) else "Не удалось получить обновление. Проверь подключение к GitHub.")
            logging.info("Launcher update failed (%s): %s", phase, exc)
        finally:
            with self.lock:
                self.operation = None
            self.job.release()

    def cancel(self):
        with self.lock:
            if self.operation:
                self.operation.request_cancel()
        return self.snapshot()

    def check(self):
        with self.operation_scope("checking"):
            with self.lock:
                self.release = None
            release = fetch_release(portable_mode=True) if self.portable_mode else fetch_release()
            checkpoint()
            with self.lock:
                self.release = release
                if release and self.attempted == release.version:
                    self.phase = "retry"
                    self.error = "Предыдущее автообновление не завершилось. Можно повторить установку вручную."
                else:
                    self.phase = "available" if release else "current"
        return self.snapshot()

    def matches_version(self, path, release):
        if self.portable_mode:
            return portable_package(path, release.version)
        return binary_version(path) == version_key(release.version)

    def verify(self, path, release):
        if not path.is_file() or path.stat().st_size != release.size:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in checked_chunks(stream, 256 * 1024):
                digest.update(chunk)
        return digest.hexdigest() == release.digest and self.matches_version(path, release)

    def download(self):
        with self.operation_scope("downloading"):
            release = self.release
            if release is None:
                raise LauncherError("Сначала проверь наличие новой версии.")
            self.directory.mkdir(parents=True, exist_ok=True)
            if not self.verify(self.package, release):
                self.download_package(release)
            checkpoint()
            with self.lock:
                self.progress, self.phase = release.size, "ready"
        return self.snapshot()

    def download_package(self, release):
        fd, name = tempfile.mkstemp(prefix=".launcher-update-", suffix=self.package.suffix, dir=self.directory)
        stage = Path(name)
        try:
            digest = hashlib.sha256()
            received = 0
            with os.fdopen(fd, "wb") as stream:
                with open_update(release.asset_url, INSTALLER_HOSTS, accept="application/octet-stream", timeout=10) as response:
                    for chunk in checked_chunks(response, 256 * 1024):
                        received += len(chunk)
                        if received > release.size:
                            raise LauncherError("Размер файла больше указанного в релизе.")
                        digest.update(chunk)
                        stream.write(chunk)
                        with self.lock:
                            self.progress = received
            if received != release.size or digest.hexdigest() != release.digest:
                raise LauncherError("Размер или SHA-256 файла не совпали с релизом GitHub.")
            if not self.matches_version(stage, release):
                raise LauncherError("Содержимое обновления не соответствует версии на GitHub.")
            checkpoint()
            stage.replace(self.package)
        finally:
            stage.unlink(missing_ok=True)

    def schedule_install(self):
        if not self.job.acquire(blocking=False):
            raise LauncherError("Дождись завершения загрузки обновления.")
        try:
            if not self.install_dir or self.phase != "ready" or not self.release:
                raise LauncherError("Скачай обновление перед установкой.")
            if not self.verify(self.package, self.release):
                self.set_state("error", "Проверка обновления не прошла. Скачай его заново.")
                raise LauncherError(self.error)
            self.scheduled = self.release
            self.set_state("installing")
        finally:
            self.job.release()

    def launch_scheduled(self):
        if not self.scheduled:
            return
        release = self.scheduled
        record = {"version": release.version, "started": time.time()}
        command = [
            str(self.package), "/SILENT", "/SP-", "/NORESTART",
            "/NOCLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS", f"/DIR={self.install_dir}",
            f"/LOG={self.directory / 'install.log'}", f"/LAUNCHERWAITPID={os.getpid()}",
        ]
        if self.portable_mode:
            worker = self.directory / ("portable-" + uuid4().hex)
            worker.mkdir()
            try:
                with self.package.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    stream.seek(0)
                    if digest != release.digest or not portable_package(stream, release.version, worker):
                        raise LauncherError("Повреждён архив Portable.")
            except Exception:
                shutil.rmtree(worker, ignore_errors=True)
                raise
            record["worker"] = worker.name
            command = [str(worker / APP_NAME), "--apply-portable-update", str(os.getpid())]
        write_json(self.directory / "attempt.json", record)
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            process = subprocess.Popen(command, cwd=self.directory,
                                       env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            if bundle:
                ctypes.windll.kernel32.SetDllDirectoryW(bundle)
        try:
            write_json(self.directory / "attempt.json", record | {"pid": process.pid})
        except OSError:
            logging.exception("Could not record update installer PID")

    def reset_install(self):
        with self.lock:
            self.scheduled = None
            self.phase = "ready"
