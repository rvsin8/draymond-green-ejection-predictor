"""Fail-closed checking for the frozen serving package, before parsers run."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path


class ArtifactMismatch(RuntimeError):
    """Models, tables and reports on disk were not produced together."""


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def required_paths(targets: tuple[str, ...]) -> set[str]:
    """Files required even if someone removes their manifest entries too."""
    tables = (
        "events", "player_games", "player_seasons", "player_state",
        "players", "team_state", "timelines",
    )  # fmt: skip
    files = {
        "data_manifest.json",
        "reports/data_quality.json",
        *(f"artifacts/tables/{table}.parquet" for table in tables),
    }
    for target in targets:
        files.update(
            {
                f"artifacts/models/{target}.json",
                f"reports/metrics/{target}.json",
                f"reports/tuning/{target}.json",
            }
        )
    return files


def verify_before_loading(
    path: Path,
    *,
    expected: dict,
    required: set[str],
    actual_digests: Callable[[], dict[str, str]],
) -> dict:
    """Refuse bad metadata, missing paths or mismatched bytes before model loading.

    Digests detect integrity drift relative to the provided manifest, not author
    authenticity. The frozen source revision is the provenance anchor.
    """
    try:
        manifest = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise ArtifactMismatch(f"cannot read artifact manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ArtifactMismatch("artifact manifest must be an object")
    digests = manifest.get("sha256")
    if not isinstance(digests, dict) or any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
        for value in digests.values()
    ):
        raise ArtifactMismatch("artifact manifest contains invalid SHA-256 records")
    problems = [key for key, value in expected.items() if manifest.get(key) != value]
    problems += sorted(required - digests.keys())
    if problems:
        raise ArtifactMismatch("artifacts do not match their manifest: " + "; ".join(problems))
    try:
        actual = actual_digests()
    except OSError as exc:
        raise ArtifactMismatch(f"cannot hash required serving artifact: {exc}") from exc
    problems = sorted(key for key in actual.keys() | digests.keys()
                      if actual.get(key) != digests.get(key))  # fmt: skip
    if problems:
        raise ArtifactMismatch("artifacts do not match their manifest: " + "; ".join(problems))
    return manifest
