"""Bounded pilot for Indian River County's documented official public parcel layer.

Record identity and tax-roll classifications only, not listings or verified title.
No data brokerage, contact enrichment, pricing inference, or automatic outreach.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlencode
from .schema import assert_component_compatible, ensure_component
from uuid import uuid4
from .discovery import _bounded_response

LAYER = "https://gisportal.ircgov.com/server3/rest/services/IRCPA/Parcels_MS/MapServer/0"
FIELDS = ("OBJECTID","PP_PIN","NEW_PROP_ID","OWNER_NAME","SITE_ADDR","AD_CITY","AD_ZIP",
          "SUBDIV_NME","DOR_DESC","LAND_ACRES","SALE_YEAR","SALE_MONTH","SALE_PRICE","UPD_DATE")


def parcel_query(subdivision):
    if not isinstance(subdivision, str) or not re.fullmatch(r"[A-Za-z0-9 .-]{2,70}", subdivision.strip()):
        raise ValueError("Enter a subdivision name (2–70 letters, digits, spaces, periods or hyphens)")
    subdivision = " ".join(subdivision.upper().split())
    where = f"UPPER(SUBDIV_NME) LIKE '%{subdivision}%' AND UPPER(DOR_DESC) LIKE '%VACANT%'"
    return subdivision, LAYER + "/query?" + urlencode({
        "where": where, "outFields": ",".join(FIELDS), "returnGeometry": "false",
        "orderByFields": "OBJECTID ASC", "resultRecordCount": 100, "f": "json",
    })


def normalize_parcels(body):
    data = json.loads(body)
    if not isinstance(data, dict) or "error" in data or not isinstance(data.get("features"), list):
        raise ValueError("Official parcel endpoint returned an error or unexpected response")
    if len(data["features"]) > 100:
        raise ValueError("Official response exceeded requested bound")
    rows = []
    seen = set()
    for feature in data["features"]:
        attributes = feature.get("attributes", {}) if isinstance(feature, dict) else {}
        if not isinstance(attributes, dict):
            raise ValueError("Unexpected parcel attributes")
        parcel = attributes.get("PP_PIN")
        if (not isinstance(parcel, str) or not parcel.strip() or parcel in seen
                or "VACANT" not in str(attributes.get("DOR_DESC") or "").upper()):
            continue
        seen.add(parcel)
        rows.append({key: attributes.get(key) for key in FIELDS})
    return rows, bool(data.get("exceededTransferLimit")) or len(data["features"]) == 100


class PortParcelResearch:
    def __init__(self, database, fetcher=None):
        self.database = database
        self.fetcher = fetcher or _bounded_response
        with database.session(write=True) as (connection, _):
            assert_component_compatible(connection, "port_parcels")
            connection.execute("""CREATE TABLE IF NOT EXISTS port_parcel_runs (
                id TEXT PRIMARY KEY, subdivision TEXT NOT NULL, retrieved_at TEXT NOT NULL, payload TEXT NOT NULL
            )""")
            ensure_component(connection, "port_parcels")

    def latest(self):
        with self.database.session() as (connection, _):
            row = connection.execute("SELECT payload FROM port_parcel_runs ORDER BY rowid DESC LIMIT 1").fetchone()
            return json.loads(row["payload"]) if row else None

    def search(self, data):
        if set(data) != {"subdivision"}:
            raise ValueError("Enter the Indian River County subdivision to research")
        subdivision, url = parcel_query(data["subdivision"])
        now = datetime.now(timezone.utc)
        run = {"id": str(uuid4()), "subdivision": subdivision, "retrieved_at": now.isoformat(),
               "source_url": LAYER, "query_url": url, "status": "running", "parcels": [],
               "availability_verified": False, "contacts_verified": False}
        with self.database.session(write=True) as (connection, _):
            prior = connection.execute(
                "SELECT retrieved_at,payload FROM port_parcel_runs WHERE subdivision=? ORDER BY rowid DESC LIMIT 1",
                (subdivision,)
            ).fetchone()
            if prior and now - datetime.fromisoformat(prior["retrieved_at"]) < timedelta(minutes=15):
                return json.loads(prior["payload"])
            count = connection.execute("SELECT COUNT(*) FROM port_parcel_runs WHERE substr(retrieved_at,1,10)=?", (now.date().isoformat(),)).fetchone()[0]
            if count >= 6:
                raise ValueError("Daily official parcel research limit reached")
            connection.execute("INSERT INTO port_parcel_runs VALUES(?,?,?,?)",
                               (run["id"], subdivision, run["retrieved_at"], json.dumps(run)))
        try:
            raw, content_type, final_url = self.fetcher(url, "application/json", 524288)
            if "json" not in content_type or final_url != url:
                raise ValueError("Unexpected response origin or format")
            rows, truncated = normalize_parcels(raw)
            run.update(status="success", parcels=rows, truncated=truncated,
                       response_sha256=sha256(raw).hexdigest())
        except Exception:
            run.update(status="failed", message="Official source request failed; no candidates created.")
        with self.database.session(write=True) as (connection, _):
            connection.execute("UPDATE port_parcel_runs SET payload=? WHERE id=?", (json.dumps(run), run["id"]))
        return run
