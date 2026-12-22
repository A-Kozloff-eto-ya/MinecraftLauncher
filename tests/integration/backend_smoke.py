import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import desktop

with tempfile.TemporaryDirectory() as tmp:
    app = desktop.Desktop(Path(tmp), None)
    def call(command, **args):
        reply = app.invoke(command, args)
        assert reply['ok'], reply
        return reply['data']
    assert call('snapshot')['profiles'] == []
    app.game.cached_catalog = lambda: [
        {'id':'26.4-rc-1','type':'snapshot'}, {'id':'26.3','type':'release'},
        {'id':'old','type':'old_beta'},
    ]
    app.game.loader_catalog = lambda: {'fabric':['26.4-rc-1','26.3','old'], 'forge':['26.3']}
    versions = call('versions')
    assert versions['versions'] == [{'id':'26.4-rc-1','type':'snapshot'}, {'id':'26.3','type':'release'}]
    assert versions['loaders'] == {'fabric':['26.4-rc-1','26.3'], 'forge':['26.3']}
    a = call('create', name='Forest', version='1.21.1', loader='vanilla')
    assert call('snapshot')['selected'] == a
    b = app._changes(app.store.create(name='Fabric test',version='1.21.1',loader='fabric',loader_version='0.16.0'))
    assert call('snapshot')['selected'] == b
    call('select',identifier=a)
    assert call('snapshot')['selected'] == a
    call('edit',identifier=a,name='Forest Forever',memory=3072)
    assert app._profile(a).memory == 3072
    archive = app.base / 'test-export.zip'
    assert call('export_build',identifier=a,worlds=False,path=str(archive)) == archive.name
    files = call('file_browse',purpose='build_import',path=str(app.base))
    assert any(item['path'] == str(archive) for item in files['entries'])
    assert call('file_target',purpose='build_export',path=str(app.base),filename='test-export')['exists']
    plan = call('import_build',path=str(archive))
    copy = call('commit', token=plan['token'], values={'name':'Imported Test'})
    assert app._profile(copy).name == 'Imported Test'
    call('select',identifier=a)
    assert call('mods',identifier=b) == []
    mods = app._profile(b).mods_dir
    mods.mkdir(parents=True)
    (mods/'local.jar.disabled').write_bytes(b'local')
    assert call('mods',identifier=b)[0]['enabled'] is False
    app.api.search = lambda profile, query, offset, **kw: {'hits':[{'project_id':'sodium'}],'total_hits':1}
    assert call('search',identifier=b)['hits'][0]['project_id'] == 'sodium'
    appearance = call('appearance',identifier=b)
    assert not appearance['skin']
    assert call('avatar_textures',look=appearance['active'])['skin'].startswith('data:image/png;base64,')
    call('settings',nickname='TestPlayer',memory='4096')
    assert call('snapshot')['nickname'] == 'TestPlayer'
    with patch.object(app.game,'launch',return_value=(type('Process',(),{'poll':lambda _self:None})(),Path('test'),None)):
        call('play',identifier=a)
    assert call('snapshot')['recent'] == [a]
    assert call('activity')['running'] == a
    print('Desktop backend OK: create, rename, ZIP export/import, mod list, search, skin preview, preferences and simulated launch.')
