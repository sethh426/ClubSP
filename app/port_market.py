"""Private PORT market desk. Every price is tied to a recorded conversation.

A saved observation is owner-reviewed evidence, not an independently verified
offer, appraisal, proof of funding, or authorization to transact.
"""
from datetime import date, datetime, timedelta, timezone
from .operations import business_today
from decimal import Decimal, InvalidOperation
import json
from statistics import median
from urllib.parse import urlsplit
from .schema import assert_component_compatible, ensure_component
from uuid import UUID, uuid4

LAND_TYPES = {"land", "vacant_land", "lot", "lots", "vacant_lot", "residential_land"}
PRICE_KINDS = {"buyer_indication", "written_offer", "withdrawn"}
GROUPS = {"builder", "land_buyer"}


def market_name(city, state):
    return ", ".join(str(x).strip() for x in (city, state) if str(x).strip())


def market_key(value):
    return " ".join(value.casefold().replace(",", " ").split())


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def fresh_mandate(mandate, now):
    verified = timestamp(mandate.get("verified_at"))
    expires = timestamp(mandate.get("expires_at"))
    return bool(mandate.get("status") == "active" and verified and expires
                and verified <= now <= expires
                and now - verified <= timedelta(days=90)
                and mandate.get("evidence_reference")
                and LAND_TYPES.intersection(
                    str(x).casefold().replace(" ", "_") for x in mandate.get("property_types", [])))


def amount_cents(value):
    try:
        if isinstance(value, bool):
            raise ValueError()
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0 or number > Decimal("1000000000"):
            raise ValueError()
        cents = number * 100
        if cents != cents.to_integral_value():
            raise ValueError()
        return int(cents)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Enter a positive USD total with at most two decimal places") from None


def required_id(data, key):
    try:
        return str(UUID(str(data.get(key))))
    except (ValueError, TypeError):
        raise ValueError(f"{key} must be a UUID") from None


