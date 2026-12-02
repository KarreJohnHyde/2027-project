"""Idempotent, versioned schema migrations.

`Base.metadata.create_all` creates missing tables but never alters existing
ones, so a database created by an earlier release would silently lack new
columns. Each migration here adds nullable columns in place and is recorded
in `schema_migrations`; evidence already stored is never rewritten.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

MIGRATIONS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "2026_10_24_001_statement_context",
        tuple(
            ("clinical_report_statements", column, ddl)
            for column, ddl in (
                ("entity_text", "VARCHAR(128)"),
                ("entity_start", "INTEGER"),
                ("entity_end", "INTEGER"),
                ("category", "VARCHAR(32)"),
                ("certainty", "VARCHAR(32)"),
                ("experiencer", "VARCHAR(16)"),
                ("comparison", "VARCHAR(32)"),
                ("section", "VARCHAR(48)"),
                ("anatomical_site", "VARCHAR(128)"),
                ("laterality", "VARCHAR(8)"),
                ("anatomy_system", "VARCHAR(32)"),
                ("atlas_structure_id", "VARCHAR(160)"),
                ("cues", "JSON"),
                ("extractor_version", "VARCHAR(32)"),
            )
        ),
    ),
    (
        "2026_10_24_002_measurement_context",
        tuple(
            ("medical_measurements", column, ddl)
            for column, ddl in (
                ("canonical_code", "VARCHAR(32)"),
                ("code_system", "VARCHAR(64)"),
                ("code_mapping_status", "VARCHAR(64)"),
                ("reference_low", "FLOAT"),
                ("reference_high", "FLOAT"),
                ("reference_text", "VARCHAR(64)"),
                ("reference_source", "VARCHAR(32)"),
                ("documented_flag", "VARCHAR(16)"),
                ("conversion_status", "VARCHAR(48)"),
                ("documented_date", "VARCHAR(10)"),
                ("anatomy_system", "VARCHAR(32)"),
                ("association", "VARCHAR(48)"),
                ("source_page", "INTEGER"),
            )
        ),
    ),
    (
        "2026_10_25_003_measurement_ocr_coordinates",
        tuple(
            ("medical_measurements", column, ddl)
            for column, ddl in (
                ("source_bbox", "JSON"),
                ("source_bbox_coordinate_space", "VARCHAR(64)"),
                ("source_image_width", "INTEGER"),
                ("source_image_height", "INTEGER"),
            )
        ),
    ),
    (
        "2026_10_25_004_measurement_semantics",
        tuple(
            ("medical_measurements", column, ddl)
            for column, ddl in (
                ("result_operator", "VARCHAR(2)"),
                ("specimen", "VARCHAR(64)"),
                ("laboratory_method", "VARCHAR(128)"),
                ("laboratory_name", "VARCHAR(128)"),
                ("reference_low_inclusive", "BOOLEAN"),
                ("reference_high_inclusive", "BOOLEAN"),
                ("extractor_version", "VARCHAR(32)"),
            )
        ),
    ),
    (
        "2026_10_25_005_human_review_corrections",
        (
            ("human_reviews", "correction_payload", "JSON"),
        ),
    ),
    (
        "2026_10_26_001_measurement_reference_strata",
        tuple(
            ("medical_measurements", column, ddl)
            for column, ddl in (
                ("reference_options", "JSON"),
                ("reference_selection", "VARCHAR(48)"),
                ("documented_category", "VARCHAR(64)"),
            )
        ),
    ),
    (
        "2026_10_27_002_uploaded_file_versions",
        tuple(
            ("uploaded_files", column, ddl)
            for column, ddl in (
                ("version_number", "INTEGER NOT NULL DEFAULT 1"),
                ("supersedes_file_id", "INTEGER"),
                ("superseded_by_file_id", "INTEGER"),
                ("withdrawn_at", "DATETIME"),
                ("withdrawn_by_id", "INTEGER"),
                ("withdrawal_reason", "VARCHAR(256)"),
            )
        ),
    ),
    (
        "2026_10_27_001_user_verification_status",
        (
            (
                "users",
                "verification_status",
                "VARCHAR(16) NOT NULL DEFAULT 'UNVERIFIED'",
            ),
        ),
    ),
    (
        "2026_10_29_001_demographic_source_provenance",
        (
            ("reviewed_demographics", "source_reference_id", "INTEGER"),
            ("reviewed_demographics", "source_kind", "VARCHAR(32)"),
        ),
    ),
    ("2026_10_29_002_shared_user_emails", ()),
    ("2026_10_31_001_guest_accounts", (("users", "is_guest", "BOOLEAN NOT NULL DEFAULT FALSE"),)),
    ("2026_11_04_001_entry_page_profiles", (
        ("users", "is_visitor", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("users", "age", "INTEGER"),
        ("users", "gender", "VARCHAR(32)"),
        ("users", "stated_role", "VARCHAR(64)"),
    )),
    ("2026_11_05_001_reviewer_mask_corrections", (("reference_annotations", "derived_from_run_id", "INTEGER"),)),
    ("2026_11_06_001_evidence_synthesis", (
        ("multimodal_fusion_records", "evidence_synthesis", "JSON"),
        ("clinical_report_statements", "source_page", "INTEGER"),
    )),
    ("2026_11_06_002_research_baseline_history", (("forecast_records", "baseline_analysis", "JSON"),)),
    ("2026_11_06_003_reference_boxes", (("reference_annotations", "boxes", "JSON"),)),
    ("2026_11_06_004_volume_slice_corrections", (("reference_annotations", "slice_index", "INTEGER"),)),
    # The report pipeline's preprocessing version (122 characters) exceeded VARCHAR(64): PostgreSQL rejected every report
    # analysis while SQLite, which ignores declared lengths, accepted it. Widening keeps every existing value.
    ("2026_11_14_001_widen_preprocessing_version", ()),
    # Duplicate-job prevention for concurrent requests: existing jobs keep a NULL key, which the index ignores.
    ("2026_11_16_001_queued_job_active_key", (("queued_jobs", "active_key", "VARCHAR(160)"),)),
    ("2026_11_17_001_job_diagnostics", (("queued_jobs", "diagnostics", "JSON"),)),
    ("2026_11_17_002_registration_history", ()),
    ("2026_11_18_001_worker_instances", ()),
    ("2026_11_18_002_worker_capacity", ()),
    ("2026_11_18_003_job_execution_token", (("queued_jobs", "execution_token", "VARCHAR(36)"),)),
    ("2026_11_18_004_job_identity", (("queued_jobs", "job_identity", "VARCHAR(36)"),)),
    ("2026_11_18_005_execution_bindings", ()),
    ("2026_11_19_001_handler_entry_pending", (("queued_jobs", "handler_entry_pending", "BOOLEAN"),)),
    ("2026_11_24_001_audit_provenance_indexes", ()),
    ("2026_11_28_001_entry_keys", ()),
)
# Migrations the owner approves per database after reviewing a migration plan. On a database that already records
# earlier migrations, startup refuses (before create_all touches anything) until MEDTWIN_APPROVED_MIGRATIONS lists the
# version. A new, empty database (a test database, a fresh install) is created at the current schema as before.
# Plan for 2026_11_28_001: docs/implementation/ENTRY_KEYS_MIGRATION_PLAN_2026-11-28.md
APPROVAL_REQUIRED = frozenset({"2026_11_28_001_entry_keys"})


class MigrationApprovalRequired(RuntimeError):
    """An existing database has a pending migration that needs the owner's approval."""


