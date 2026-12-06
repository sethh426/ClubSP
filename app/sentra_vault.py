"""Deterministic, read-only Obsidian projection for Sentra source catalog snapshots.

The vault is a human-readable projection, never the operational system of record.
Only bounded catalog metadata is exported; raw payloads and credentials are excluded.
"""
from __future__ import annotations

from pathlib import Path
import json
import os
import re
import tempfile
from typing import Any, Mapping

SAFE_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,99}$")
REQUIRED_SNAPSHOT = {"registry_revision", "sentras"}
REQUIRED_SOURCE = {"id", "name", "jurisdiction", "status", "source_url", "capabilities",
                   "coverage_markets", "health", "execution_ready", "execution_blockers",
                   "evidence_scope", "normalized_records_ready"}


def _text(value: Any, field: str, limit: int = 4000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be nonempty bounded text")
    return value.strip()


def _yaml(value: str) -> str:
    # JSON strings are valid YAML scalars and safely quote punctuation/newlines.
    return json.dumps(value, ensure_ascii=False)


def _validate_source(source: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(source, Mapping) or not REQUIRED_SOURCE.issubset(source):
        raise ValueError("source catalog entry is missing required fields")
    source_id = _text(source["id"], "source id", 100)
    if not SAFE_ID.fullmatch(source_id):
        raise ValueError("source id is not safe for a vault filename")
    name = _text(source["name"], "source name")
    jurisdiction = _text(source["jurisdiction"], "jurisdiction")
    source_url = _text(source["source_url"], "source URL", 2000)
    if not source_url.startswith("https://"):
        raise ValueError("source URL must use HTTPS")
    if not isinstance(source["capabilities"], list) or any(not isinstance(v, str) for v in source["capabilities"]):
        raise ValueError("capabilities must be a list of strings")
    if not isinstance(source["coverage_markets"], list) or any(not isinstance(v, str) for v in source["coverage_markets"]):
        raise ValueError("coverage_markets must be a list of strings")
    if not isinstance(source["execution_blockers"], list) or any(not isinstance(v, str) for v in source["execution_blockers"]):
        raise ValueError("execution_blockers must be a list of strings")
    if type(source["execution_ready"]) is not bool or type(source["normalized_records_ready"]) is not bool:
        raise ValueError("readiness fields must be booleans")
    if source["evidence_scope"] != "raw_source":
        raise ValueError("only raw-source catalog metadata is supported by this exporter")
    return {
        "id": source_id, "name": name, "jurisdiction": jurisdiction, "source_url": source_url,
        "status": _text(source["status"], "status", 100),
        "health": _text(source["health"], "health", 100),
        "capabilities": source["capabilities"], "coverage_markets": source["coverage_markets"],
        "execution_ready": source["execution_ready"], "execution_blockers": source["execution_blockers"],
        "normalized_records_ready": source["normalized_records_ready"],
        "rights_review_ref": source.get("rights_review_ref"),
        "schema_fingerprint": source.get("schema_fingerprint"),
        "freshness_target_hours": source.get("freshness_target_hours"),
        "last_attempt_at": source.get("last_attempt_at"),
        "evidence_scope": "raw_source",
    }


def render_vault(snapshot: Mapping[str, Any]) -> dict[str, str]:
    """Return deterministic relative-path -> UTF-8 content files for a catalog snapshot."""
    if not isinstance(snapshot, Mapping) or not REQUIRED_SNAPSHOT.issubset(snapshot):
        raise ValueError("snapshot requires registry_revision and sentras")
    revision = _text(snapshot["registry_revision"], "registry revision", 128)
    if not isinstance(snapshot["sentras"], list):
        raise ValueError("sentras must be a list")
    sources = [_validate_source(row) for row in snapshot["sentras"]]
    ids = [row["id"] for row in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate source id in catalog snapshot")
    sources.sort(key=lambda row: row["id"])

    lines = [
        "---", "type: sentra-index", f"registry_revision: {_yaml(revision)}",
        "evidence_scope: raw_source", "normalized_records_ready: false", "---", "",
        "# Sentra Source Registry", "",
        "> This vault is a read-only projection. SQLite and the Sentra kernel remain canonical.", "",
        f"Registry revision: `{revision}`", "",
        "## Sources", "",
    ]
    for source in sources:
        lines.append(f"- [[{source['id']}|{source['name']}]] — {source['jurisdiction']} · {source['health']}")
    lines.extend(["", "## Interpretation", "",
                  "A successful source observation is raw-source evidence, not a verified property fact,",
                  "current sale availability, title determination, valuation, or buyer match.", ""])
    files = {"00 - Sentra Home.md": "\n".join(lines)}

    for source in sources:
        fields = [
            "---", f"id: {_yaml(source['id'])}", "type: sentra-source",
            f"name: {_yaml(source['name'])}", f"jurisdiction: {_yaml(source['jurisdiction'])}",
            f"status: {_yaml(source['status'])}", f"health: {_yaml(source['health'])}",
            f"source_url: {_yaml(source['source_url'])}", f"registry_revision: {_yaml(revision)}",
            "evidence_scope: raw_source",
            f"normalized_records_ready: {'true' if source['normalized_records_ready'] else 'false'}",
        ]
        if source["rights_review_ref"]:
            fields.append(f"rights_review_ref: {_yaml(str(source['rights_review_ref']))}")
        if source["schema_fingerprint"]:
            fields.append(f"schema_fingerprint: {_yaml(str(source['schema_fingerprint']))}")
        if source["freshness_target_hours"] is not None:
            fields.append(f"freshness_target_hours: {int(source['freshness_target_hours'])}")
        if source["last_attempt_at"]:
            fields.append(f"last_attempt_at: {_yaml(str(source['last_attempt_at']))}")
        fields.extend(["---", "", f"# {source['name']}", "",
                       f"- Jurisdiction: {source['jurisdiction']}",
                       f"- Source: {source['source_url']}",
                       f"- Status: {source['status']}",
                       f"- Health: {source['health']}",
                       f"- Execution ready: {str(source['execution_ready']).lower()}",
                       f"- Evidence scope: `{source['evidence_scope']}`",
                       "- Capabilities: " + (", ".join(source["capabilities"]) or "none"),
                       "- Declared markets: " + (", ".join(source["coverage_markets"]) or "none"),
                       "- Execution blockers: " + (", ".join(source["execution_blockers"]) or "none"),
                       "", "> Raw-source observation does not establish property identity or current sale availability.", ""])
        files[f"02 - Sources/{source['id']}.md"] = "\n".join(fields)

    manifest = {
        "format_version": 1,
        "registry_revision": revision,
        "source_count": len(sources),
        "source_ids": ids,
        "projection": "read_only",
        "evidence_scope": "raw_source",
        "generated_by": "app.sentra_vault",
    }
    files["_system/export-manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    return files


def write_vault(vault_dir: str | os.PathLike[str], snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Atomically write a rendered snapshot beneath vault_dir; never delete unrelated notes."""
    root = Path(vault_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    files = render_vault(snapshot)
    written = []
    for relative, content in sorted(files.items()):
        target = (root / relative).resolve()
        if root != target and root not in target.parents:
            raise ValueError("vault output path escaped the configured vault")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=target.parent, delete=False) as handle:
            temp_name = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
        written.append(relative)
    return {"registry_revision": snapshot["registry_revision"], "files_written": written,
            "source_count": len(snapshot["sentras"]), "projection": "read_only"}
