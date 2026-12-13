"""Resource limits for the pinned minecraft-launcher-lib Windows installer."""
import hashlib
import lzma
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from threading import BoundedSemaphore

import requests

from operation import OperationCancelled, checked_chunks, checkpoint, stream_digest, transfer


WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))
TIMEOUT = (8, 25)  # Connect and socket read timeouts, not a deadline for the whole download.


class DownloadPool(ThreadPoolExecutor):
    def __init__(self, max_workers=None):
        workers = min(WORKERS, max_workers) if max_workers is not None else WORKERS
        super().__init__(max_workers=workers, thread_name_prefix="minecraft-download")
        self.slots = BoundedSemaphore(2 * workers)

    def submit(self, fn, /, *args, **kwargs):
        while not self.slots.acquire(timeout=.1):
            checkpoint()
        try:
            checkpoint()
            future = super().submit(copy_context().run, fn, *args, **kwargs)
        except BaseException:
            self.slots.release()
            raise
        future.add_done_callback(lambda _: self.slots.release())
        return future

    def __exit__(self, exc_type, exc, traceback):
        self.shutdown(wait=True, cancel_futures=exc_type is not None)
        return False


class InstallerProcess:
    """Watch only Java installer processes owned by the active job."""
    PIPE = subprocess.PIPE

    @staticmethod
    def run(command, *, check=False, **kwargs):
        checkpoint()
        with subprocess.Popen(command, **kwargs) as process:
            try:
                while True:
                    checkpoint()
                    try:
                        stdout, stderr = process.communicate(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        continue
            except OperationCancelled:
                if process.poll() is None:
                    process.terminate()
                process.communicate()
                raise
            result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
            if check:
                result.check_returncode()
            return result


class InstallerSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return super().request(method, url, **kwargs)


class InstallerRequests:
    """Provide defaults in the installer's modules without altering requests for other code."""
    @staticmethod
    def session():
        return InstallerSession()

    @staticmethod
    def get(url, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        return requests.get(url, **kwargs)

    def __getattr__(self, name):
        return getattr(requests, name)


def download_file(url, path, callback=None, sha1=None, lzma_compressed=False,
                  session=None, minecraft_directory=None, overwrite=False):
    """Match the pinned installer's helper while publishing only complete files."""
    from minecraft_launcher_lib._helper import get_user_agent
    from minecraft_launcher_lib.exceptions import FileOutsideMinecraftDirectory, InvalidChecksum

    checkpoint()
    target = Path(path)
    if minecraft_directory is not None and not target.resolve().is_relative_to(Path(minecraft_directory).resolve()):
        raise FileOutsideMinecraftDirectory(str(target), str(minecraft_directory))
    if not overwrite and target.is_file():
        if sha1 is None:
            return False
        with target.open("rb") as cached:
            if stream_digest(cached, "sha1") == sha1:
                return False

    target.parent.mkdir(parents=True, exist_ok=True)
    if callback and (status := callback.get("setStatus")):
        status(f"Загружаю {target.name}…")
    client = session if session is not None else InstallerRequests()
    with client.get(url, stream=True, headers={"user-agent": get_user_agent()}) as response:
        if response.status_code != 200:
            if sha1 is not None:
                response.raise_for_status()
            return False
        response.raw.decode_content = True
        fd, temporary = tempfile.mkstemp(prefix=".minecraft-download-", suffix=".tmp", dir=target.parent)
        stage = Path(temporary)
        digest = hashlib.sha1(usedforsecurity=False) if sha1 is not None else None
        try:
            def write(source, output):
                for chunk in checked_chunks(source, 64 * 1024):
                    if digest is not None:
                        digest.update(chunk)
                    output.write(chunk)
                    received(len(chunk))

            with os.fdopen(fd, "wb") as output, transfer(target.name) as received:
                if lzma_compressed:
                    with lzma.LZMAFile(response.raw) as decoded:
                        write(decoded, output)
                else:
                    write(response.raw, output)
            if digest is not None and (checksum := digest.hexdigest()) != sha1:
                raise InvalidChecksum(url, str(target), sha1, checksum)
            checkpoint()
            stage.replace(target)
        finally:
            stage.unlink(missing_ok=True)
    return True


@lru_cache(maxsize=1)
def limit_installer_io():
    # Version 8.0 does not expose a worker limit through install_minecraft_version().
    if version("minecraft-launcher-lib") != "8.0":
        raise RuntimeError("Для этого адаптера нужна minecraft-launcher-lib 8.0. Обнови зависимости из requirements.txt.")
    from minecraft_launcher_lib import _helper, install, runtime
    from minecraft_launcher_lib.mod_loader import _fabric, _forge, _neoforge, _quilt

    targets = (_helper, install, runtime, _fabric, _forge, _neoforge, _quilt)
    if not all(hasattr(module, "download_file") for module in targets):
        raise RuntimeError("Изменился интерфейс загрузки minecraft-launcher-lib. Проверь версию библиотеки.")
    bounded_requests = InstallerRequests()
    for module in (install, runtime):
        module.ThreadPoolExecutor = DownloadPool
    for module in (_helper, install, runtime):
        module.requests = bounded_requests
    for module in (_fabric, _forge, _neoforge, _quilt):
        module.subprocess = InstallerProcess
    for module in targets:
        module.download_file = download_file
