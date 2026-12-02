"""Project current same-examination comparisons; explicit evaluations retain a snapshot."""
from sqlalchemy.orm import Session

from app.models.entities import Case, ConcordanceRecord
from app.services.universal_evidence import build_graph


def evaluate_report_concordance(case_id: int, db: Session, *, persist: bool = False) -> dict:
    graph = build_graph(db.get(Case, case_id), db)
    items = [{**row, "id": None} for row in graph["report_model_comparisons"]]
    if persist and items:
        columns = ("finding_category", "report_statement_id", "model_finding_id", "report_entity",
                   "report_status", "model_label", "is_discordant", "review_flag", "notes", "neither_source_overwritten")
        records = [ConcordanceRecord(case_id=case_id, **{key: row[key] for key in columns}) for row in items]
        db.add_all(records)
        db.flush()
        for row, record in zip(items, records):
            row["id"] = record.id
    return {"case_id": case_id, "total_comparisons": len(items),
            "discordant_count": sum(row["is_discordant"] for row in items), "items": items,
            "truncated": graph["truncated"], "notice": (
                "Comparisons use current report statements and compatible research outputs from distinct sources "
                "linked to the same examination. Each comparison identifies both sources for review.")}
