"""Fetch the public play-by-play archive at a pinned commit and verify it.

Uses `git` (partial clone) rather than one HTTP request per file so only the
~370 MB that the pipeline needs is transferred. Checksums live in
`data_manifest.json`; a mismatch aborts the build instead of silently training
on different data.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from . import config


def required_files() -> list[str]:
    files = []
    for season in config.SEASONS:
        for phase in ("", "po_"):
            if season <= config.LAST_V2_SEASON:
                files.append(f"nbastats_{phase}{season}")
            if season > config.LAST_V2_SEASON or season in config.V3_CROSSCHECK_SEASONS:
                files.append(f"nbastatsv3_{phase}{season}")
            files.append(f"shotdetail_{phase}{season}")
    return [f"datasets/{name}.tar.xz" for name in files]


def raw_dir() -> Path:
    return config.DATA_DIR / "raw" / "nba_data"


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def fetch(source_dir: Path | None = None) -> Path:
    """Materialise the required archives. `source_dir` reuses an existing clone."""
    if source_dir is not None:
        missing = [f for f in required_files() if not (source_dir / f).exists()]
        if missing:
            raise FileNotFoundError(f"{len(missing)} files missing, e.g. {missing[:3]}")
        return source_dir
    dest = raw_dir()
    if all((dest / f).exists() for f in required_files()):
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        _git("init", "-q", cwd=dest)
        _git("remote", "add", "origin", config.UPSTREAM_REPO, cwd=dest)
    _git(
        "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin",
        config.UPSTREAM_COMMIT, cwd=dest,
    )  # fmt: skip
    _git("checkout", config.UPSTREAM_COMMIT, "--", *required_files(), cwd=dest)
    return dest


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_manifest(root: Path) -> dict:
    return {
        "upstream": {
            "repository": config.UPSTREAM_REPO,
            "commit": config.UPSTREAM_COMMIT,
            "license": config.UPSTREAM_LICENSE,
            "original_source": "stats.nba.com play-by-play (v2/v3) and shot-chart endpoints",
        },
        "files": {
            f: {"sha256": sha256(root / f), "bytes": (root / f).stat().st_size}
            for f in required_files()
        },
    }


def verify_manifest(root: Path) -> None:
    expected = json.loads(config.MANIFEST_PATH.read_text())["files"]
    bad = [
        f
        for f in required_files()
        if f not in expected or sha256(root / f) != expected[f]["sha256"]
    ]
    if bad:
        raise RuntimeError(f"Checksum mismatch for {len(bad)} files, e.g. {bad[:3]}")


def write_manifest(root: Path) -> None:
    config.MANIFEST_PATH.write_text(json.dumps(compute_manifest(root), indent=1) + "\n")
