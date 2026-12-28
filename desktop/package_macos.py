"""Build a Finder-launchable companion bundle for Intel or Apple Silicon."""

import argparse
import plistlib
import shutil
import stat
import tarfile
import tempfile
import zipfile
from pathlib import Path

from setup_models import download


RUNTIMES = {
    "aarch64": "268742d897c489ab565f7d6d00079ddf27cf5960abae4901dfb9abe51a774474",
    "x86_64": "da5273ffab2c8ea9dcade58c3f9fbf9df8cc43c7838b7d1e65b0a00b8c2e4e06",
}
CONTENTS = "PlayStation Real.app/Contents/"
LAUNCH = """#!/bin/sh
set -eu
resources="$(cd "$(dirname "$0")/../Resources" && pwd)"
export TCL_LIBRARY="$resources/python/lib/tcl9.0" TK_LIBRARY="$resources/python/lib/tk9.0"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ -f /etc/ssl/cert.pem ]; then export SSL_CERT_FILE=/etc/ssl/cert.pem; fi
exec "$resources/python/bin/python3.13" "$resources/app/app.py"
"""


def unix_entry(path, kind, mode):
    entry = zipfile.ZipInfo(CONTENTS + path)
    entry.create_system = 3
    entry.compress_type = zipfile.ZIP_DEFLATED
    entry.external_attr = (kind | mode) << 16
    return entry


def build(runtime, output):
    # Archive Utility uses Unix mode bits to restore executable files and symlinks.
    info = {"CFBundleName": "PlayStation™ Real", "CFBundleDisplayName": "PlayStation™ Real",
            "CFBundleIdentifier": "org.openmw.ps3.playstation-real", "CFBundlePackageType": "APPL",
            "CFBundleExecutable": "playstation-real", "CFBundleVersion": "3", "CFBundleShortVersionString": "1.2",
            "NSHighResolutionCapable": True,
            "NSLocalNetworkUsageDescription": "Connect to Morrowind HD on your PlayStation 3."}
    with zipfile.ZipFile(output, "w") as pkg:
        pkg.writestr(unix_entry("Info.plist", stat.S_IFREG, 0o644), plistlib.dumps(info))
        pkg.writestr(unix_entry("MacOS/playstation-real", stat.S_IFREG, 0o755), LAUNCH)
        for name in ("app", "runtime", "bridge", "clients", "engine", "actions", "lifecycle", "voice", "setup_models", "setup_voice"):
            source = Path(__file__).with_name(name + ".py")
            pkg.writestr(unix_entry("Resources/app/" + source.name, stat.S_IFREG, 0o644), source.read_bytes())
        with tarfile.open(runtime, "r|gz") as archive:
            for item in archive:
                path = "Resources/" + item.name
                if item.isfile():
                    with archive.extractfile(item) as src, pkg.open(unix_entry(path, stat.S_IFREG, item.mode), "w") as dst:
                        shutil.copyfileobj(src, dst)
                elif item.issym():
                    pkg.writestr(unix_entry(path, stat.S_IFLNK, 0o777), item.linkname)


if __name__ == "__main__":
    import hashlib
    parser = argparse.ArgumentParser()
    parser.add_argument("arch", choices=RUNTIMES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runtime", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        runtime = args.runtime or Path(tmp) / "python.tar.gz"
        if not args.runtime:
            url = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261201/"
                   f"cpython-3.13.18%2B20261201-{args.arch}-apple-darwin-install_only_stripped.tar.gz")
            download(url, RUNTIMES[args.arch], runtime, print)
        with runtime.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != RUNTIMES[args.arch]:
                raise ValueError("Incorrect Python runtime archive.")
        build(runtime, args.output)
