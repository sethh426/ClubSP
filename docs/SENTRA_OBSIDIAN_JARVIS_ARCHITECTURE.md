# Sentra + Obsidian + Jarvis — implementation architecture

**Status:** implementation contract, version 1.0  
**Product:** buyer-first Indiana real-estate opportunity intelligence  
**Initial commercial target:** $5,000/month recurring revenue  
**Repository baseline:** `sentra-kernel-gates-20261006`, PR #69 (draft)

## 1. Product rule

Sentra is not a lead-list generator. It finds **currently actionable opportunities that match real buyer demand**, proves why each candidate qualifies, and gives a customer an evidence-linked decision package.

A record is not an opportunity merely because it is delinquent, vacant, distressed, inherited, or present in a public database. Those are research signals. A candidate enters the customer-facing opportunity queue only when there is evidence of a current sale path.

### Availability gate (hard exclusion)

A candidate must have all of the following before it can be labelled `available`:

1. A resolved property/parcel identity, or an explicit unresolved-identity warning that prevents sale-ready status.
2. A primary source that explicitly shows an active listing, active auction, current public sale offering, or documented seller-authorized availability.
3. A source observation timestamp and a freshness limit appropriate to the sale mechanism.
4. The current status and sale window/terms, when the source provides them.
5. No newer evidence that it is sold, cancelled, withdrawn, postponed, redeemed, or otherwise unavailable.
6. A source URL and immutable evidence reference that a reviewer/customer can inspect.

Unknown status is **unknown**, never available. A distress signal without an explicit sale path is excluded from the actionable queue. If a source reports no inventory, the system records that result and stops spending acquisition/research budget on that source until its next due check or a new demand signal.

## 2. System-of-record boundaries

| Layer | Responsibility | Authority |
| --- | --- | --- |
| Sentra kernel + SQLite | Source registry, approvals, acquisition reservations, observations, normalized entities, evidence, mandates, matches, audit history | Canonical operational record |
| Evidence store | Immutable raw payload/document references, hashes, source URL, observed/published/effective times, rights and review references | Canonical provenance |
| Obsidian vault | Human-readable, navigable projection of approved sources, evidence, entities, relationships, mandates and opportunity dossiers | Read-only projection; never the system of record |
| Jarvis coordinator | Plans bounded research jobs, selects approved tools, assigns specialist tasks, checks evidence completeness | Orchestration only |
| Specialist Jarvis agents | Research, identity resolution, availability verification, buyer matching, report preparation | Least-privilege workers; no independent activation or external commitment |
| Sentra customer interface | Search, opportunity queue, evidence review, mandate management, reports, alerts and billing | Customer-facing product |

**Important:** Obsidian is not the database and must not become a second writable source of truth. Sentra writes versioned Markdown/JSON projections into a vault. Changes made manually in Obsidian are notes for review; they do not silently mutate property facts, source approvals, buyer mandates or customer-facing status.

## 3. Knowledge graph contract

Every graph node has a stable internal ID, entity type, jurisdiction, created/updated timestamps and provenance links where applicable.

### Node types

- `Jurisdiction`: state, county, municipality and source-specific coverage.
- `Source`: source identity, owner/publisher, URL, rights review, schema contract, cost ceiling, freshness target and lifecycle state.
- `Observation`: one bounded source acquisition, with request key, source revision, observed time, result status and raw artifact hash.
- `Property` / `Parcel`: separate identities; parcel splits/merges and ambiguous addresses remain explicit.
- `Party`: owner-of-record, agency, seller representative, buyer or organization; role and confidence are time-bound.
- `SaleEvent`: listing, auction, tax sale, sheriff sale, land-bank offering or other sale mechanism, with dates, terms and status history.
- `BuyerMandate`: customer/buyer criteria, market, property types, price/repair limits, required conditions and hard exclusions.
- `Opportunity`: a property + current sale path + evidence set + mandate match; not a raw lead.
- `Evidence`: immutable source artifact/document/page/record reference and hash.
- `Review`: human decision, reviewer, timestamp, decision and rationale.

### Relationship types

`IN_JURISDICTION`, `PUBLISHED_BY`, `OBSERVED_IN`, `IDENTIFIES`, `ASSERTS`, `CONTRADICTS`, `SUPERSEDES`, `HAS_SALE_EVENT`, `AVAILABLE_THROUGH`, `MATCHES_MANDATE`, `REJECTED_FOR`, `SUPPORTED_BY`, `REVIEWED_BY`.

Relationships are dated and provenance-linked. Conflicting sources are retained as competing claims; they are not silently collapsed into one fact. A graph edge is not proof unless its supporting evidence and review state are present.

## 4. Data flow

