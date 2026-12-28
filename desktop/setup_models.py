"""Fetch the desktop runtimes and models selected in the companion."""

import hashlib
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen


LLAMA_TAG = "b12905"
WHISPER_TAG = "b5907"
LLAMA_BUILDS = {
    ("Windows", "x64"): ("win-cpu-x64.zip", "64ec63dc0a131fdb6d4dfd5fed95e26242c8721720e9c8f578f8241e1a912d77"),
    ("Windows", "arm64"): ("win-cpu-arm64.zip", "1a97cdaa4dbc9e5a04b316de99c13a2fd7697b0d9759c15701a45151da9df554"),
    ("Darwin", "x64"): ("macos-x64.tar.gz", "8f09fc0ff75f7c09e0f3ec3aa740b978b70031fc65edbb2bbd8ad1d16e986991"),
    ("Darwin", "arm64"): ("macos-arm64.tar.gz", "e2c871e19b074a745582aa289ba4d54fa66b24c842a4f5780b65d9a2f63a551e"),
}
WHISPER_BUILDS = {
    "x64": ("whisper-bin-x64.zip", "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b"),
    "arm64": ("whisper-bin-win-cpu-arm64.zip", "4e522946827dcbc517d3cd7ee8d6cfe760e8143076924ac8513622694aa3ccfd"),
}
MODEL = "qwen2.5-1.5b-q4_k_m.gguf"
WHISPER_MODEL = "ggml-base.en.bin"


def data_dir():
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "PlayStation Real"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/PlayStation Real"
    return Path.home() / ".local/share/playstation-real"


def find_binary(directory, name):
    exe = name + (".exe" if os.name == "nt" else "")
    return next((str(p) for p in directory.rglob(exe) if p.is_file()), "") or shutil.which(name) or ""


def download(url, digest, destination, report):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        request = Request(url, headers={"User-Agent": "PlayStation-Real/1"})
        with urlopen(request, timeout=90) as response, temp.open("wb") as out:
            downloaded = 0
            for part in iter(lambda: response.read(1024 * 1024), b""):
                if downloaded % (8 * 1024 * 1024) == 0:
                    report(f"Downloading {destination.name} · {downloaded // 1024**2} MiB")
                fingerprint.update(part)
                out.write(part)
                downloaded += len(part)
        if fingerprint.hexdigest() != digest:
            raise ValueError(f"Incomplete or incorrect download of {destination.name}. Please retry.")
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def install_archive(root, project, tag, asset, digest, binary, report):
    folder = root / f"{project}-{tag}"
    existing = find_binary(folder, binary)
    if existing:
        return existing
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        archive = Path(tmp) / asset
        repo = "llama.cpp" if project == "llama" else "whisper.cpp"
        download(f"https://github.com/ggml-org/{repo}/releases/download/{tag}/{asset}", digest, archive, report)
        stage = Path(tmp) / "runtime"
        if asset.endswith(".zip"):
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(stage)
        else:
            with tarfile.open(archive) as bundle:
                bundle.extractall(stage, filter="data")
        if not find_binary(stage, binary):
            raise ValueError(f"{binary} is missing from {asset}")
        if not folder.exists():
            stage.rename(folder)
    return find_binary(folder, binary)


def install_defaults(root, report):
    root.mkdir(parents=True, exist_ok=True)
    os_name = platform.system()
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine().lower())
    if (os_name, arch) not in LLAMA_BUILDS:
        raise ValueError("Select a local llama-server executable and GGUF model for this computer.")
    suffix, digest = LLAMA_BUILDS[os_name, arch]
    llm = install_archive(root, "llama", LLAMA_TAG, f"llama-{LLAMA_TAG}-bin-{suffix}", digest, "llama-server", report)
    whisper = find_binary(root / f"whisper-{WHISPER_TAG}", "whisper-cli")
    if os_name == "Windows":
        asset, digest = WHISPER_BUILDS[arch]
        whisper = install_archive(root, "whisper", WHISPER_TAG, asset, digest, "whisper-cli", report)
    elif not whisper:
        whisper = next((p for p in ("/opt/homebrew/bin/whisper-cli", "/usr/local/bin/whisper-cli") if Path(p).is_file()), "")
    models = root / "models"
    model = models / MODEL
    speech = models / WHISPER_MODEL
    if not model.is_file():
        download("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf?download=true",
                 "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e", model, report)
    if os_name == "Darwin" and not whisper:
        from setup_voice import install_sherpa_stt
        whisper, speech = install_sherpa_stt(root, report)
    elif not speech.is_file():
        download("https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base.en.bin?download=true",
                 "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002", speech, report)
    return dict(llama_cli=llm, model=str(model), whisper_cli=str(whisper), whisper_model=str(speech))
