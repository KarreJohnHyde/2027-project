"""Regression test ensuring case provenance streams AuditEvent rows with early exit."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, create_engine, event, or_, select, text

from app.models.entities import AuditEvent
from app.routers.provenance import audit_details_case_id_expr
from tests.conftest import get_auth_headers


def test_case_provenance_streams_and_stops_early_instead_of_loading_full_audit_table(
    client, db_session, test_users,
):
    headers = get_auth_headers(test_users["clinician_a"])
    case_resp = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-PROVENANCE-BOUNDS"},
        headers=headers,
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]

    # Insert 1,200 older unrelated AuditEvent rows and 5 newer matching events.
    base_old = datetime(2020, 1, 1, 0, 0, 0)
    db_session.bulk_save_objects(
        [
            AuditEvent(
                action="CASE_ACCESS",
                resource_type="CASE",
                resource_id="999999",
                details={"case_id": 999999},
                timestamp=base_old + timedelta(seconds=i),
            )
            for i in range(1200)
        ]
    )
    base_new = datetime(2099, 1, 1, 0, 0, 0)
    for i in range(4):
        db_session.add(
            AuditEvent(
                action=f"PROVENANCE_TEST_{i}",
                resource_type="CASE",
                resource_id=str(case_id),
                details={"case_id": case_id, "seq": i},
                timestamp=base_new + timedelta(seconds=i),
            )
        )
    # Include a string-encoded case_id in JSON details to verify SQLite/PostgreSQL parity.
    db_session.add(
        AuditEvent(
            action="PROVENANCE_TEST_4",
            resource_type="ORDER",
            resource_id="888888",
            details={"case_id": str(case_id), "seq": 4},
            timestamp=base_new + timedelta(seconds=4),
        )
    )
    db_session.commit()
    db_session.expunge_all()

    counter = {"n": 0}

    def _on_load(_target, _context):
        counter["n"] += 1

    event.listen(AuditEvent, "load", _on_load)
    try:
        limited = client.get(f"/api/v1/cases/{case_id}/provenance?limit=5", headers=headers)
    finally:
        event.remove(AuditEvent, "load", _on_load)

    assert limited.status_code == 200, limited.text
    items = limited.json()
    assert len(items) == 5
    assert [item["action"] for item in items] == [f"PROVENANCE_TEST_{i}" for i in reversed(range(5))]
    assert all(
        item["resource_id"] == str(case_id)
        or str((item.get("details") or {}).get("case_id", "")) == str(case_id)
        for item in items
    )
    assert all(item["resource_id"] != "999999" for item in items)
    assert counter["n"] <= 5, f"Expected SQL-filtered load (<=5), got {counter['n']}"

    # Large limit must still materialize ONLY matching case rows (zero unrelated AuditEvent loads).
    db_session.expunge_all()
    sparse_counter = {"n": 0}

    def _on_sparse_load(_target, _context):
        sparse_counter["n"] += 1

    event.listen(AuditEvent, "load", _on_sparse_load)
    try:
        full = client.get(f"/api/v1/cases/{case_id}/provenance?limit=500", headers=headers)
    finally:
        event.remove(AuditEvent, "load", _on_sparse_load)

    assert full.status_code == 200, full.text
    full_items = full.json()
    actions = [item["action"] for item in full_items]
    assert "CASE_CREATED" in actions
    for i in range(5):
        assert f"PROVENANCE_TEST_{i}" in actions
    assert all(item["resource_id"] != "999999" for item in full_items)
    assert sparse_counter["n"] == len(full_items)
    assert sparse_counter["n"] <= 10


def test_case_provenance_excludes_foreign_case_resource_even_when_details_mentions_case_id(
    client, db_session, test_users,
):
    headers_a = get_auth_headers(test_users["clinician_a"])
    headers_b = get_auth_headers(test_users["clinician_b"])
    case_a = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-PROV-ISOLATION-A"},
        headers=headers_a,
    ).json()["id"]
    case_b = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-PROV-ISOLATION-B"},
        headers=headers_b,
    ).json()["id"]

    ts = datetime(2099, 2, 1, 0, 0, 0)
    db_session.add_all(
        [
            AuditEvent(
                action="ORDER_CREATED",
                resource_type="ORDER",
                resource_id="901",
                details={"case_id": case_a},
                timestamp=ts,
            ),
            AuditEvent(
                action="FOREIGN_CASE_EVENT",
                resource_type="CASE",
                resource_id=str(case_b),
                details={"case_id": case_a},
                timestamp=ts + timedelta(seconds=1),
            ),
        ]
    )
    db_session.commit()

    resp = client.get(f"/api/v1/cases/{case_a}/provenance?limit=50", headers=headers_a)
    assert resp.status_code == 200, resp.text
    items = resp.json()
    actions = [item["action"] for item in items]
    assert "ORDER_CREATED" in actions
    assert "FOREIGN_CASE_EVENT" not in actions
    assert all(
        not (item["resource_type"] == "CASE" and item["resource_id"] == str(case_b))
        for item in items
    )


def test_audit_provenance_indexes_migration_and_sqlite_query_plan(tmp_path):
    from sqlalchemy.dialects import sqlite
    from app.migrations import MIGRATIONS, run_migrations

    db_path = tmp_path / "legacy_audit.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE audit_events ("
                    "id INTEGER PRIMARY KEY, user_id INTEGER, action VARCHAR(64) NOT NULL, "
                    "resource_type VARCHAR(64) NOT NULL, resource_id VARCHAR(64), "
                    "details JSON, ip_address VARCHAR(45), timestamp DATETIME NOT NULL)"
                )
            )
            connection.execute(text("CREATE INDEX idx_audit_timestamp ON audit_events (timestamp)"))
            connection.execute(
                text(
                    "CREATE TABLE schema_migrations ("
                    "version VARCHAR(64) PRIMARY KEY, applied_at VARCHAR(40) NOT NULL)"
                )
            )
            for version, _ in MIGRATIONS:
                if version != "2026_11_24_001_audit_provenance_indexes":
                    connection.execute(
                        text("INSERT INTO schema_migrations VALUES (:version, 'synthetic')"),
                        {"version": version},
                    )
            connection.execute(
                text(
                    "INSERT INTO audit_events (id, action, resource_type, resource_id, details, timestamp) VALUES "
                    "(1, 'ORDER_INT', 'ORDER', '101', '{\"case_id\": 42}', '2026-01-01'), "
                    "(2, 'ORDER_STR', 'ORDER', '102', '{\"case_id\": \"42\"}', '2026-01-02'), "
                    "(3, 'CASE_ROW', 'CASE', '42', NULL, '2026-01-03'), "
                    "(4, 'OTHER_ROW', 'CASE', '99', '{\"case_id\": 99}', '2026-01-04')"
                )
            )

        assert run_migrations(engine) == ["2026_11_24_001_audit_provenance_indexes"]
        assert run_migrations(engine) == []

        with engine.connect() as connection:
            index_names = {
                row[1] for row in connection.execute(text("PRAGMA index_list('audit_events')")).fetchall()
            }
        assert {"idx_audit_resource", "idx_audit_details_case_id"}.issubset(index_names)

        expr = audit_details_case_id_expr("sqlite")
        stmt = (
            select(AuditEvent)
            .where(
                or_(
                    and_(AuditEvent.resource_type == "CASE", AuditEvent.resource_id.in_(["42"])),
                    and_(AuditEvent.resource_type == "FILE", AuditEvent.resource_id.in_(["10"])),
                    and_(
                        expr == "42",
                        or_(AuditEvent.resource_type != "CASE", AuditEvent.resource_id == "42"),
                    ),
                )
            )
            .order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
            .limit(50)
        )
        compiled = stmt.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})
        with engine.connect() as connection:
            rows = connection.execute(text(compiled.string)).fetchall()
            assert [row[2] for row in rows] == ["CASE_ROW", "ORDER_STR", "ORDER_INT"]
            plan_rows = connection.execute(text(f"EXPLAIN QUERY PLAN {compiled.string}")).fetchall()
        plan_text = "\n".join(str(row[-1]) for row in plan_rows)
        assert "idx_audit_resource" in plan_text, plan_text
        assert "idx_audit_details_case_id" in plan_text, plan_text
        assert "SCAN audit_events" not in plan_text, plan_text
    finally:
        engine.dispose()