1. **Mandate intake:** capture real buyer requirements and exclusions before expanding source coverage.
2. **Demand compiler:** convert mandates into structured, jurisdiction-bounded search intents.
3. **Source routing:** route only to approved Sentras whose declared capability, market, rights, cost and freshness fit the intent.
4. **Meta-Sentra discovery:** discover candidate sources; quarantine, probe schema, propose and require explicit owner approval before activation.
5. **Bounded acquisition:** reserve budget/idempotency key before fetch; retain immutable raw evidence and source timestamps.
6. **Normalization:** map source rows/documents into versioned typed entities without discarding the raw artifact.
7. **Identity resolution:** link parcel/property/event only when jurisdiction-aware identifiers support it; unresolved conflicts remain unresolved.
8. **Availability verification:** apply the hard gate above, including newer cancellation/sold/withdrawn evidence.
9. **Buyer matching:** apply hard exclusions first, then rank explainable matches. Unknown fields are not treated as passes.
10. **Dossier production:** compile source links, evidence excerpts, timeline, terms, conflicts, match explanation and open diligence items.
11. **Human review:** approve, reject, or request more evidence. No automated offer, contract, seller contact or buyer commitment.
12. **Obsidian projection:** publish reviewed source/entity/opportunity notes and graph links; include export revision and provenance.
13. **Customer delivery:** show only opportunities whose status and evidence satisfy the customer's configured threshold.

## 5. Jarvis worker design

The five named workers are logical roles. They may initially be implemented as sequential Python services/functions, not five continuously running paid LLM agents. Model calls are added only where they outperform deterministic parsing or rules.

| Worker | Inputs | Output | Forbidden authority |
| --- | --- | --- | --- |
| Jarvis Researcher | Demand intent, approved source registry | Candidate source/record references and bounded research plan | Cannot activate sources or expand jurisdiction |
| Jarvis Investigator | Raw evidence, source contracts, prior observations | Availability/status findings, contradictions, evidence gaps | Cannot label unknown as available |
| Jarvis Knowledge Architect | Typed entities and reviewed evidence | Proposed entity links, graph projection, conflict set | Cannot overwrite facts or resolve uncertain identity automatically |
| Jarvis Buyer Matcher | Active buyer mandates and verified opportunity records | Explainable match score + hard-exclusion reasons | Cannot weaken mandate exclusions |
| Jarvis Product Creator | Reviewed dossier + customer template | Customer-ready report/alert with citations and freshness | Cannot invent facts, send messages, or publish unreviewed claims |

**Coordinator policy:** each task has a bounded input schema, allowed tool list, jurisdiction, maximum requests/cost, deadline, idempotency key and required evidence outputs. Tool calls are logged. Agents return structured proposals, not arbitrary SQL or unrestricted shell/browser commands. Any source activation, paid acquisition, outbound contact, offer, contract, payment or status promotion requiring human authority remains behind explicit approval.

## 6. Obsidian vault layout

```text
Sentra-Vault/
  00 - Sentra Home.md
  01 - Markets/
    Indiana.md
    Allen County.md
    Marion County.md
  02 - Sources/
    <sentra-id>.md
  03 - Observations/
    <observation-id>.md
  04 - Properties/
    <property-id>.md
  05 - Parcels/
    <parcel-id>.md
  06 - Parties/
    <party-id>.md
  07 - Sale Events/
    <sale-event-id>.md
  08 - Buyer Mandates/
    <mandate-id>.md
  09 - Opportunities/
    <opportunity-id>.md
  10 - Evidence/
    <evidence-id>.md
  90 - Reviews/
    <review-id>.md
  _system/
    export-manifest.json
```

Frontmatter includes stable ID, type, jurisdiction, status, observed/updated timestamps, freshness, source/evidence references and registry revision. Notes link to related IDs using Obsidian wikilinks. Export is deterministic and idempotent. Removed/rejected records are marked withdrawn/superseded rather than silently erased. The initial implementation exports source registry state only; entity and opportunity projections follow after normalized evidence contracts pass.

## 7. Indiana pilot and source strategy

- **Allen County:** technical validation market because existing work includes ACCDC availability, North Campus sale notice, sheriff-sale source and iMap parcel evidence. These are different source types and must not be conflated. ACCDC previously returned no available inventory; that is a negative availability result, not a lead.
- **Marion County:** parallel demand/source discovery track to test whether a larger market produces more qualified buyer-aligned opportunities. It is not declared covered until county-specific sources pass review and canaries.
- Expand only when there is buyer demand and a source can prove an actionable sale path. Statewide catalog discovery is allowed; statewide coverage claims are not.

