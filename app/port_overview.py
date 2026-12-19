"""PORT Control Tower: read-only, provenance-conscious live operational snapshot.

This endpoint summarizes the current persisted ClubSP workspace when requested.
It does not discover leads, validate historical data, send outreach or run jobs.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .command_center import build_command_center


def port_overview(workspace, funding_state, relationship_state, gmail_status, *, now=None):
    """Build a truthful owner dashboard from live application state, not demo fixtures."""
    focus = build_command_center(workspace, funding_state, relationship_state)
    relationships = relationship_state.get("relationships") or []
    funding_deals = funding_state.get("deals") or []
    if not isinstance(relationships, list) or not isinstance(funding_deals, list):
        raise ValueError("Unexpected operational state")
    ready_drafts = 0
    for row in relationships:
        for draft in row.get("saved_drafts") or []:
            if draft.get("sending_enabled"):
                ready_drafts += 1
    generated = now or datetime.now(timezone.utc)
    return {
        "brand": "PORT",
        "engine": "ClubSP / Sentra",
        "generated_at": generated.isoformat(),
        "data_basis": "current ClubSP database records and explicit Gmail connection status",
        "verification_warning": (
            "Recorded data is not automatically verified as live ownership, funded "
            "buyer demand, valid contact permission, or completed transactions."
        ),
        "counts": {
            "recorded_deals": len(funding_deals),
            "recorded_relationships": len(relationships),
            "focus_items": len(focus["items"]),
            "currently_sendable_approved_drafts": ready_drafts,
        },
        "focus": focus,
        "email": {
            "configured": bool(gmail_status.get("configured")),
            "connected": bool(gmail_status.get("connected")),
            "sending_enabled": bool(gmail_status.get("sending_enabled")),
            "expected_email": gmail_status.get("expected_email"),
            "automatic_sending": False,
        },
        "live_source_discovery": {
            "nationwide_enabled": False,
            "status": "not_integrated",
            "message": "Nationwide verified property and builder feeds are not yet connected.",
        },
        "automation": {
            "autonomous_outreach_enabled": False,
            "autonomous_offers_enabled": False,
            "status": "manual_review_required",
        },
    }
