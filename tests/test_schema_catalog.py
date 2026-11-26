from datetime import UTC, datetime

import pytest

from reinf_service.schema_catalog import SchemaReleaseUnavailable, get_schema_catalog


def test_restricted_schema_is_active_and_integral():
    catalog = get_schema_catalog()
    selection = catalog.select(
        "R-4010", "restricted", datetime(2026, 8, 7, 12, tzinfo=UTC)
    )
    assert selection.release_id == "efd-reinf-2.1.2-cnpj-alpha-nt03-2026"
    assert selection.path.name.startswith("R-4010-")
    assert catalog.verify("restricted")["integrity"] == "ok"


def test_production_schema_stays_blocked_until_official_confirmation():
    with pytest.raises(SchemaReleaseUnavailable, match="status=scheduled"):
        get_schema_catalog().select(
            "batch", "production", datetime(2026, 8, 9, 12, tzinfo=UTC)
        )
