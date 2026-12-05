"""Opt-in live PostgreSQL tests: examinations on the same date keep the order in which they were entered.

On PostgreSQL an update writes a new row version elsewhere in the table. Without a tie-breaker the order of a same-date
pair then depends on the query plan: on PostgreSQL 16.16 the corrected examination came back after the other one, and
the default comparison took the wrong prior examination. A tie-breaker makes the order the same for every plan. SQLite
keeps the row in place and cannot show this. Synthetic records only.
"""

from __future__ import annotations

import os
import secrets
from datetime import datetime

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.models.entities import Base, Case, Examination, ModalityType, User, UserRole
from app.routers.cases import get_case_timeline
from app.services import case_workflow
from app.services.comparison_service import ComparisonService

POSTGRES_URL = os.getenv("MEDTWIN_TEST_POSTGRES_URL", "").strip()
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDTWIN_TEST_POSTGRES_URL is not set")


@pytest.fixture()
def corrected_case():
    """Three examinations; the first-entered one then has its date corrected to match the second."""
    schema = f"medtwin_exam_order_{secrets.token_hex(4)}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(bind=engine)
        with Session(engine) as session:
            user = User(username="exam_order", email="exam-order@test.medtwin", hashed_password="unused", role=UserRole.CLINICIAN)
            session.add(user)
            session.flush()
            case = Case(pseudonymous_id="SYNTHETIC-EXAM-ORDER", created_by_id=user.id)
            session.add(case)
            session.flush()
            exams = [Examination(case_id=case.id, exam_date=date, modality=ModalityType.REPORT)
                     for date in (datetime(2024, 12, 1, 9), datetime(2025, 1, 1, 9), datetime(2025, 3, 1, 9))]
            session.add_all(exams)
            session.commit()
            exams[0].exam_date = exams[1].exam_date
            session.commit()
            yield engine, case.id, user.id, [exam.id for exam in exams]
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


def test_default_comparison_takes_the_first_entered_examination_on_the_earliest_date(corrected_case):
    engine, case_id, _, exam_ids = corrected_case
    with Session(engine) as session:
        result = ComparisonService.compare_examinations(session, session.get(Case, case_id))
    assert (result["prior_examination"]["id"], result["current_examination"]["id"]) == (exam_ids[0], exam_ids[2])


def test_timeline_lists_same_date_examinations_in_entry_order(corrected_case):
    engine, case_id, user_id, exam_ids = corrected_case
    with Session(engine) as session:
        timeline = get_case_timeline(case_id, db=session, current_user=session.get(User, user_id))
    assert [int(item["id"]) for item in timeline] == exam_ids


def test_workflow_lists_same_date_examinations_in_entry_order(corrected_case):
    engine, case_id, _, exam_ids = corrected_case
    with Session(engine) as session:
        snapshot = case_workflow.snapshot(session.get(Case, case_id), session)
    assert [item["id"] for item in snapshot["examinations"]] == exam_ids
