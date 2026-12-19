# PORT Control Tower — private owner dashboard integration

## Scope and current implementation

PORT is the public brand at nationwideport.com. ClubSP/Sentra remains the private
operational engine. Do **not** merge database rows from a demo site into production
without verifying provenance. The current React/Vite PORT site is statically
deployed by GitHub Actions to nginx and **cannot enforce server authentication
by itself**.

This branch adds an authenticated, read-only `GET /api/port/overview` route to
the existing ClubSP Python service. It uses existing durable workspace,
funding, Relationship Desk and Gmail status methods. Its zero-state response
stays zero: no fabricated leads, profits, property data or send history.
This is **not** an active production integration with nationwideport.com.

## Architecture: maintain a hard public/private boundary

- Public: `https://nationwideport.com/` — landing pages, opt-in landowner and
  builder inquiry forms after their backend is deployed and secured.
- Owner: private access to PORT Control Tower via VPN-only
  `https://admin.nationwideport.com/` (or private VPN hostname).
  A guessed/unlisted URL is **not** a security control.
- nginx terminates HTTPS; authenticated app service stays on `127.0.0.1`
  and is reachable only through private ingress.
- ClubSP/Python is the initial source of truth for contacts, reviewed
  relationships, property evidence, deal stages, underwriting, ledger and
  the Gmail relationship send queue.
- The separate `land-wholesaling-platform` repo is a feature reference,
  **not** a trusted live production dataset. Audit its database and sample
  content before migrating anything. Do not present its dashboard numbers
  as actual transactions.
- Database remains off the public Vite build. Never bundle owner records,
  credentials, Google tokens, passkey secrets, or API keys into `dist/`.

## Authentication requirements (not yet implemented)

The existing ClubSP single-owner password/secret gate is an interim control;
it does **not** implement Face ID. Before Internet-exposed remote admin access:

1. Enroll **one owner account** after an out-of-band owner verification.
2. Support a WebAuthn passkey with `userVerification: required`, correct
   RP ID and origin binding. An iPhone may use Face ID, but the server
   verifies a cryptographic assertion, **not** the face image. It cannot
   guarantee that the phone used Face ID rather than its authorized device
   PIN/passcode. Never store facial templates.
3. Require the owner password **and** a registered passkey for privileged
   access when feasible; secure, rate-limited recovery needs a separate
   audited process. Do not enable an unprotected password-only fallback
   for private data.
4. Persist credential public keys, counter/backup flags, and an owner-only
   enrollment audit trail. Sessions must be HttpOnly, Secure, SameSite=Strict,
   short-lived, revocable, and rotated after login.
5. Rate-limit login, enforce CSRF/origin controls, security headers,
   event auditing, HTTPS, VPN ingress, backup encryption and restore tests.
6. Test cross-origin Gmail OAuth callbacks independently before deployment.

Never enable a UI toggle claiming Face ID protection until the server
actually verifies passkey challenges and rejects unauthorized requests.

## Real evidence, not dashboard fiction

All imported opportunities use `source_url`, `provider`, `retrieved_at`,
`source_as_of`, `jurisdiction`, `license_or_use_basis`, `review_status`
and raw evidence hashes. Distinguish observed public records, research
hypotheses, verified owner identity, actual buyer interest, confirmed funds,
signed contracts, title-reviewed status and **closed/settled** proceeds.
No default example data, fake confidence percentages or manually seeded
'revenue' may appear in real dashboards. Unknown fields render `Unknown`.

Start with permitted county GIS/assessor/recorder and municipal permit sources,
then expand jurisdiction by jurisdiction. Refresh on schedule only after the
provider's use rights, rate limits, failure handling and budget are documented.
Do not assert nationwide live sourcing based on one county adapter.

## Relationship and contact book

One deduplicated contact identity should support several roles:
`landowner`, `builder`, `investor`, `agent`, `title_partner`.
Track preferred market, business/company, linked parcel, legal entity,
contact channels, origin, verification date, outreach eligibility evidence,
individual/channel suppressions, email thread IDs, activity timeline,
last touch and next follow-up. Import and merge with explicit collision
review. The existing Relationship Desk and property contact records
should be reused instead of silently cloning conflicting books.

Build a builder buy-box with geographic areas, zoning, acreage, utility
requirements, price, financing status, typical close days, confirmed-at,
and source. Match against parcel evidence with explainable criteria.
Unverified buyers must not be tagged 'cash-ready'.

## Gmail outreach — nationwideport@gmail.com

The ClubSP code already has Gmail OAuth, manual inbox previews, reviewed
drafts and a once-per-approved-draft send path. Its expected mailbox must
be set to `GOOGLE_MAILBOX_EMAIL=nationwideport@gmail.com` **on the private
server**, only after ownership and Google OAuth are configured. This line
is an example, not evidence of a connected mailbox. Tokens are never
committed to GitHub.

Stages: research candidate -> verify identity/permission/legal eligibility ->
draft grounded personalized message -> human approval -> durable single send
attempt -> record result/message IDs -> inbound reply detection -> follow-up
queue. Stop/wrong-person requests and other suppressions block future sends.
Never silently retry uncertain Gmail sends. A campaign needs applicable
commercial email disclosures, sender identity, a valid opt-out process,
deliverability controls and jurisdiction/provider review. Do not activate
unattended cold-email blasts merely because an address was discovered.

Prefer least-privilege `gmail.send` for outbound and request separate scopes
only if inbox sync is actually necessary. Google's OAuth requirements and
possible verification/security assessment must be evaluated before expanding
mailbox access.

## Delivery gates

1. **Current**: read-only `/api/port/overview` using genuine recorded
   workspace state. Verify tests and sample-free output.
2. Secure owner-only deployment with proven VPN/network restrictions,
   existing secret auth and verified backups; keep public entry absent.
3. Add and test WebAuthn passkey enrollment, login, enforcement and recovery.
4. Integrate one canonical contacts/deals database with owner/builder links;
   migrate older repos only after provenance and integrity checks.
5. Connect and verify real source adapters per market; expose fetch times,
   errors, coverage, and stale flags.
6. Authorize `nationwideport@gmail.com` with Google OAuth; test single
   manually approved sends, replies, suppressions and ambiguous delivery.
7. Add controlled, measured scheduled research and review queues. Allow
   any higher-volume outreach only after sender and compliance controls pass.

**Nothing here authorizes automatic outreach, spend, offers, signatures, or
public exposure of ClubSP.** The existing site deploy remains separate.
