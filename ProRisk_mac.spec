# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for ProRisk on macOS — produces ProRisk.app.

Build ON A MAC with:
    pyinstaller ProRisk_mac.spec --clean --noconfirm

Run from the folder containing:
    prorisk_app_20.py, ProRisk_engine.py, license_client.py,
    chart_export.py, atrisk_import.py, icon.icns
    (see build_mac.sh, which also generates icon.icns from the PNG)

Notes:
  * BUNDLE wraps the binary into a proper ProRisk.app that users drag to
    /Applications.
  * argv_emulation=True lets a user double-click a .prorisk model file in
    Finder and have it open in the app.
  * The hidden-import list is identical to the Windows spec — those are Python
    packaging concerns, not OS ones.
"""

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hiddenimports = [], [], []
for pkg in ("scipy", "statsmodels", "pandas", "numpy",
            "reportlab", "openpyxl", "matplotlib", "patsy"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += collect_submodules("scipy.special")
hiddenimports += collect_submodules("scipy.stats")
hiddenimports += collect_submodules("statsmodels.tsa")
hiddenimports += [
    "scipy._lib.array_api_compat.numpy.fft",
    "scipy.special._cdflib",
    "statsmodels.tsa.statespace.sarimax",
    "statsmodels.tsa.holtwinters",
    "pandas._libs.tslibs.timedeltas",
    "openpyxl.cell._writer",
    "unittest",
    "unittest.mock",
    "numpy.testing",
    "scipy._lib.array_api_compat.numpy",
    # imported lazily inside functions, so PyInstaller's static analysis
    # can miss them — force them in (same reason as the Windows build).
    "chart_export",
    "atrisk_import",
]

# Bundle the app's own modules. Note: NO icon.ico here — macOS uses icon.icns,
# attached to the BUNDLE below rather than shipped as a data file.
datas += [
    ("ProRisk_engine.py", "."),
    ("license_client.py", "."),
    ("chart_export.py", "."),
    ("atrisk_import.py", "."),
]

a = Analysis(
    ["prorisk_app_20.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter.test",
        # Anaconda ships PyQt5 AND PySide6; PyInstaller refuses to bundle two
        # Qt bindings at once. ProRisk uses Tkinter, not Qt, so exclude all of
        # them. Also drop other large Anaconda extras the app never imports,
        # to keep the .app smaller and the build clean.
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        "IPython", "jedi", "sphinx", "black", "pytest",
        "notebook", "nbconvert", "nbformat", "zmq", "tornado",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ProRisk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # UPX is unreliable on macOS binaries — leave off
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=True,       # open .prorisk files from Finder
    target_arch=None,          # None = build for THIS machine's chip. On an
                               # Intel Mac this produces an x86_64 app that runs
                               # on Intel natively AND on Apple Silicon via
                               # Rosetta — i.e. a single Intel build covers
                               # every Mac. (universal2 was dropped because
                               # Anaconda ships arch-specific, not universal,
                               # libraries, so it silently fell back to one arch
                               # and left Intel users unable to launch.)
    codesign_identity=None,    # set to your Developer ID for signing (see build_mac.sh)
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ProRisk",
)

app = BUNDLE(
    coll,
    name="ProRisk.app",
    icon="icon.icns",
    bundle_identifier="app.prorisk.desktop",
    info_plist={
        "CFBundleName": "ProRisk",
        "CFBundleDisplayName": "ProRisk",
        "CFBundleShortVersionString": "1.0.1",
        "CFBundleVersion": "1.0.1",
        "NSHighResolutionCapable": True,      # crisp on Retina displays
        "LSMinimumSystemVersion": "11.0",     # Big Sur and later
        "NSHumanReadableCopyright": "© 2026 ProRisk Analytics",
        # Register the .prorisk model file type so double-click opens the app.
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "ProRisk Model",
            "CFBundleTypeExtensions": ["prorisk"],
            "CFBundleTypeRole": "Editor",
        }],
    },
)
