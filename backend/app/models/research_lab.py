"""Append-only research work products, separate from clinical evidence and registries."""
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint

from app.database import Base
from app.models.entities import utc_now


class ResearchArtifact(Base):
    __tablename__ = "research_lab_artifacts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(32), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    source_versions = Column(JSON, nullable=False)
    parent_ids = Column(JSON, nullable=False)
    payload = Column(JSON, nullable=False)
    result = Column(JSON, nullable=False)
    digest = Column(String(64), nullable=False)


class ResearchDecision(Base):
    __tablename__ = "research_lab_decisions"
    __table_args__ = (UniqueConstraint("artifact_id", name="uq_research_lab_decision"),)

    id = Column(Integer, primary_key=True)
    artifact_id = Column(String(36), ForeignKey("research_lab_artifacts.id", ondelete="CASCADE"), nullable=False)
    decided_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision = Column(String(16), nullable=False)
    rationale = Column(String(2000), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class ResearchReservation(Base):
    """Database-enforced replay and subject uniqueness under concurrent requests."""
    __tablename__ = "research_lab_reservations"
    __table_args__ = (UniqueConstraint("case_id", "scope", "token", name="uq_research_lab_reservation"),)
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    scope = Column(String(96), nullable=False)
    token = Column(String(64), nullable=False)
    value = Column(String(64), nullable=True)
