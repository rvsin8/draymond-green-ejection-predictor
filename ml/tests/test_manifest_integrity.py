"""Dependency-free tests for manifest integrity checks."""

import json
import tempfile
import unittest
from pathlib import Path

from ejection_lab.manifest_integrity import (
    ArtifactMismatch,
    file_digest,
    required_paths,
    verify_before_loading,
)


class ManifestIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "manifest.json"
        self.targets = ("ejection", "technical", "flagrant", "ejection_rest_of_game")
        self.required = required_paths(self.targets)
        self.expected = {"package_version": "0.1.0", "seasons": [1996, 2025], "seed": 20251015}
        for name in self.required:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name + "\n")
        self.digests = {key: file_digest(self.root / key) for key in self.required}
        self.manifest = self.expected | {"sha256": self.digests.copy()}

    def save(self):
        self.path.write_text(json.dumps(self.manifest))

    def digest_now(self):
        return {key: file_digest(self.root / key) for key in self.required
                if (self.root / key).is_file()}  # fmt: skip

    def verify(self, get_digests=None):
        return verify_before_loading(
            self.path, expected=self.expected, required=self.required,
            actual_digests=get_digests or self.digest_now,
        )  # fmt: skip

    def should_not_hash(self):
        self.fail("invalid manifest must be rejected before reading serving files")

    def test_valid_package(self):
        self.save()
        self.assertEqual(self.verify(), self.manifest)

    def test_metadata_drift_refused_before_hashing(self):
        for key, value in (("seed", 0), ("seasons", [1996, 2026]), ("package_version", "0")):
            self.manifest = self.expected | {"sha256": self.digests.copy(), key: value}
            self.save()
            with self.subTest(key=key), self.assertRaises(ArtifactMismatch):
                self.verify(self.should_not_hash)

    def test_missing_file_and_manifest_entry_still_refused(self):
        for victim in sorted(self.required):
            self.manifest["sha256"] = self.digests.copy()
            del self.manifest["sha256"][victim]
            self.save()
            with self.subTest(victim=victim), self.assertRaises(ArtifactMismatch):
                self.verify(self.should_not_hash)

    def test_changed_or_missing_file_refused(self):
        self.save()
        victim = self.root / "artifacts/tables/player_games.parquet"
        victim.write_text("tampered")
        with self.assertRaisesRegex(ArtifactMismatch, "player_games"):
            self.verify()
        victim.unlink()
        with self.assertRaisesRegex(ArtifactMismatch, "player_games"):
            self.verify()

    def test_duplicate_malformed_and_invalid_json_refused(self):
        for value in ("[]", '{"sha256":{}}', '{"sha256":{"x":"bad"}}',
                      '{"seed":1,"seed":2}', '{"seed": NaN}', "{"):  # fmt: skip
            self.path.write_text(value)
            with self.subTest(value=value), self.assertRaises(ArtifactMismatch):
                self.verify(self.should_not_hash)

    def test_hash_read_error_refused(self):
        def failed():
            raise OSError("missing bytes")

        self.save()
        with self.assertRaisesRegex(ArtifactMismatch, "missing bytes"):
            self.verify(failed)


if __name__ == "__main__":
    unittest.main()
