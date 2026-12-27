// Exits with an error unless VITE_API_URL points at a running prediction API.
// Netlify runs this before a production build, so a frontend that cannot load
// data never replaces the live site.
const WAIT_MS = Number(process.env.API_WAIT_MS ?? 120_000); // free hosts can take a minute to wake

const base = process.env.VITE_API_URL?.replace(/\/+$/, '');
const fail = (message) => {
  console.error(`\n${message}\nSee docs/HOSTING.md. The published site has not been changed.\n`);
  process.exit(1);
};

if (!base) fail('VITE_API_URL is not set, so the site would have no data.');
if (!base.startsWith('https://') && !/^http:\/\/localhost\b/.test(base))
  fail(`VITE_API_URL must start with https:// (it is "${base}"). Browsers block the rest.`);

const url = `${base}/api/v1/health`;
const deadline = Date.now() + WAIT_MS;
let last = 'no answer';
do {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(60_000) });
    const body = await response.json().catch(() => null);
    if (response.ok && body?.status === 'ok') {
      console.log(`Prediction API is up at ${base} (version ${body.version}).`);
      process.exit(0);
    }
    last = `status ${response.status}`;
  } catch (error) {
    last = error.cause?.code ?? error.message;
  }
  await new Promise((resolve) => setTimeout(resolve, Math.min(5_000, WAIT_MS)));
} while (Date.now() < deadline);
fail(`No working prediction API at ${url}: ${last}.`);
