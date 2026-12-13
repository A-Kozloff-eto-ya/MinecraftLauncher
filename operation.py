"""Cooperative cancellation shared by the desktop commands and their workers."""
import hashlib
import os
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from uuid import uuid4
from zipfile import ZipInfo


class OperationCancelled(Exception):
    pass


class Operation:
    def __init__(self):
        self.id = uuid4().hex
        self._lock = Lock()
        self._state = "working"
        self._files = {}
        self._received = self._completed = 0

    def transfers(self):
        with self._lock:
            return dict(bytes=self._received, completed=self._completed,
                        files=[item.copy() for item in self._files.values()])

    @contextmanager
    def transfer(self, name, size):
        token = object()
        row = dict(name=name, total=size, bytes=0)
        with self._lock:
            self._files[token] = row

        def add(count):
            with self._lock:
                row["bytes"] += count
                self._received += count
        try:
            yield add
            with self._lock:
                self._completed += 1
        finally:
            with self._lock:
                self._files.pop(token, None)

    def state(self):
        with self._lock:
            return self._state

    def request_cancel(self):
        with self._lock:
            if self._state == "working":
                self._state = "cancelling"
            return self._state == "cancelling"

    def check(self):
        if self.state() == "cancelling":
            raise OperationCancelled("Действие отменено.")

    def finish(self):
        """Close the cancellation window before publishing a result or committing files."""
        with self._lock:
            if self._state == "cancelling":
                raise OperationCancelled("Действие отменено.")
            if self._state == "working":
                self._state = "finishing"

    def close(self):
        with self._lock:
            self._state = "closed"


_operation = ContextVar("launcher_operation", default=None)


@contextmanager
def operation_context(operation):
    token = _operation.set(operation)
    try:
        yield
    finally:
        _operation.reset(token)


@contextmanager
def transfer(name, size=None):
    operation = _operation.get()
    if operation is None:
        yield lambda count: None
    else:
        with operation.transfer(name, size) as add:
            yield add


def checkpoint():
    current = _operation.get()
    if current is not None:
        current.check()


def finish_operation():
    current = _operation.get()
    if current is not None:
        current.finish()


def checked_chunks(stream, size=1024 * 1024):
    while True:
        checkpoint()
        chunk = stream.read(size)
        checkpoint()
        if not chunk:
            return
        yield chunk


def copy_stream(source, target):
    for chunk in checked_chunks(source):
        target.write(chunk)


def stream_digest(source, algorithm):
    digest = hashlib.new(algorithm)
    for chunk in checked_chunks(source):
        digest.update(chunk)
    return digest.hexdigest()


def publish_output(stage, destination, *, overwrite):
    """Commit a staging file without clobbering a new destination unless approved."""
    finish_operation()
    if overwrite:
        stage.replace(destination)
    elif os.name == "nt":
        stage.rename(destination)
    else:
        os.link(stage, destination)


def zip_file(archive, path, name):
    info = ZipInfo.from_file(path, name)
    info.compress_type = archive.compression
    # ZipInfo.compress_level became public in 3.13; the launcher also runs on 3.11.
    info._compresslevel = archive.compresslevel
    with path.open("rb") as source, archive.open(info, "w") as target:
        copy_stream(source, target)
