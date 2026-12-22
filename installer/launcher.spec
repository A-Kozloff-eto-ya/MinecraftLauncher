import sys
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata


project = Path(SPECPATH).parent
launcher_icon = project / "assets" / "launcher.ico"
data = [
    (str(project / "skin-service.json"), "."),
    (str(project / "desktop_ui"), "desktop_ui"),
    (str(launcher_icon), "assets"),
]
for dependency in ("minecraft-launcher-lib", "certifi", "Pillow",
                   "requests", "charset-normalizer", "idna", "urllib3", "rarfile", "pywebview"):
    data += copy_metadata(dependency)

python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    data.append((str(python_license), "licenses/python"))

analysis = Analysis(
    [str(project / "desktop.py")],
    pathex=[str(project)],
    datas=data,
    excludes=["tkinter", "PIL.ImageTk"],
)
executable = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MinecraftLauncher",
    icon=str(launcher_icon),
    console=False,
    upx=False,
)
distribution = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    upx=False,
    name="MinecraftLauncher",
)
