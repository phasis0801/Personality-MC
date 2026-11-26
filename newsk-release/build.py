"""Build and test the committed NewSK source snapshot before release."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "newsk-src" / "NewSK_V8"
CONFIG = ROOT / "newsk-release" / "build.json"
OUT = ROOT / "dist"

def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    version = config["version"]
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version):
        raise RuntimeError("Invalid release version")
    declared = (SOURCE / "newsk/__init__.py").read_text(encoding="utf-8")
    if not re.fullmatch(r'\s*__version__\s*=\s*[\x27\x22]' + re.escape(version) + r'[\x27\x22]\s*', declared):
        raise RuntimeError("Source and requested version differ")
    sys.path.insert(0, str(SOURCE))
    from newsk.updater import safe_name, stage_archive
    # Only tracked, permitted package files; never copy local settings or credentials.
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "newsk-src/NewSK_V8"], cwd=ROOT).decode("utf-8").split("\0")
    files = {}
    for tracked in filter(None, paths):
        path = ROOT / tracked
        rel = path.relative_to(SOURCE).as_posix()
        if rel == "SHA256SUMS.txt":
            continue
        safe_name(rel)
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("Unexpected tracked file: " + rel)
        files[rel] = path.read_bytes()
    if not files:
        raise RuntimeError("No source files")
    sums = "".join(hashlib.sha256(data).hexdigest() + "  " + name + "\n" for name, data in sorted(files.items()))
    OUT.mkdir(exist_ok=True)
    archive = OUT / ("NewSK_V" + version + ".zip")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in sorted(files.items()):
            z.writestr(zipfile.ZipInfo("NewSK_V8/" + name, (2020, 1, 1, 0, 0, 0)), data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        z.writestr(zipfile.ZipInfo("NewSK_V8/SHA256SUMS.txt", (2020, 1, 1, 0, 0, 0)), sums, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        stage_archive(archive, stage, version)
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(stage / "requirements.txt")], check=True)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=stage, env=env, check=True)
    print("Verified:", archive.name, hashlib.sha256(archive.read_bytes()).hexdigest())

if __name__ == "__main__":
    main()
