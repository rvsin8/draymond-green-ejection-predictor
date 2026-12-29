# Fail-closed serving-package verification

The committed package contains 24 SHA-256 records. Before this change the manifest checker detected mismatching hashes but could still invoke the native LightGBM loader before raising the mismatch; the API loaded Parquet tables even earlier. The header did not check the frozen season range or training seed, and deleting both a required file and its manifest entry could hide that discrepancy from the digest comparison.

The checker now validates JSON structure (including duplicate keys), explicit immutable settings and required path coverage, streams and checks all hashes, then checks the model feature contract. The API performs that verification before loading any serving Parquet bytes. No production model, frozen report, table, source version, or manifest was changed.

```sh
# dependency-free checks from ml/
PYTHONPATH=src python -B -m unittest discover -s tests -p test_manifest_integrity.py
# actual API tests and locked dependencies
uv sync --locked
uv run pytest -q tests/test_api.py tests/test_manifest_integrity.py
```

The dependency-free tests cover invalid JSON structure, altered season/seed/version metadata, omitting required paths (including missing both file and entry), changed bytes, unreadable files, and rejection before artifact parsing. An API test deliberately corrupts a pinned tree and asserts neither the model nor Parquet parser executes. SHA-256 verifies consistency with the manifest and the release revision; it is not a cryptographic signature or protection against a trusted sender replacing both files and hashes.
