# -*- mode: python ; coding: utf-8 -*-
"""One-dir macOS bundle: Stenopad.app.

One-dir, not one-file. A one-file build unpacks the entire archive into a
temporary directory on *every* launch; at 1.4 GB of torch and mlx that is a
minute of copying before the first pixel, repeated forever. One-dir pays the
cost once, at install.

Weights are deliberately NOT bundled. They are 5.5 GB, they change independently
of the code, and macOS would have to verify every byte of them at each launch.
The app ships empty and downloads them into the user's own HuggingFace cache on
first run, which also means a second copy of the app costs nothing.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent

# --- what the app reads at runtime but Python never imports -----------------
datas = [
    (str(ROOT / "web" / "dist"), "web/dist"),
]
# schema.sql and the built-in templates are read by path, not imported, so
# nothing in the dependency graph points at them.
datas += collect_data_files("stenopad", includes=["**/*.sql", "**/*.md"])
helper = ROOT / "native" / "stenopad-audio-aarch64-apple-darwin"
if helper.is_file():
    datas.append((str(helper), "native"))
# llama-server links its ggml/llama dylibs through @loader_path, so the whole
# directory travels together or none of it does. `make llama` puts it there.
llama_dir = ROOT / "native" / "llama.cpp"
if llama_dir.is_dir():
    datas.append((str(llama_dir), "native/llama.cpp"))

binaries = []
hiddenimports = collect_submodules("stenopad")

# --- ML stacks that resolve modules and data files dynamically --------------
# Each of these fails at runtime rather than build time when under-collected,
# which is what `probe_models` exists to catch before a user does.
for package in (
    "torch",
    "torchaudio",
    "mlx",
    "mlx_lm",
    "mlx_whisper",
    "parakeet_mlx",
    "pyannote",
    "pyannote.audio",
    "lightning_fabric",
    "pytorch_lightning",
    "speechbrain",
    "transformers",
    "tokenizers",
    "huggingface_hub",
    "onnxruntime",
    "gliner",
    "sentencepiece",
    "weasyprint",
    "truststore",
):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # Pulled in transitively by torch/transformers and never used here. Each is
    # tens to hundreds of megabytes. matplotlib is NOT on this list: pyannote
    # imports it on the diarisation path, and excluding it cost a bundle where
    # every other model loaded and diarisation died with ModuleNotFoundError.
    excludes=["tkinter", "PyQt5", "PySide2", "IPython", "notebook", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="stenopad",
    console=False,
    disable_windowed_traceback=False,
    target_arch="arm64",
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="stenopad",
)

app = BUNDLE(
    coll,
    name="Stenopad.app",
    icon=str(ROOT / "packaging" / "stenopad.icns"),
    bundle_identifier="com.stenopad.app",
    info_plist={
        # The Swift helper records the microphone through this process, so the
        # usage description has to be on the bundle the user launches.
        "NSMicrophoneUsageDescription": "Stenopad records meetings you start.",
        "NSHighResolutionCapable": True,
        # No Dock icon or menu bar: the UI is a browser tab.
        "LSBackgroundOnly": False,
    },
)
