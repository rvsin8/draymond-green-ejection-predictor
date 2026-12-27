# NBA Ejection Lab: frontend

React 18, TypeScript, Vite and Tailwind. It reads everything from the API in [`../ml`](../ml/README.md),
so start that first (see the [root README](../README.md)).

This started as a fun frontend project I built to get back into React and refresh my fundamentals
(state, props, reusable components, layout and data visualization). The original Draymond Green
prototype, with its made-up probabilities, is still here under **Prototype (mock)**.
I'm a huge NY Knicks fan, so there's a little personality in there. Warriors fans, you've lived the
good life. This is just for fun.

## Commands

```bash
npm ci
```

```bash
npm run dev
```

The dev server proxies `/api` to `http://localhost:8000`. Set `EJECTION_LAB_API` to point it elsewhere.
A production build calls the API on its own address unless `VITE_API_URL` names another; see
[hosting](../docs/HOSTING.md).

```bash
npm run typecheck
```

```bash
npm test
```

```bash
npm run build
```

## Layout

- `src/app/pages/`: Player, Compare, Backtest, Data and Scenario pages
- `src/app/components/`: shared panels, player search and charts
- `src/app/api/`: typed API client
- `src/app/demo/`: the original prototype and all mock data. Nothing outside this folder and the
  mock-labelled components it uses may show invented numbers
- `src/test/`: tests, with fixtures that are not used by the app
