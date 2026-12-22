# Draymond ejection monitor

This is a React / Vite evidence dashboard, not a live forecast or betting system. The previous mock per-game probabilities and risk charts were removed. **No prediction is made.** The ejection display remains unavailable until an independently validated model exists.

## Run

    npm ci
    npm run dev
    npm test
    npm run build

The app starts empty. It can import an operator-supplied JSON snapshot or retrieve normalized JSON from a public HTTPS endpoint the operator is authorized to use. No data or keys are bundled, no automatic data retrieval occurs, and no source is selected by default. Requests omit credentials and redirects and enforce a 1 MB limit. A feed requiring authentication needs your own licensed backend; never put credentials in frontend code or the URL. Do not automate harvesting restricted sites or bypass CORS, login, security or rate limits.

**Acquiring data:** consult the official [NBA schedule](https://www.nba.com/schedule/warriors) for factual matchup information and the [NBA injury report index](https://www.nba.com/players/injury-report) linked from the league's official site. A manual operator may record factual fields from an authorized source and save in the format below. If automating, use the [NBA developer portal](https://developer.nba.com/get-started) or another licensed API with compatible use rights; the normalized JSON adapter expects authorized data rather than scraping NBA web pages. Respect the [NBA terms](https://www.nba.com/termsofuse). This repository does not supply a license, registered account or commercial rights.

## Snapshot contract

All times are ISO-8601 UTC including Z. Supply **schema: 1**, **kind: observed**, **subject: Draymond Green**, actual team code, source object (provider, public HTTPS url, retrievedAt), coverage object (startAt, endAt), games array ({id, startAt, home, away, status}), and optional reports array ({gameId, status, sourceUrl, reportedAt}). Games must involve the declared team, have unique IDs, and start within the half-open coverage interval. Status is one of scheduled, in_progress, final, postponed, cancelled, unknown, exactly as the source records. Report status is one of available, out, doubtful, questionable, probable, not_yet_submitted, not_listed, unknown. Report must refer to a game included in the snapshot. Do not infer status from silence. Every URL must be public HTTPS with no username, password, query, fragment, or token. All source labels and timestamps are supplied provenance, not cryptographically authenticated.

Select an authorized file/feed and record the UTC retrieval time accurately. Coverage says what the operator actually obtained; do not imply that a missing fixture is proof no game is scheduled. The current-game headline is suppressed if the snapshot is more than six hours old, coverage does not include now, or there is no qualifying recorded game. Report designations expire after one hour. Stale schedule rows may remain visible as historical only. An in-progress game status is just the status at recorded retrieval, not a live score. A fresh "available" or "questionable" designation still cannot establish that someone will actually play.

Unit tests create clearly named test-only snapshots that are rejected by the user-facing adapter. No fake fixture is accepted or loaded automatically by the product. The model does not provide ejection probability, availability probability, betting advice, diagnosis, or guaranteed conduct. Before any predictive research claim, develop a defined target, audited event labels and independent time-aware validation against baselines with calibration and uncertainty. 

Store any authorized snapshots privately under ignored `local-data/`; do not commit third-party data or raw reports without permission. Existing tracked legacy dependencies are unchanged; clean installations should use the lockfile rather than a vendored `node_modules` directory.
