# Indiana First $5,000 Operation

Status: implementation charter; not a claim that the operation is live.
Owner: Seth Pina
Market scope: Indiana, with county coverage recorded explicitly.
Business model: owner-operated property acquisition, permitted contract assignment,
and resale. ClubSP is internal operating infrastructure, not a SaaS product.

## Outcome

Produce the first $5,000 in collected deal proceeds, measured after direct
transaction costs and agreed partner payouts. Do not count projected fees,
asking-price spreads, unsigned contracts, buyer interest, escrow deposits, or
uncollected receivables as revenue.

Every completed or lost opportunity must retain its source evidence, actual
costs, owner decisions, and final reconciliation.

## Existing foundation recovered

The main application already contains:
- a local property/evidence workspace and SQLite persistence;
- manual assignment/resale underwriting, cash exposure and reconciled ledger;
- buyer records, standing mandates, capacity, capital profiles and matching;
- a candidate intake/review workflow and an owner-facing Revenue Command Center;
- an Allen County, Indiana notice workflow for ACCDC availability, North Campus
  sale notices, and sheriff mortgage-foreclosure notices;
- Allen County GIS parcel identity resolution for sheriff-sale research;
- source provenance, daily request limits, caching and failure records.

The separate `sentra-kernel-gates-20261006` branch contains the Sentra kernel,
workspace-scoped registry, durable bounded raw observations, geographic routing,
and the extended Meta-Sentra lifecycle. It is not the main branch. PR #69 is
still a draft and must not be treated as merged or production-certified.

## First operating slice

### Gate 0 — Reconcile the code and runtime

1. Review PR #67 and PR #69 against the current main branch.
2. Reconcile the one-commit main-branch divergence without overwriting work.
3. Run the complete Python and browser suites on the resulting candidate.
4. Verify the deployed service version, owner authentication, database backup,
   scheduler state and source history.
5. Complete one approved, bounded live-source observation on the actual host.
6. Keep every source in quarantine until its rights, schema, coverage, executor
   and explicit review requirements are satisfied.

A historical test pass or a GitHub runner live check is not a deployment canary.

### Gate 1 — Set the operating mandate

Before any external commitment, record:
- chosen Indiana county/city and property types;
- initial transaction path (assignment, funded acquisition/resale, or both);
- available cash, maximum cash at risk, reserve and per-source spend ceiling;
- minimum acceptable net contribution and maximum concurrent deals;
- who may approve seller contact, offers, contracts, deposits and payments;
- required local real-estate attorney, title/closing and other professional review.

Unknown limits remain unknown and block the dependent action. Do not invent a
buy box, cash balance, buyer, source permission or legal authority.

### Gate 2 — Prove one Indiana source-to-candidate path

Use the existing Allen County workflow as the first technical canary because it
is the current implemented Indiana county path. This does not designate Allen
County as the permanent commercial market.

1. Check the official source and preserve the retrieval time, source URL and digest.
2. Confirm that the notice is current; exclude cancelled and past events.
3. Resolve a unique parcel through official GIS before candidate intake.
4. Keep ambiguous or unavailable identities in research-only status.
5. Review ownership, title, liens, occupancy, condition, repairs, sale terms and
   actual acquisition price independently.
6. Never treat a judgment amount, assessed value or prior sale as an opening bid,
   current value, ARV or profit estimate.

Only a reviewed candidate with a defensible identity advances to the property file.

### Gate 3 — Prove a buyer exit before exposure

1. Record real buyer mandates with geography, property type, price/repair limits,
   strategy, verification date, expiry and evidence reference.
2. Separate interest, criteria fit, funding review, terms agreement and a
   deal-specific reservation.
3. Refresh stale buyer evidence and confirm actual interest in the specific deal.
4. Do not share seller-private information without appropriate permission.
5. Do not count a criteria match as proof of funds or a guaranteed exit.

### Gate 4 — Underwrite and pursue only reviewed opportunities

For each candidate, record current source evidence, independent comparable-sale
evidence where available, repair scope, transaction costs, funding, title and
closing requirements, seller terms, buyer exit, downside and peak cash exposure.

Assignment and acquisition/resale are distinct legal and financial paths.
Use only a structure permitted by current Indiana law and the actual contract
rights. Obtain qualified local legal and closing review before offers, marketing
contract rights, signing or taking deposits.

### Gate 5 — Close and learn

Count the $5,000 target only from collected proceeds after direct costs and
agreed partner payouts. Reconcile unsuccessful deal expenses too. Record:
source -> candidate -> verified property -> seller fit -> underwriting ->
approved rights -> executable buyer/funding -> closing -> received funds ->
net contribution.

## Engineering work queue

1. Reconcile and validate the Sentra branch/PR state; do not merge blindly.
2. Verify the actual deployed Meta-Sentra and kernel runtime, including one
   approved live observation and evidence handoff.
3. Connect the existing Indiana discovery output to the Sentra raw-evidence
   envelope without converting raw observations directly into property facts.
4. Complete and test the reviewed candidate handoff for unique parcel identity.
5. Verify the existing buyer mandate/search-intent -> provider -> candidate
   staging -> reverse-match path with a real, permissioned sample.
6. Add a live-pilot acceptance report that shows source coverage, raw evidence,
   parcel identity, buyer fit, blockers, request cost and next owner action.
7. Only after a real pilot passes, expand to additional Indiana counties and
   source families.

## Explicit non-goals for this first slice

- No SaaS packaging, subscriptions or selling ClubSP as a product.
- No nationwide rollout before Indiana is operational.
- No paid provider calls without credentials, rights, a local spend cap and
  explicit operator approval.
- No automatic seller outreach, offers, bids, signatures, deposits, purchases,
  assignments or payments.
- No fabricated valuation, motivation, buyer demand, title status or profit.
- No expansion based on registry row counts or synthetic tests alone.

## Current blockers / owner inputs

The first county used for a technical canary is Allen County because that is the
existing implemented path. The actual commercial target county, initial strategy,
available cash/risk limits and verified buyer demand still require owner review.
