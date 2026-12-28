"""Install sherpa-onnx and its compact English/Chinese ZipVoice model for NPC speech."""

import json
import platform
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

from setup_models import data_dir, download


# 2.0 removed the built-in English phonemizer that the ZipVoice CLI needs.
RELEASE = "v1.13.8"
ASSETS = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
MODEL = "sherpa-onnx-zipvoice-distill-int8-zh-en-emilia"
BUILDS = {
    ("Windows", "amd64"): ("win-x64-shared-MD-Release", "3e971a04b2e0ba4dfa53d381a006367ce8c9f5f09b4ae00043e9845c2baded22"),
    ("Darwin", "arm64"): ("osx-arm64-shared", "b10e5c7e2c30ea03de9c442655d14860d9edc475c6251d58a8f5f06e913a1d56"),
    ("Darwin", "x86_64"): ("osx-x64-shared", "54aad64acee9d2d596535a6080d6f22602a720af5460e1d50461b1e1b06bee40"),
}
FFMPEG_WHEELS = {
    ("Windows", "amd64"): ("02fa47c83703c37df6bfe4896aab339013f62bf02c5ebf2dce6da56af04ffc0a",
        "2c/c6/fa760e12a2483469e2bf5058c5faff664acf66cadb4df2ad6205b016a73d/imageio_ffmpeg-0.6.0-py3-none-win_amd64.whl"),
    ("Darwin", "arm64"): ("b1ae3173414b5fc5f538a726c4e48ea97edc0d2cdc11f103afee655c463fa742",
        "40/5c/f3d8a657d362cc93b81aab8feda487317da5b5d31c0e1fdfd5e986e55d17/imageio_ffmpeg-0.6.0-py3-none-macosx_11_0_arm64.whl"),
    ("Darwin", "x86_64"): ("9d2baaf867088508d4a3458e61eeb30e945c4ad8016025545f66c4b5aaef0a61",
        "da/58/87ef68ac83f4c7690961bce288fd8e382bc5f1513860fc7f90a9c1c1c6bf/imageio_ffmpeg-0.6.0-py3-none-macosx_10_9_intel.macosx_10_9_x86_64.whl"),
}


def unpack(root, tag, folder, digest, report):
    target = root / folder
    if not target.is_dir():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            archive = Path(tmp) / (folder + ".tar.bz2")
            download(f"{ASSETS}/{tag}/{archive.name}", digest, archive, report)
            with tarfile.open(archive) as bundle:
                bundle.extractall(tmp, filter="data")
            (Path(tmp) / folder).rename(target)
    return target


def install_runtime(root, report):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    target = (platform.system(), platform.machine().lower())
    if target not in BUILDS:
        raise ValueError("Choose a local speech engine for this architecture.")
    suffix, digest = BUILDS[target]
    return unpack(root, RELEASE, f"sherpa-onnx-{RELEASE}-{suffix}", digest, report), target


def install_sherpa_stt(root, report):
    root = Path(root)
    runtime, target = install_runtime(root, report)
    exe = "sherpa-onnx-offline" + (".exe" if target[0] == "Windows" else "")
    model = root / "models/whisper-base.en-onnx"
    files = {
        "base.en-encoder.int8.onnx": "ef6b936f4c9b1d90a3b68634b60c4ed8576b26172b33c2535ec0e933c9edb823",
        "base.en-decoder.int8.onnx": "f7162ad6db2dbef16cfaeaa7f945b9d7dd9c1b8d472f6aca82f2273d185e4d41",
        "base.en-tokens.txt": "306cd27f03c1a714eca7108e03d66b7dc042abe8c258b44c199a7ed9838dd930",
    }
    repo = "https://huggingface.co/csukuangfj/sherpa-onnx-whisper-base.en/resolve/59eea950fc76df2453efb57e6c0fd334548e8ffe"
    for name, digest in files.items():
        if not (model / name).is_file():
            download(f"{repo}/{name}?download=true", digest, model / name, report)
    return str(next(runtime.rglob(exe))), str(model / "base.en-encoder.int8.onnx")


def install_voice(root, report):
    root = Path(root)
    runtime, target = install_runtime(root, report)
    model = unpack(root, "tts-models", MODEL, "77219c8b40f4ee8d73a7f902305ff6c1128ef9b54461c41b4ca6ed890b6c2803", report)
    vocoder = model / "vocos_24khz.onnx"
    if not vocoder.is_file():
        download(f"{ASSETS}/vocoder-models/{vocoder.name}", "bcb3b970e384161c4d634f0bb9e999ff1c471b34c9bc0b1049a5014065ed3cc0", vocoder, report)
    exe = "sherpa-onnx-offline-tts" + (".exe" if target[0] == "Windows" else "")
    cli = next(runtime.rglob(exe))
    spec = {"zipvoice": {"cli": str(cli.relative_to(root)), "model_dir": model.name}}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        name = "ffmpeg.exe" if target[0] == "Windows" else "ffmpeg"
        ffmpeg = root / "imageio-ffmpeg-0.6.0" / name
        if not ffmpeg.is_file():
            wheel_digest, path = FFMPEG_WHEELS[target]
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                wheel = Path(tmp) / Path(path).name
                download(f"https://files.pythonhosted.org/packages/{path}", wheel_digest, wheel, report)
                with zipfile.ZipFile(wheel) as bundle:
                    member, = (n for n in bundle.namelist() if n.startswith("imageio_ffmpeg/binaries/ffmpeg-"))
                    staged = Path(tmp) / name
                    with bundle.open(member) as src, staged.open("wb") as dest:
                        shutil.copyfileobj(src, dest)
                    staged.chmod(0o755)
                    ffmpeg.parent.mkdir(exist_ok=True)
                    staged.replace(ffmpeg)
    spec["zipvoice"]["ffmpeg"] = str(ffmpeg)
    mapping = root / "voices.json"
    if mapping.exists() and json.loads(mapping.read_text(encoding="utf-8")) != spec:
        mapping = root / "voices.zipvoice.json"
    mapping.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return str(mapping)


if __name__ == "__main__":
    print(install_voice(data_dir(), print))
