import json

import pytest

from app.sentra_vault import render_vault, write_vault


def source(**overrides):
    row = {
        "id": "allen_county_accdc",
        "name": "Allen County ACCDC availability",
        "jurisdiction": "Allen County, Indiana",
        "status": "active",
        "source_url": "https://www.allencounty.in.gov/334/ACCDC-Properties",
        "capabilities": ["availability", "public_sale_notice"],
        "coverage_markets": ["Allen County, Indiana"],
        "health": "never_run",
        "execution_ready": False,
        "execution_blockers": ["rights_review_missing"],
        "evidence_scope": "raw_source",
        "normalized_records_ready": False,
        "rights_review_ref": None,
        "schema_fingerprint": None,
        "freshness_target_hours": 24,
        "last_attempt_at": None,
    }
    row.update(overrides)
    return row


def snapshot(rows=None):
    return {"registry_revision": "a" * 64, "sentras": rows if rows is not None else [source()]}


def test_render_is_deterministic_and_links_sources():
    files = render_vault(snapshot([source(), source(id="marion_example", name="Marion source")]))
    assert "02 - Sources/allen_county_accdc.md" in files
    assert "02 - Sources/marion_example.md" in files
    assert "[[allen_county_accdc|Allen County ACCDC availability]]" in files["00 - Sentra Home.md"]
    assert files == render_vault(snapshot([source(id="marion_example", name="Marion source"), source()]))


def test_export_marks_raw_observations_as_not_verified_property_facts():
    files = render_vault(snapshot())
    note = files["02 - Sources/allen_county_accdc.md"]
    assert "evidence_scope: raw_source" in note
    assert "normalized_records_ready: false" in note
    assert "does not establish property identity or current sale availability" in note
    manifest = json.loads(files["_system/export-manifest.json"])
    assert manifest["projection"] == "read_only"
    assert manifest["registry_revision"] == "a" * 64


@pytest.mark.parametrize("bad_id", ["../escape", "two words", ""])
def test_rejects_unsafe_source_ids(bad_id):
    with pytest.raises(ValueError, match="source id"):
        render_vault(snapshot([source(id=bad_id)]))


def test_rejects_duplicate_ids_and_non_https_urls():
    with pytest.raises(ValueError, match="duplicate"):
        render_vault(snapshot([source(), source()]))
    with pytest.raises(ValueError, match="HTTPS"):
        render_vault(snapshot([source(source_url="http://example.gov/data")]))


def test_rejects_fact_scope_or_missing_catalog_contract():
    with pytest.raises(ValueError, match="raw-source"):
        render_vault(snapshot([source(evidence_scope="verified_property_fact")]))
    with pytest.raises(ValueError, match="missing required"):
        render_vault({"registry_revision": "a" * 64, "sentras": [{"id": "missing"}]})


def test_write_vault_only_replaces_projection_files(tmp_path):
    unrelated = tmp_path / "Personal note.md"
    unrelated.write_text("keep me", encoding="utf-8")
    result = write_vault(tmp_path / "Sentra", snapshot())
    assert result["source_count"] == 1
    assert (tmp_path / "Sentra/00 - Sentra Home.md").exists()
    assert unrelated.read_text(encoding="utf-8") == "keep me"


def test_application_snapshot_collects_pages_from_one_revision():
    from app.sentra_vault import application_catalog_snapshot

    class FakeApplication:
        def sentra_catalog_state(self, *, limit, offset):
            assert limit == 200
            if offset == 0:
                return {"registry_revision": "revision-1", "sentras": [source(id="source_a")],
                        "pagination": {"has_more": True}}
            return {"registry_revision": "revision-1", "sentras": [source(id="source_b")],
                    "pagination": {"has_more": False}}

    result = application_catalog_snapshot(FakeApplication())
    assert result["registry_revision"] == "revision-1"
    assert [row["id"] for row in result["sentras"]] == ["source_a", "source_b"]


def test_application_snapshot_rejects_registry_revision_change():
    from app.sentra_vault import application_catalog_snapshot

    class ChangingApplication:
        def sentra_catalog_state(self, *, limit, offset):
            revision = "revision-1" if offset == 0 else "revision-2"
            return {"registry_revision": revision, "sentras": [source(id=f"source_{offset}")],
                    "pagination": {"has_more": offset == 0}}

    with pytest.raises(RuntimeError, match="registry changed"):
        application_catalog_snapshot(ChangingApplication())


def test_export_application_vault_uses_canonical_catalog(tmp_path):
    from app.sentra_vault import export_application_vault

    class FakeApplication:
        def sentra_catalog_state(self, *, limit, offset):
            return {"registry_revision": "live-registry-revision",
                    "sentras": [source()], "pagination": {"has_more": False}}

    result = export_application_vault(FakeApplication(), tmp_path / "vault")
    assert result["registry_revision"] == "live-registry-revision"
    assert result["registry_source"] == "application.sentra_catalog_state"
    assert (tmp_path / "vault/02 - Sources/allen_county_accdc.md").exists()
