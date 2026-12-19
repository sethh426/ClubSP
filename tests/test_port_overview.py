from datetime import datetime, timezone

from app.port_overview import port_overview


def test_empty_live_workspace_is_not_populated_with_demo_leads_or_revenue():
    now = datetime(2026, 12, 19, tzinfo=timezone.utc)
    result = port_overview(
        {}, {"deals": [], "pipeline": {"shortlist": []}},
        {"relationships": [], "daily_focus": []},
        {"configured": False, "connected": False, "sending_enabled": False,
         "expected_email": "nationwideport@gmail.com"},
        now=now,
    )
    assert result["counts"] == {
        "recorded_deals": 0,
        "recorded_relationships": 0,
        "focus_items": 0,
        "currently_sendable_approved_drafts": 0,
    }
    assert result["focus"]["items"] == []
    assert result["automation"]["autonomous_outreach_enabled"] is False
    assert result["live_source_discovery"]["nationwide_enabled"] is False
    assert result["generated_at"] == "2026-12-19T00:00:00+00:00"


def test_current_records_are_counted_without_inventing_contact_permission():
    result = port_overview(
        {}, {"deals": [{"id": "deal-1"}], "pipeline": {"shortlist": []}},
        {"relationships": [
            {"id": "r1", "saved_drafts": [{"sending_enabled": False}]},
            {"id": "r2", "saved_drafts": [{"sending_enabled": True}]},
        ], "daily_focus": []},
        {"configured": True, "connected": True, "sending_enabled": True,
         "expected_email": "nationwideport@gmail.com"},
    )
    assert result["counts"]["recorded_deals"] == 1
    assert result["counts"]["recorded_relationships"] == 2
    assert result["counts"]["currently_sendable_approved_drafts"] == 1
    assert result["email"]["expected_email"] == "nationwideport@gmail.com"
    assert result["email"]["automatic_sending"] is False
