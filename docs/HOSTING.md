# Hosting

The site has two parts. Netlify serves the frontend. The prediction API is a container
([`ml/Dockerfile`](../ml/Dockerfile)) that needs a host able to run one: [`render.yaml`](../render.yaml)
sets it up on Render, and any other container host works too. The API is read-only, keeps nothing on
disk and needs no database, keys or secrets.

Set it up in this order, before merging, so the deploy preview can be tested with real data.

## 1. Start the API

1. In the [Render dashboard](https://dashboard.render.com), choose **New > Blueprint** and connect this
   repository.
2. Pick the branch `claude/nba-ejection-lab` and apply. Render reads `render.yaml`.
3. When it is live, copy the service address and open `<address>/api/v1/health`. It should show
   `"status":"ok"`.

## 2. Point Netlify at it

1. In the Netlify project, add the environment variable `VITE_API_URL` with the service address, for
   example `https://nba-ejection-lab-api.onrender.com`. Apply it to all deploy contexts. It is not a
   secret: it ends up in the page.
2. Retry the pull request's deploy preview and check that the Players page loads.

## 3. Merge

After merging, change the branch to `main` in the Render service and Blueprint settings, or Render
will keep following the old branch.

`netlify.toml` makes production builds check the API first. If `VITE_API_URL` is missing or the API
does not answer within two minutes, the build stops and the published site stays as it was.

## What to expect from the free plan

- Render's free services [sleep after 15 minutes without traffic](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts)
  and take about a minute to wake. The first visitor waits that long, and
  the site tells them the server is waking up. A paid instance does not sleep.
- The free plan has 512 MB of memory. The container used about 200 MB in a full run through every page,
  and started in 22 seconds when limited to a tenth of a CPU.

## Another host

Build from `ml/` and run the image. It listens on `$PORT` (8000 by default).

```bash
docker build -t ejection-lab ml
```

```bash
docker run --rm -p 8000:8000 -e EJECTION_LAB_CORS_ORIGINS='*' ejection-lab
```

Use `/api/v1/health` as the health check. The process exits at startup if a model, table or report does
not match the manifest. `EJECTION_LAB_CORS_ORIGINS` lists the sites whose pages may call the API;
`*` allows any, which is safe here because everything it returns is public.
