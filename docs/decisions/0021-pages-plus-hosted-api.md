# 0021: The static apps stay on GitHub Pages; the API is hosted separately

Decided by the owner, 2026-11-30 (#168).

## Decision

- **Atlas, Pathfinder and Cards** stay static on GitHub Pages, deployed by
  `pages.yml` as now.
- **The backend and the R service** run on a separate host. The Workbench,
  with Casebook, calls the backend cross-origin: `VITE_API_BASE` is set when
  the Pages site is built, and the backend's `ATLAS_CORS_ORIGINS` allows only
  the Pages origin.
- **The host is not chosen yet.** Choosing it, and deploying, is #183.

## Why

- **The static apps don't depend on the server.** If the API is down or
  slow, the map, the questions and the cards still work, as decision 0006
  intended.
- **Only two containers need hosting.** The frontend keeps its free, already
  working Pages deployment, tied to releases.

The other option was to serve everything from the Docker Compose stack on
one host. That needs no cross-origin set-up, but every page would then
depend on the server.

## Consequences

- The Compose stack stays the way to run everything locally. Its nginx is
  not the public front door for the static apps.
- Whatever fronts the API must cap the request body, as the Compose
  stack's nginx does (3 MB). FastAPI parses a multipart upload before the
  handler's own 2 MB check (#171).
- The R service must not be reachable from the internet. Only the backend
  calls it.
- Uploaded data is kept only for the duration of a run (decision 0006).
- When the API can't be reached, the Workbench has to say so clearly.
- A browser on the Pages site sends a CORS preflight before each JSON
  `POST`, which adds one round trip.
