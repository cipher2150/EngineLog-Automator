# PyInstaller spec: one-file, windowed build. Run from the repo root:
#   pyinstaller app_desktop/enginelog.spec
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))  # noqa: F821 (SPECPATH is injected by PyInstaller)

a = Analysis(  # noqa: F821
    [os.path.join(SPECPATH, "gui.py")],  # noqa: F821
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "logtool", "config.yaml"), "logtool")],
    excludes=["streamlit", "plotly", "pytest", "IPython", "tornado", "pyarrow", "scipy"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, a.binaries, a.datas, [],
    name="EngineLogAutomator",
    icon=os.path.join(SPECPATH, "icon.ico"),  # noqa: F821
    console=False,  # --windowed
    upx=False,
)
