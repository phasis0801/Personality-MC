"""Publish only a verified, newer release, without replacing an existing asset."""
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = os.environ["GITHUB_REPOSITORY"]
VERSION = json.loads((ROOT / "newsk-release/build.json").read_text())["version"]
TAG = "v" + VERSION
ASSET = ROOT / "dist" / ("NewSK_V" + VERSION + ".zip")

def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()

def releases():
    pages = json.loads(gh("api", "--paginate", "--slurp", "repos/" + REPO + "/releases?per_page=100"))
    return [r for page in pages for r in page]

def numeric(v):
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", v):
        raise ValueError(v)
    return tuple(map(int, v.lstrip("v").split(".")))

def exact_asset(release, digest):
    assets = release.get("assets", [])
    return len(assets) == 1 and assets[0].get("name") == ASSET.name and assets[0].get("state") == "uploaded" and assets[0].get("size") == ASSET.stat().st_size and assets[0].get("digest") == digest

def main():
    if REPO != "phasis0801/Personality-MC":
        raise RuntimeError("Unexpected release destination")
    metadata = json.loads(gh("api", "repos/" + REPO))
    if not metadata.get("private"):
        raise RuntimeError("Refusing to publish to a public repository")
    digest = "sha256:" + hashlib.sha256(ASSET.read_bytes()).hexdigest()
    current = releases()
    # Never publish an older version over a newer release.
    for release in current:
        if release.get("draft") or release.get("prerelease"):
            continue
        for asset in release.get("assets", []):
            match = re.fullmatch(r"NewSK_[vV](\d+\.\d+\.\d+)\.zip", asset.get("name", ""))
            if match and numeric(match.group(1)) > numeric(VERSION):
                raise RuntimeError("A newer NewSK release already exists")
    existing = next((r for r in current if r.get("tag_name") == TAG), None)
    if existing and not existing.get("draft"):
        if exact_asset(existing, digest):
            print("Already published:", existing.get("html_url"))
            return
        raise RuntimeError("Release tag already exists with different contents; increment version")
    if existing is None:
        notes = ROOT / "newsk-src/NewSK_V8" / ("V" + VERSION + "_PATCH.txt")
        args = ["release", "create", TAG, str(ASSET), "--repo", REPO, "--title", "NewSK V" + VERSION, "--draft", "--target", os.environ["GITHUB_SHA"]]
        args.extend(["--notes-file", str(notes)] if notes.exists() else ["--notes", "Verified NewSK update"])
        gh(*args)
    elif not existing.get("assets"):
        gh("release", "upload", TAG, str(ASSET), "--repo", REPO)
    for _ in range(10):
        release = next((r for r in releases() if r.get("tag_name") == TAG), None)
        if release and exact_asset(release, digest):
            break
        time.sleep(3)
    else:
        raise RuntimeError("Asset verification failed; draft remains unpublished")
    gh("release", "edit", TAG, "--repo", REPO, "--draft=false", "--latest")
    latest = json.loads(gh("api", "repos/" + REPO + "/releases/latest"))
    if latest.get("tag_name") != TAG or not exact_asset(latest, digest):
        raise RuntimeError("Published release did not become verified latest")
    print("Published:", latest.get("html_url"))

if __name__ == "__main__":
    main()
