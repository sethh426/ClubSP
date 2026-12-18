# Deployment decision: keep the complete ClubSP application together

## Decision

Do not deploy this repository as a Netlify static site. ClubSP is a Python HTTP application, not a static-site project or a Netlify Functions project. Its browser pages are served by `app/server.py`; the same process owns the JSON API, owner-session authentication, Gmail OAuth callback, and SQLite persistence.

The supported first production target is **one persistent Python host** running the complete application behind a private HTTPS/VPN reverse proxy. Keep Netlify connected to GitHub if useful for source control or previews, but do not treat a successful Netlify build as a working ClubSP deployment.

This is intentionally a conservative deployment choice: the current product is a single-owner operating workspace and the existing security model is designed for private access. Splitting the UI and API across origins would require a deliberate security redesign (CORS, cookie domain/SameSite/Secure behavior, CSRF/origin validation, OAuth callback handling, CSP, and trusted-host configuration). A static publish alone would silently produce a broken app.

## What the current repository actually does

- `app/server.py` serves the UI assets and all `/api/*` routes from one Python process.
- The process binds to `127.0.0.1` and rejects requests unless the Host header is the matching localhost address.
- Browser requests use same-origin paths and the Content Security Policy allows `connect-src 'self'`.
- Owner sessions are HttpOnly and SameSite=Strict; production preflight requires owner authentication and an explicit HTTPS Gmail callback.
- SQLite is the system of record. The data directory must be persistent and backed up.
- The existing systemd example deliberately keeps the Python listener private and expects a reverse proxy/VPN boundary.

These controls are not compatible with publishing `app/static` alone to a public Netlify URL.

## Required production topology

```text
Owner's browser
    |
    | VPN / authorized private access + HTTPS
    v
Private reverse proxy (TLS termination, host allowlist)
    |
    | loopback only
    v
ClubSP Python process (app.server)
    |-- UI pages and static assets
    |-- /api/* application routes
    |-- owner authentication and sessions
    |-- Gmail OAuth callback
    |
    +---- persistent, owner-only data volume
             |-- clubsp.sqlite3
             |-- private OAuth/token material
             +-- verified backups
```

Do not expose the Python listener directly to the public internet. Do not place the SQLite database on an ephemeral/container filesystem or a shared public directory.

## Deployment checklist

1. Provision a persistent Linux host with a durable disk. Do not pay for or provision a new host until the owner approves the provider and cost.
2. Clone this repository to `/opt/clubsp`; create a dedicated unprivileged `clubsp` service account.
3. Install Python 3.11+ and the project with `python -m pip install -e .`.
4. Create an owner-only data directory such as `/var/lib/clubsp`; set restrictive ownership and permissions.
5. Create `/opt/clubsp/.env` outside source control. Set `CLUBSP_ENV=production`, a unique high-entropy `CLUBSP_OWNER_SECRET`, and the exact HTTPS Gmail callback only if Gmail is configured. Never commit real secrets.
6. Run the database backup/restore verification procedure before importing live records.
7. Install and adapt `deploy/clubsp.service.example`; run its preflight and confirm `/api/ready` is ready.
8. Configure a private VPN-only HTTPS reverse proxy to the loopback listener. Preserve the Host/Origin behavior required by the app and test owner login, logout, refresh, and Gmail OAuth callback.
9. Test property create/read/update workflows, buyer matching, underwriting, deal stages, ledger entries, reconciliation, and backup/restore against a non-production database.
10. Only then import real operating records. Never treat sample or synthetic fixtures as live leads, buyers, commitments, or revenue.

## What is not fixed by a Netlify GitHub connection

Connecting the GitHub repository to Netlify does not create a Python runtime, persistent SQLite volume, owner-only network boundary, or Gmail OAuth service. A green static-site deployment is not an application health check.

If a separate Netlify frontend is later required, implement it as a distinct, reviewed architecture change. It must include a persistent API host, explicit trusted origins, secure cross-origin session design, CSRF protection, OAuth callback changes, and integration tests. Do not enable permissive CORS or weaken the owner gate to make the page appear to work.

## Release acceptance criteria

A release is not complete because a page renders. It is complete only when:

- the production process passes `python -m app.preflight` against the actual persistent database;
- `/api/ready` returns ready through the private HTTPS route;
- unauthenticated users cannot read or mutate private workspace data;
- a logged-in owner can reload and see persisted records;
- database backup and restore are verified;
- Gmail remains disabled unless its exact OAuth configuration is complete;
- tests run on the proposed deployment commit and failures are resolved or explicitly documented.

## Current status

This document records the deployment correction and safe target architecture. It does not claim that a hosting provider has been selected, a server has been provisioned, Netlify has been reconfigured, or a production deployment has been completed. Those actions require an approved host, domain/DNS access, and deployment credentials.
