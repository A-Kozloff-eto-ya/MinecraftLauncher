"""Optional cold/warm/backend restart comparison on synthetic 256px icons."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from desktop import Desktop
from mod_cache import thumbnail
from time import perf_counter
from PIL import Image, ImageDraw
from zipfile import ZipFile
from io import BytesIO
import tempfile,json
print("Mods | cold ms | warm ms | disk cache ms | warm after restart ms")
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    for count in (300,500,1000,2500):
        app=Desktop(root,None)
        p=app.store.create(name=str(count),version='1.21.1',loader='fabric')
        p.mods_dir.mkdir()
        app._changes(p)
        for i in range(count):
            with ZipFile(p.mods_dir/f'mod{i}.jar','w') as archive:
                archive.writestr('fabric.mod.json', json.dumps(dict(id=f'mod{i}',schemaVersion=1,version='1.0',name=f'Item {i}',icon='logo.png')))
                img=Image.new("RGBA",(256,256),(i%250,50,80,255))
                ImageDraw.Draw(img).text((60,60),str(i),font_size=54)
                buff=BytesIO()
                img.save(buff,'PNG')
                archive.writestr('logo.png',buff.getvalue())
        def measure(app):
            t=perf_counter()
            mods=app._cmd_mods(p.id,lazy_icons=True)
            assert len(mods)==count and all(x['lazyIcon'] for x in mods)
            assert len(app._cmd_mod_icons(p.id,[row['file'] for row in mods[:24]]))==24
            return round((perf_counter()-t)*1000,1)
        thumbnail.cache_clear()
        cold=measure(app)
        warm=measure(app)
        thumbnail.cache_clear()
        reopened=Desktop(root,None)
        print(count,cold,warm,measure(reopened),measure(reopened))
