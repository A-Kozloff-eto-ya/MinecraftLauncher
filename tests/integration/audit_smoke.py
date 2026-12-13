"""Regression tests for the audited launcher paths, without network or live saves."""
import hashlib
import lzma
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import desktop
import game_io
import operation
from build_archives import export_build
from launcher_core import LauncherError, write_json
from local_mods import ModImport, export_mods
from minecraft_launcher_lib.exceptions import InvalidChecksum


def expect(error, action):
    try:
        action()
    except error:
        return
    raise AssertionError(f'Expected {error.__name__}')


class Response:
    status_code = 200

    def __init__(self, raw):
        self.raw = raw
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def get(self, *_args, **_kwargs):
        return self


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    url = 'https://example.invalid/resource'
    target = root / 'resource.jar'
    target.write_bytes(b'old healthy file')
    data = b'complete payload' * 32768
    expected = hashlib.sha1(data, usedforsecurity=False).hexdigest()
    wrong = Response(BytesIO(b'broken'))
    expect(InvalidChecksum, lambda: game_io.download_file(url, target, sha1=expected, session=wrong, overwrite=True))
    assert wrong.closed and target.read_bytes() == b'old healthy file'

    op = operation.Operation()

    class CancelledStream(BytesIO):
        def read(self, size):
            data = super().read(size)
            op.request_cancel()
            return data

    interrupted = Response(CancelledStream(data))
    with operation.operation_context(op), game_io.DownloadPool(max_workers=1) as pool:
        task = pool.submit(game_io.download_file, url, target, sha1=expected, session=interrupted, overwrite=True)
        expect(operation.OperationCancelled, task.result)
    assert interrupted.closed and target.read_bytes() == b'old healthy file'
    assert not list(root.glob('.minecraft-download-*'))
    compressed = Response(BytesIO(lzma.compress(data)))
    assert game_io.download_file(url, target, sha1=expected, session=compressed, lzma_compressed=True, overwrite=True)
    assert compressed.closed and target.read_bytes() == data

    app = desktop.Desktop(root, None)
    profile = app.store.create(name='Test', version='1.21.1', loader='fabric', loader_version='0.16.0')
    app._changes(profile)
    profile.mods_dir.mkdir()
    # Reverse insertion order deliberately exercises transitive dependency shutdown.
    mods = {}
    for i in reversed(range(100)):
        mod = f'mod{i}'
        file = f'{mod}.jar'
        (profile.mods_dir / file).write_bytes(b'fixture')
        mods[mod] = {'filename': file, 'title': mod, 'requires': [f'mod{i-1}'] if i else ['mod99']}
    write_json(profile.mods_receipt, mods)
    changes, _ = app.api.plan_toggle(profile, 'mod0.jar')
    assert len(changes) == len({source for source, _ in changes}) == 100
    with patch.object(app.api, 'installed', wraps=app.api.installed) as receipt:
        assert len(app._cmd_mods(profile.id)) == 100
        assert receipt.call_count == 1

    config = profile.directory / 'config' / 'feature.txt'
    config.parent.mkdir()
    config.write_text('before')
    plan = ModImport(profile)
    plan.add(Path('config/feature.txt'), BytesIO(b'imported'), lambda *_: None)
    assert plan.entries[0].state == 'conflict'
    config.write_text('newer change')
    expect(LauncherError, lambda: plan.apply([True]))
    assert config.read_text() == 'newer change'

    archive = root / 'build.zip'
    mods_archive = root / 'mods.zip'
    for path, action in ((archive, lambda notify: export_build(profile, archive, False, notify, overwrite=False)),
                         (mods_archive, lambda notify: export_mods(profile, ['mod0.jar'], mods_archive, notify, overwrite=False))):
        expect(LauncherError, lambda: action(lambda *_: path.write_bytes(b'new destination')))
        assert path.read_bytes() == b'new destination'
    assert not list(root.glob('.*-export-*'))

    first = app._confirm(lambda _: None, cleanup=lambda: None)
    second = app._confirm(lambda _: 'latest')
    app._cmd_cancel(first['token'])
    assert app._cmd_commit(second['token']) == 'latest'

    vanilla = app.store.create(name='Server test', version='1.21.1', loader='vanilla')
    client = type('Process', (), {'poll': lambda _self: None})()
    app._changes(vanilla)
    app.appearance.shared_source = {'root': 'https://example.invalid/csl/'}
    with (patch.object(app.appearance, 'publish') as publish,
          patch.object(app, '_skin_runtime', return_value=vanilla) as runtime,
          patch.object(app.appearance, 'sync_game') as sync,
          patch.object(app.game, 'launch', return_value=(client, root / 'stdout.log', False)) as launch):
        app._cmd_play(vanilla.id, skin_service=False)
        assert not publish.called and not runtime.called
        assert sync.call_args.kwargs == {'include_shared': False}
        assert launch.call_args.args[0] == vanilla
        client.poll = lambda: 7
        # A command can start after exit even before the next UI poll, without losing the exit code.
        assert app._job('Next', lambda: 'Ready') == 'Ready'
        notice = app._cmd_activity()
        assert notice['failed'] == vanilla.id and notice['exitMessage'].endswith('7.')
        assert 'failed' not in app._cmd_activity()
        app.settings["skin_consent"] = app._skin_consent_key()
        app._cmd_play(vanilla.id)
        assert publish.call_args.kwargs == {'timeout': 5}
        assert runtime.called

print('Audit checks OK: atomic downloads and exports, active cancellation, dependency traversal, import conflicts and no-skin launch.')
