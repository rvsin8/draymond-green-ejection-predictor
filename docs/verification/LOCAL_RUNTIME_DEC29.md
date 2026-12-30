# Private local production runtime gate

The exact source main `7ef6fab5a4f47b02a7c9857e891b908160497edf` was cloned into an isolated ARM64 macOS 26.3.1 checkout, with locked Python and Node dependencies. Node 22.23.4, npm 10.9.9, Python 3.12, LightGBM 4.7.0, Chrome 159.0.8154.113 and Playwright Core 1.63.0. The native LightGBM wheel initially could not find libomp. The OpenMP runtime was **not** installed globally; a macOS Tahoe ARM64 Homebrew libomp 23.1.8 bottle was downloaded from the official registry and checked against publisher SHA-256 `211399390bff43a0e62f556f4d08bfea51662340f1474d0afc707d187d09e39f`; only its runtime library was extracted to an isolated temporary directory and passed via DYLD_LIBRARY_PATH. No global dependency or user browser state was changed.

The existing frontend `npm run typecheck` and production `npm run build` succeeded. The real FastAPI startup loaded the exact committed serving artifacts (manifest validation enabled), and the built app was mounted at the same private loopback origin. No mocked backend or new model training was used.

[Machine-readable result](local-runtime-dec29.json): all nine focused checks passed, with zero uncaught browser exceptions. This covered actual root player profile, season selection, historical-only labeling, all four historical target reports, both new film-room SVG byte identities, recorded data coverage, explicit mock prototype segregation, phone-width layout, and an *injected* HTTP503 proving the missing-data state does not pretend to show a prediction. The phone is viewport emulation, not a physical device. This is not validation on a fresh NBA season, not live forecasting or betting, and not an operating hosted site.

## Reproduce

Follow the README's locked dependency and one-port local serving commands. On macOS make a compatible OpenMP runtime accessible to LightGBM according to its platform requirements. Bind the server only to loopback:

```sh
cd draymond-green-ejection-predictor
npm ci --ignore-scripts --no-audit --no-fund
npm run typecheck
npm run build
cd ../ml
uv sync --locked
EJECTION_LAB_STATIC=../draymond-green-ejection-predictor/dist uv run uvicorn ejection_lab.api:app --host 127.0.0.1 --port 19487
```

In a separate terminal, install Playwright Core 1.63.0 in an isolated temporary directory if it is not already available; point the harness at that module and an existing local Chromium/Chrome binary:

```sh
cd draymond-green-ejection-predictor
EJECTION_LAB_TEST_URL=http://127.0.0.1:19487 \
CHROME_PATH=/path/to/local/chrome \
PLAYWRIGHT_CORE_PATH=/path/to/playwright-core \
EJECTION_LAB_QA_OUTPUT=/tmp/ejection-lab-local-qa \
node scripts/verify-local-browser.cjs
```

The runner restricts requests to the loopback origin, refuses nonlocal targets, and saves private screenshots and the aggregate JSON report. Stop the test server afterwards. No paid hosting, deployment, or site activation is involved.