Priority source families: active public offerings and auctions; sheriff/tax sale calendars and parcel documents; land-bank/surplus inventories; official assessor/GIS and recorder records for identity/cross-check; permits/code/vacancy only as supporting signals. A signal-only source cannot create an actionable opportunity by itself.

## 8. Commercial model and $5,000 MRR target

The initial offer is a recurring, evidence-backed opportunity intelligence service, not a generic vault download. Pricing is a hypothesis to validate with actual buyers.

Illustrative paths to $5,000 MRR:
- 50 customers at $100/month, or
- 25 customers at $200/month.

Do not optimize for subscriber count before proving that buyers repeatedly receive useful, current opportunities. First paid pilot criteria: a defined buyer mandate, a verified opportunity dossier, customer confirmation that it meets their criteria, and a renewal/use signal. Track qualified opportunities delivered, evidence freshness, false-availability rate, buyer acceptance, time-to-dossier, source cost and renewal—not raw source count.

## 9. Delivery milestones and exit tests

| Milestone | Implementation | Exit evidence required |
| --- | --- | --- |
| M0 — Baseline recovery | Preserve PR #69 kernel; confirm test/CI state and current deployment target | Branch/PR refs, CI run, deployed version and owner API health recorded |
| M1 — Obsidian source projection | Deterministic, safe, read-only vault exporter for canonical Sentra catalog snapshots | Unit tests for stable paths, escaping, repeat export, malformed IDs, no secret/raw-payload leakage; export manifest includes registry revision |
| M2 — Real source canary | One explicitly approved Indiana source on the actual host | Live request, raw hash, schema fingerprint, rights review ref, cost/request reservation, health result and restart replay |
| M3 — Normalized evidence | Versioned source-neutral record envelope + immutable artifact reference | Contract tests for identity, timestamps, corrections, duplicates, missing fields and conflicts |
| M4 — Availability verifier | Sale-event state machine and freshness/cancellation checks | Tests prove delinquency alone never qualifies; stale, cancelled, sold, postponed and unknown statuses are excluded |
| M5 — Buyer mandate matching | Structured mandates, hard exclusions, explainable scoring | Synthetic plus owner-reviewed real mandate/candidate test; unknowns do not pass hard requirements |
| M6 — Jarvis coordinator | Deterministic orchestration and five least-privilege worker contracts | Replayable run trace, per-worker inputs/outputs, request/cost limits, no unauthorized side effects |
| M7 — Customer dossier | Evidence-linked report and customer delivery | Customer can independently inspect source and confirm current sale path |
| M8 — Paid recurring pilot | Subscription/renewal, feedback and customer support loop | First paying customer, successful recurring charge, delivered value and explicit renewal evidence |
| M9 — Scale gate | Add sources/markets based on measured demand | 10 → 25 → 50 → 75 → 100 reviewed sources, each with canary and owner approval |

No milestone is complete because a document or synthetic test exists. Local tests, CI, host canary and customer validation are separate evidence classes. Do not advance to the next milestone while the current exit criteria fail.

## 10. Immediate engineering order

1. Keep PR #69 draft until its existing deployment and approved-source canary gates are satisfied.
2. Add the M1 deterministic Obsidian source-catalog projection and tests.
3. Expose a read-only, owner-authenticated export endpoint/CLI that calls the canonical catalog state; do not add an Obsidian write-back path.
4. Select one source with a current sale inventory and an approved zero-cost adapter for M2. If no current inventory exists, record a no-inventory result and stop rather than manufacturing leads.
5. Only after M2, build normalized evidence and the availability state machine.


### M1 integration usage

The application integration is implemented in `app/sentra_vault.py`:

- CLI: `python -m app.sentra_vault --db data/clubsp.sqlite3 --vault "/absolute/path/to/Sentra-Vault"`
- Or configure `SENTRA_OBSIDIAN_VAULT=/absolute/path/to/Sentra-Vault` and run `python -m app.sentra_vault --db data/clubsp.sqlite3`.
- Authenticated application endpoint: `POST /api/sentras/obsidian/export` with an empty JSON object (`{}`) and the normal owner session plus same-origin request headers. The server reads the destination only from `SENTRA_OBSIDIAN_VAULT`; clients cannot supply or override a filesystem path.
- Export reads the canonical `Application.sentra_catalog_state` in pages. It rejects a registry revision change during pagination rather than publishing a mixed snapshot.
- Export writes only generated projection files and the manifest; it never deletes unrelated vault notes and offers no Obsidian-to-Sentra write-back.

M1 verification covers endpoint authentication/origin behavior, configured-path enforcement, source catalog paging/revision consistency, deterministic rendering and preservation of unrelated notes. The destination path must be configured on the machine running the application; a successful CI test does not prove the user's actual Obsidian vault has been connected.