def require_approved_migrations(engine: Engine) -> None:
    """Raise MigrationApprovalRequired if this existing database would apply an unapproved APPROVAL_REQUIRED migration."""
    approved = {item.strip() for item in os.getenv("MEDTWIN_APPROVED_MIGRATIONS", "").split(",") if item.strip()}
    with engine.connect() as connection:
        if "schema_migrations" not in inspect(connection).get_table_names():
            return  # a new database
        done = {row[0] for row in connection.execute(text("SELECT version FROM schema_migrations"))}
    waiting = sorted(APPROVAL_REQUIRED - done - approved) if done else []
    if waiting:
        raise MigrationApprovalRequired(
            f"This existing database has migrations that need the owner's approval: {', '.join(waiting)}. Nothing was "
            "changed. Review the migration plan in docs/implementation, then start with MEDTWIN_APPROVED_MIGRATIONS="
            f"{','.join(waiting)} to apply them."
        )


def run_migrations(engine: Engine) -> list[str]:
    """Apply pending migrations and return the versions applied in this call."""
    applied_now: list[str] = []
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version VARCHAR(64) PRIMARY KEY, applied_at VARCHAR(40) NOT NULL)"
        ))
        done = {row[0] for row in connection.execute(text("SELECT version FROM schema_migrations"))}
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        # SQLAlchemy persists Enum member names in PostgreSQL. Existing
        # installations therefore need the new non-privileged role added to
        # the database enum before a public self-registration can be stored.
        # New databases already receive this value from Base.metadata.
        if engine.dialect.name == "postgresql" and "users" in tables:
            connection.execute(text("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'PUBLIC'"))
        if engine.dialect.name == "postgresql" and "uploaded_files" in tables:
            connection.execute(text("ALTER TYPE modalitytype ADD VALUE IF NOT EXISTS 'SIGNAL'"))
        for version, columns in MIGRATIONS:
            if version in done:
                continue
            for table, column, ddl in columns:
                if table not in tables:
                    continue
                existing = {item["name"] for item in inspector.get_columns(table)}
                if column not in existing:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            if version == "2026_11_18_001_worker_instances":
                from app.models.entities import WorkerInstance
                WorkerInstance.__table__.create(connection, checkfirst=True)
                if "queued_jobs" in tables and "worker_instance_id" not in {
                    item["name"] for item in inspector.get_columns("queued_jobs")
                }:
                    connection.execute(text(
                        "ALTER TABLE queued_jobs ADD COLUMN worker_instance_id VARCHAR(36) REFERENCES worker_instances(id)"
                    ))
            if version == "2026_11_18_002_worker_capacity":
                if "worker_instances" in inspect(connection).get_table_names():
                    existing = {item["name"] for item in inspect(connection).get_columns("worker_instances")}
                    if "execution_policy" not in existing:
                        connection.execute(text("ALTER TABLE worker_instances ADD COLUMN execution_policy VARCHAR(16) NOT NULL DEFAULT 'DIRECT'"))
                    if "queued_jobs" in tables:
                        from app.models.entities import WorkerCapacityReservation
                        WorkerCapacityReservation.__table__.create(connection, checkfirst=True)
            if version == "2026_11_18_004_job_identity" and "queued_jobs" in tables:
                # Add internal lineage only; no original column, timestamp or
                # clinical value is rewritten. Old consumers must be excluded.
                missing = connection.execute(text("SELECT id FROM queued_jobs WHERE job_identity IS NULL")).all()
                for (identifier,) in missing:
                    connection.execute(text("UPDATE queued_jobs SET job_identity=:identity WHERE id=:id AND job_identity IS NULL"),
                                       {"identity":str(uuid4()),"id":identifier})
                connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_queued_jobs_identity ON queued_jobs (job_identity)"))
            if version == "2026_11_18_005_execution_bindings":
                # Like the capacity migration, this optional component applies
                # only when its queue dependencies exist. Focused/legacy schemas
                # may contain inference tables without the durable queue.
                if {"worker_instances","worker_capacity_reservations"}.issubset(inspect(connection).get_table_names()):
                    from app.models.worker_execution import WorkerExecutionBinding,WorkerNativeExitObservation,protect_execution_tables
                    WorkerExecutionBinding.__table__.create(connection,checkfirst=True)
                    WorkerNativeExitObservation.__table__.create(connection,checkfirst=True)
                    protect_execution_tables(connection)
            if (
                version == "2026_10_29_002_shared_user_emails"
                and "users" in tables
                and "email" in {item["name"] for item in inspector.get_columns("users")}
            ):
                # Older schemas created email as a unique index (index=True,
                # unique=True). Preserve every user while replacing that
                # constraint with the ordinary lookup index declared by User.
                email_constraints = [
                    constraint for constraint in inspector.get_unique_constraints("users")
                    if constraint.get("column_names") == ["email"]
                ]
                constraint_names = {constraint.get("name") for constraint in email_constraints}
                for constraint in email_constraints:
                    if engine.dialect.name == "sqlite":
                        raise RuntimeError(
                            "Cannot safely remove a table-level unique email constraint from SQLite users."
                        )
                    name = engine.dialect.identifier_preparer.quote(constraint["name"])
                    connection.execute(text(f"ALTER TABLE users DROP CONSTRAINT {name}"))
                for index in inspector.get_indexes("users"):
                    if (
                        index.get("column_names") == ["email"]
                        and index.get("unique")
                        and not index.get("duplicates_constraint")
                        and index["name"] not in constraint_names
                    ):
                        name = engine.dialect.identifier_preparer.quote(index["name"])
                        connection.execute(text(f"DROP INDEX {name}"))
                inspector = inspect(connection)
                email_indexes = {
                    index["name"] for index in inspector.get_indexes("users")
                    if index.get("column_names") == ["email"]
                }
                if "ix_users_email" not in email_indexes:
                    index_name = engine.dialect.identifier_preparer.quote("ix_users_email")
                    connection.execute(text(f"CREATE INDEX {index_name} ON users (email)"))
            if version == "2026_11_16_001_queued_job_active_key" and "queued_jobs" in tables:
                from app.models.entities import QUEUED_JOB_ACTIVE_WHERE

                connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_queued_jobs_active_key ON queued_jobs (active_key) "
                                        f"WHERE {QUEUED_JOB_ACTIVE_WHERE}"))
            if version == "2026_11_17_002_registration_history":
                if "findings" in tables and "landmark_manifests" in tables:
                    from app.models.entities import AnatomicalMappingEvaluation
                    AnatomicalMappingEvaluation.__table__.create(connection, checkfirst=True)
                if "anatomical_mappings" in tables and engine.dialect.name == "postgresql":
                    connection.execute(text("ALTER TABLE anatomical_mappings ALTER COLUMN coordinate_frame TYPE VARCHAR(128)"))
            if version == "2026_11_14_001_widen_preprocessing_version" and "inference_runs" in tables and engine.dialect.name == "postgresql":
                connection.execute(text("ALTER TABLE inference_runs ALTER COLUMN preprocessing_version TYPE VARCHAR(255)"))
            if version == "2026_10_29_001_demographic_source_provenance" and "reviewed_demographics" in tables:
                # Preserve known source links. A legacy NULL FK could mean either
                # an attestation or a deleted source, so do not guess its origin.
                connection.execute(text(
                    "UPDATE reviewed_demographics SET source_reference_id = source_file_id, source_kind = 'FILE' "
                    "WHERE source_file_id IS NOT NULL AND source_kind IS NULL"
                ))
            if version == "2026_11_24_001_audit_provenance_indexes" and "audit_events" in tables:
                connection.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_audit_resource ON audit_events (resource_type, resource_id, timestamp)"
                ))
                if engine.dialect.name == "postgresql":
                    connection.execute(text(
                        "CREATE INDEX IF NOT EXISTS idx_audit_details_case_id ON audit_events ((details ->> 'case_id'))"
                    ))
                elif engine.dialect.name == "sqlite":
                    connection.execute(text(
                        "CREATE INDEX IF NOT EXISTS idx_audit_details_case_id ON audit_events (CAST(json_extract(details, '$.case_id') AS VARCHAR))"
                    ))
            if version == "2026_11_28_001_entry_keys" and "users" in tables:
                # A new table with a unique (kind, key_hash) constraint; nothing existing is altered. Existing keys are
                # carried over once each, bound to the account of the earliest session that recorded them, so a
                # concurrent duplicate from before this migration keeps both accounts and no account is merged,
                # deleted or reassigned. A failure records no version and carries no key over; PostgreSQL also rolls
                # the table back, while SQLite's driver commits CREATE TABLE at once and may leave it empty. Either
                # way the next start re-runs this step (checkfirst, NOT EXISTS) and completes it.
                from app.models.entities import EntryKey
                EntryKey.__table__.create(connection, checkfirst=True)
                if "browser_sessions" in tables:
                    connection.execute(text(
                        "INSERT INTO entry_keys (kind, key_hash, user_id, created_at) "
                        "SELECT s.kind, s.entry_key_hash, s.user_id, s.created_at FROM browser_sessions s "
                        "WHERE s.entry_key_hash IS NOT NULL AND s.kind IN ('VISITOR', 'GUEST') AND s.id = ("
                        "SELECT MIN(t.id) FROM browser_sessions t WHERE t.kind = s.kind AND t.entry_key_hash = s.entry_key_hash) "
                        "AND NOT EXISTS (SELECT 1 FROM entry_keys e WHERE e.kind = s.kind AND e.key_hash = s.entry_key_hash)"
                    ))
            connection.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:version, :applied_at)"),
                {"version": version, "applied_at": datetime.now(timezone.utc).isoformat()},
            )
            applied_now.append(version)
            inspector = inspect(connection)
    if applied_now:
        logger.info("Applied schema migrations: %s", ", ".join(applied_now))
    return applied_now


def migration_status(engine: Engine) -> dict:
    with engine.connect() as connection:
        try:
            done = {row[0]: row[1] for row in connection.execute(text("SELECT version, applied_at FROM schema_migrations"))}
        except Exception:
            done = {}
    return {
        "expected": [version for version, _ in MIGRATIONS],
        "applied": done,
        "pending": [version for version, _ in MIGRATIONS if version not in done],
    }