def required_text(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{key} must contain 1 to {limit} characters")
    return value.strip()


class PortMarketBook:
    def __init__(self, database):
        self.database = database
        with database.session(write=True) as (connection, _):
            assert_component_compatible(connection, "port_market")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS port_price_observations (
                    id TEXT PRIMARY KEY,
                    request_key TEXT NOT NULL UNIQUE,
                    property_id TEXT NOT NULL REFERENCES properties(id),
                    relationship_id TEXT NOT NULL REFERENCES relationships(id),
                    event_id TEXT NOT NULL REFERENCES relationship_interactions(id),
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(property_id, relationship_id, event_id)
                )
            """)
            ensure_component(connection, "port_market")

    def record(self, data):
        key, property_id, rid, eid = (
            required_id(data, field) for field in
            ("request_key", "property_id", "relationship_id", "event_id")
        )
        kind, group = data.get("kind"), data.get("group")
        if kind not in PRICE_KINDS or group not in GROUPS:
            raise ValueError("Select an evidence type and buyer group")
        if data.get("owner_confirmed_exact_price") is not True:
            raise ValueError("Confirm that the source explicitly identifies this parcel and price or withdrawal")
        source_note = required_text(data, "source_note", 1500)
        cents = None if kind == "withdrawn" else amount_cents(data.get("amount"))
        with self.database.session(write=True) as (connection, _):
            prop = connection.execute("SELECT * FROM properties WHERE id=?", (property_id,)).fetchone()
            profile = connection.execute(
                "SELECT payload FROM relationship_profiles WHERE relationship_id=? ORDER BY rowid DESC LIMIT 1", (rid,)
            ).fetchone()
            event = connection.execute(
                "SELECT * FROM relationship_interactions WHERE relationship_id=? AND id=?", (rid, eid)
            ).fetchone()
            if not prop or not profile or not event:
                raise LookupError("Property, relationship or incoming conversation not found")
            profile = json.loads(profile["payload"])
            event_data = json.loads(event["payload"])
            if profile["kind"] != "investor":
                raise ValueError("Price evidence requires a recorded buyer/investor relationship")
            if (event_data.get("direction") != "incoming" or not event_data.get("evidence_reference")
                    or event_data.get("outcome") not in ({"general", "interested", "not_interested"}
                                                       if kind == "withdrawn" else {"general", "interested"})):
                raise ValueError("Use an incoming buyer conversation with source evidence")
            observed = date.fromisoformat(event_data["occurred_on"])
            if observed > datetime.now(timezone.utc).date():
                raise ValueError("The source conversation cannot be in the future")
            payload = {
                "kind": kind, "group": group, "amount_cents": cents,
                "source_note": source_note, "evidence_reference": event_data["evidence_reference"],
                "observed_on": observed.isoformat(),
            }
            encoded = json.dumps(payload, sort_keys=True)
            prior = connection.execute(
                "SELECT * FROM port_price_observations WHERE request_key=?", (key,)
            ).fetchone()
            if prior:
                if (prior["property_id"], prior["relationship_id"], prior["event_id"], prior["payload"]) != (property_id, rid, eid, encoded):
                    raise ValueError("Request already recorded with different evidence")
                return self.decode(prior)
            if connection.execute(
                "SELECT 1 FROM port_price_observations WHERE property_id=? AND relationship_id=? AND event_id=?",
                (property_id, rid, eid)
            ).fetchone():
                raise ValueError("This conversation already has an observation for this property")
            pk = str(uuid4())
            connection.execute(
                "INSERT INTO port_price_observations VALUES(?,?,?,?,?,?,?)",
                (pk, key, property_id, rid, eid, encoded, datetime.now(timezone.utc).isoformat()),
            )
            return self.decode(connection.execute("SELECT * FROM port_price_observations WHERE id=?", (pk,)).fetchone())

    @staticmethod
    def decode(row):
        value = dict(row)
        value.update(json.loads(value.pop("payload")))
        return value

    def observations(self):
        with self.database.session() as (connection, _):
            return [self.decode(row) for row in connection.execute(
                "SELECT * FROM port_price_observations ORDER BY rowid DESC"
            )]


def market_state(workspace, relationship_state, observations, *, now=None):
    now = now or datetime.now(timezone.utc)
    properties = {p["id"]: p for p in workspace.get("properties", [])}
    relationships = {r["id"]: r for r in relationship_state.get("relationships", [])}
    markets = {}
    def get_market(name):
        key = market_key(name)
        return markets.setdefault(key, {"name": name, "budgets": [], "prices": []})

    # Only owner-qualified incoming buyer criteria, rather than imported defaults.
    for rid, r in relationships.items():
        q = r.get("qualification") or {}
        m = q.get("mandate") or {}
        if r.get("blocked") or r.get("paused") or not fresh_mandate(m, now):
            continue
        if not q.get("owner_confirmed_criteria") or not q.get("source_event_id"):
            continue
        event = next((e for e in r.get("interactions", []) if e["id"] == q["source_event_id"]), None)
        if not event or event.get("direction") != "incoming" or not event.get("evidence_reference"):
            continue
        try:
            cents = amount_cents(m.get("max_total_price"))
        except ValueError:
            continue
        for name in set(m.get("markets") or []):
            entry = get_market(name)
            if any(b["relationship_id"] == rid for b in entry["budgets"]):
                continue
            entry["budgets"].append({
                "relationship_id": rid, "buyer": r["profile"]["company"] or r["profile"]["name"],
                "amount_usd": cents / 100, "evidence_reference": event["evidence_reference"],
                "verified_at": m["verified_at"], "expires_at": m["expires_at"],
            })
    # The newest source date wins, not the data entry date. A withdrawal supersedes a price.
    observations = sorted(observations, key=lambda o: (o["observed_on"], o["created_at"], o["id"]), reverse=True)
    seen = set()
    for o in observations:
        p, r = properties.get(o["property_id"]), relationships.get(o["relationship_id"])
        if not p or not r:
            continue
        market = get_market(market_name(p["city"], p["state"]))
        key = (o["property_id"], o["relationship_id"])
        if key in seen:
            continue
        seen.add(key)
        observed = date.fromisoformat(o["observed_on"])
        if (r.get("blocked") or r.get("paused") or o["kind"] == "withdrawn"
                or not timedelta(0) <= now.date() - observed <= timedelta(days=90)):
            continue
        market["prices"].append({
            **o, "amount_usd": o["amount_cents"] / 100,
            "address": p["address"], "buyer": r["profile"]["company"] or r["profile"]["name"],
        })
    for p in properties.values():
        get_market(market_name(p["city"], p["state"]))
    for entry in markets.values():
        entry["price_groups"] = []
        for group in sorted(GROUPS):
            for kind in ("buyer_indication", "written_offer"):
                values = [o["amount_usd"] for o in entry["prices"] if o["kind"] == kind and o["group"] == group]
                entry["price_groups"].append({
                    "group": group, "kind": kind, "count": len(values),
                    "median_usd": median(values) if values else None,
                    "min_usd": min(values) if values else None, "max_usd": max(values) if values else None,
                })
    return {
        "markets": sorted(markets.values(), key=lambda e: e["name"].casefold()),
        "properties": list(properties.values()),
        "buyers": [
            {"id": rid, "name": r["profile"]["name"], "company": r["profile"]["company"],
             "events": [{"id": e["id"], "occurred_on": e["occurred_on"],
                         "evidence_reference": e["evidence_reference"], "outcome": e["outcome"]}
                        for e in r.get("interactions", []) if e.get("direction") == "incoming"
                        and e.get("evidence_reference") and e.get("outcome") in {"general", "interested", "not_interested"}]}
            for rid, r in relationships.items() if r["profile"]["kind"] == "investor"
            and not r.get("blocked") and not r.get("paused")
        ],
        "contact_book": [
            {"name": r["profile"]["name"], "company": r["profile"]["company"],
             "kind": r["profile"]["kind"], "email": r["profile"]["email"],
             "source_reference": r["profile"]["source_reference"], "permission": r["profile"]["permission"],
             "queue_status": r["queue_status"], "follow_up_on": r["follow_up_on"]}
            for r in relationships.values()
        ],
        "observations": observations,
        "semantics": "Owner-reviewed buyer conversations, latest per buyer/property, last 90 days. Not independently verified, binding, or a market valuation.",
    }


def contract_link(value):
    if not isinstance(value, str) or len(value) > 500 or any(c.isspace() for c in value):
        raise ValueError("Provide a secure HTTPS document link")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError("Provide a secure HTTPS document link")
    return value


def reviewed_contract(connection, document_id):
    """Fail closed on superseded, stale, expired or unreviewed legal document."""
    row = connection.execute("SELECT * FROM transaction_documents WHERE id=?", (document_id,)).fetchone()
    if not row:
        raise LookupError("Contract document not found")
    if connection.execute("SELECT 1 FROM transaction_documents WHERE previous_id=?", (document_id,)).fetchone():
        raise ValueError("Contract document has a newer version")
    doc = {**dict(row), **json.loads(row["payload_json"])}
    uw = connection.execute("SELECT id FROM underwritings WHERE deal_id=? ORDER BY created_at DESC,id DESC LIMIT 1", (doc["deal_id"],)).fetchone()
    plan = connection.execute("SELECT id,underwriting_id FROM financial_plans WHERE deal_id=? ORDER BY created_at DESC,id DESC LIMIT 1", (doc["deal_id"],)).fetchone()
    deal = connection.execute("SELECT d.stage,p.address,p.city,p.state FROM deals d JOIN properties p ON p.id=d.property_id WHERE d.id=?", (doc["deal_id"],)).fetchone()
    if (not uw or not plan or not deal or deal["stage"] in {"completed", "lost"}
            or uw["id"] != doc["underwriting_id"] or plan["id"] != doc["financial_plan_id"]
            or plan["underwriting_id"] != uw["id"]):
        raise ValueError("Contract is no longer tied to the current active deal terms")
    if (doc["document_kind"] not in {"purchase_agreement", "assignment_agreement", "amendment", "disclosure"}
            or doc["status"] != "reviewed" or doc["signature_status"] != "not_signed"
            or not doc["professional_review_reference"] or not doc["owner_confirmed_review"]
            or (doc["expires_on"] and doc["expires_on"] < business_today().isoformat())):
        raise ValueError("Current unsigned professionally reviewed contract is required")
    doc["address"] = market_name(deal["address"], market_name(deal["city"], deal["state"]))
    doc["document_reference"] = contract_link(doc["document_reference"])
    return doc


def outreach_blockers(connection, profile, draft):
    """Recheck an auto-generated outreach draft before review or delivery."""
    purpose = draft.get("outreach_purpose")
    if not purpose:
        return []
    if purpose == "buyer":
        if profile["kind"] != "investor" or market_key(draft["outreach_market"]) not in {
                market_key(m) for m in profile.get("markets", [])}:
            return ["Recorded buyer market or role changed"]
        return []
    if purpose == "seller":
        contact = connection.execute("SELECT * FROM contacts WHERE id=?", (draft["outreach_contact_id"],)).fetchone()
        if (not contact or contact["email"] != profile["email"]
                or contact["role"] not in {"owner", "representative"} or not contact["role_reference"]
                or contact["permission_status"] != "permitted"):
            return ["Recorded property owner identity or contact permission changed"]
        return []
    return ["Unsupported generated outreach purpose"]


def build_outreach_payload(connection, profile, data):
    if not isinstance(data, dict) or data.get("owner_confirmed_source_and_address") is not True:
        raise ValueError("Confirm the source, contact review and valid business postal address")
    address = required_text(data, "business_postal_address", 250)
    purpose = data.get("purpose")
    if purpose == "buyer":
        market = required_text(data, "market", 160)
        payload = {
            "outreach_purpose": purpose, "outreach_market": market,
            "subject": "PORT | Land acquisition criteria in " + market,
            "body": (
                "Hello,\n\nI'm with PORT, a land acquisition business. Are you currently purchasing vacant land in "
                + market + "? If so, I would appreciate your current lot sizes, neighborhoods, access and utility "
                "requirements, price limits per lot, timeline, and whether you consider assignments. "
                "I will only suggest opportunities that match your response.\n\n"
                "This is a commercial inquiry from PORT. Reply 'stop' to opt out of future marketing email.\n"
                + address + "\nPORT | nationwideport@gmail.com"
            ),
        }
    elif purpose == "seller":
        cid = required_id(data, "contact_id")
        contact = connection.execute(
            "SELECT c.*,p.address,p.city,p.state FROM contacts c JOIN properties p ON p.id=c.property_id WHERE c.id=?", (cid,)
        ).fetchone()
        if not contact:
            raise LookupError("Property-linked seller contact not found")
        parcel = market_name(contact["address"], market_name(contact["city"], contact["state"]))
        payload = {
            "outreach_purpose": purpose, "outreach_contact_id": cid,
            "subject": "PORT | Inquiry about your land",
            "body": (
                "Hello,\n\nI'm with PORT, a land acquisition business. I'm reaching out to ask whether you would "
                "consider discussing the property at " + parcel + ". No obligation and no assumption that you want "
                "to sell. If you are open to a conversation, please let us know your preferred next step. "
                "PORT may pursue a purchase or an assignment where legally permitted and disclosed.\n\n"
                "This is a commercial inquiry from PORT. Reply 'stop' to opt out of future marketing email.\n"
                + address + "\nPORT | nationwideport@gmail.com"
            ),
        }
    else:
        raise ValueError("Select buyer or property-linked seller outreach")
    blockers = outreach_blockers(connection, profile, payload)
    if blockers:
        raise ValueError("; ".join(blockers))
    return payload
