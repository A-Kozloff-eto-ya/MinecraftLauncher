import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import desktop
import operation
import local_mods


def threaded(desktop, action, args):
    results = []
    worker = threading.Thread(target=lambda: results.append(desktop.invoke(action, args)), daemon=True)
    worker.start()
    return worker, results


def pause(fn, entered, release):
    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return fn(*args, **kwargs)
    return delayed


def cancel(desktop, identifier):
    result = desktop.invoke("cancel_operation", {"identifier": identifier})
    assert result["ok"] and result["data"]["cancelling"], result


def wait_cancelled(worker, results):
    worker.join(5)
    assert not worker.is_alive() and results[0].get("cancelled"), results


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    app = desktop.Desktop(root, None)
    p = app.store.create(name="Test", version="1.21.1", loader="fabric", loader_version="0.16.0")
    app._changes(p)
    (p.directory / "options.txt").write_text("unchanged", encoding="utf-8")
    archive = root / "export.zip"
    archive.write_bytes(b"existing destination")
    app._choose = lambda *_a, **_kw: [archive]

    entered, release = threading.Event(), threading.Event()
    with patch.object(operation, "copy_stream", pause(operation.copy_stream, entered, release)):
        worker, results = threaded(app, "export_build", {"identifier": p.id, "worlds": False, "path": str(archive), "overwrite": True})
        assert entered.wait(5)
        identifier = app._activity()["operation"]
        cancel(app, identifier)
        release.set()
        wait_cancelled(worker, results)
    assert archive.read_bytes() == b"existing destination"
    assert not list(root.glob(".build-export-*"))

    entered, release = threading.Event(), threading.Event()
    with patch("build_profiles.copy_stream", pause(operation.copy_stream, entered, release)):
        worker, results = threaded(app, "copy", {"identifier": p.id, "name": "Duplicate", "worlds": False})
        assert entered.wait(5)
        next_id = app._activity()["operation"]
        assert next_id != identifier
        assert app.invoke("cancel_operation", {"identifier": identifier})["data"]["cancelling"] is False
        cancel(app, next_id)
        release.set()
        wait_cancelled(worker, results)
    assert [entry.name for entry in app.store.root.iterdir()] == [p.id]

    plan = local_mods.ModImport(p)
    old = p.directory / "config" / "existing.txt"
    old.parent.mkdir()
    old.write_bytes(b"original")
    for index in range(2):
        file = plan.stage / str(index)
        file.write_bytes(b"replacement")
        dest, state = ("existing.txt", "conflict") if index == 0 else ("new.txt", "ok")
        plan.entries.append(local_mods.ImportEntry(Path("config") / dest, file, state, ""))
    op = operation.Operation()
    def interrupt_second_move():
        if old.read_bytes() == b"replacement":
            op.request_cancel()
        operation.checkpoint()
    with operation.operation_context(op), patch.object(local_mods, "checkpoint", interrupt_second_move):
        try:
            plan.apply([True, True])
        except operation.OperationCancelled:
            pass
        else:
            raise AssertionError("Expected rollback")
    assert old.read_bytes() == b"original" and not (old.parent / "new.txt").exists()
    assert not plan.stage.exists()

    entered, release = threading.Event(), threading.Event()
    app.api.search = pause(lambda *_a, **_kw: {"hits": [], "total_hits": 0}, entered, release)
    worker, results = threaded(app, "search", {"identifier": p.id, "request": "catalog-test"})
    assert entered.wait(5)
    assert app.invoke("cancel_search", {"request": "catalog-test"})["data"]
    release.set()
    wait_cancelled(worker, results)
    assert not app.searches

    entered, release = threading.Event(), threading.Event()
    def install(_profile, callbacks, **_kwargs):
        worker = threading.Thread(target=pause(callbacks["setStatus"], entered, release), args=("file",))
        # Capture the exception thrown at a Minecraft downloader callback on a library worker.
        with patch.object(threading, "excepthook", lambda error: callback_errors.append(error.exc_value)):
            worker.start()
            worker.join(5)
        assert not worker.is_alive()
        assert isinstance(callback_errors[0], operation.OperationCancelled)
    callback_errors = []
    app.game.install = install
    worker, results = threaded(app, "repair", {"identifier": p.id})
    assert entered.wait(5)
    cancel(app, app._activity()["operation"])
    release.set()
    wait_cancelled(worker, results)
    assert not app._activity()["busy"]

    op = operation.Operation()
    op.finish()
    assert not op.request_cancel()
    assert app.invoke("export_build", {"identifier": p.id, "worlds": False, "path": str(archive), "overwrite": True})["ok"]
    assert archive.read_bytes().startswith(b"PK")

print("Cancellation OK: streamed ZIP cleanup, copy cleanup, mod rollback, stale IDs, catalog, and installer workers.")
