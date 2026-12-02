"""Fail-closed eligibility for a trusted, licensed general MedCAT pack."""
from pathlib import Path
import hashlib,json,os,re
from app.config import PROJECT_ROOT


def checked_pack():
    manifest=Path(os.getenv("MEDTWIN_MEDCAT_PACK_MANIFEST",str(PROJECT_ROOT/"model_registry/medcat_pack.json")))
    unavailable={"status":"MEDCAT_MODEL_PACK_UNAVAILABLE","general_clinical_linking_enabled":False}
    try:
        record=json.loads(manifest.read_text(encoding="utf-8"))
        if record.get("schema_version")!="medtwin.medcat-pack.v1" or record.get("status")!="VERIFIED_GENERAL_CLINICAL_PACK": return None,{**unavailable,"reason":"PACK_NOT_VERIFIED"}
        path=Path(record.get("pack_path") or "")
        if not path.is_absolute() or not path.is_file(): return None,{**unavailable,"reason":"ABSOLUTE_LOCAL_PACK_REQUIRED"}
        bundled_example=PROJECT_ROOT/"cogstack-nlp-main/medcat-service/models/examples/example-medcat-v2-model-pack.zip"
        if path.resolve()==bundled_example.resolve():
            return None,{**unavailable,"reason":"TWO_CONCEPT_EXAMPLE_NOT_ELIGIBLE"}
        configured=os.getenv("MEDTWIN_MEDCAT_MODEL_PACK","").strip()
        if configured and Path(configured).resolve()!=path.resolve(): return None,{**unavailable,"reason":"CONFIGURED_PACK_NOT_APPROVED"}
        if not record.get("publisher") or not str(record.get("download_url","")).startswith("https://") or not record.get("version"):
            return None,{**unavailable,"reason":"PUBLISHER_AND_VERSION_REQUIRED"}
        terminology=record.get("terminology_provenance")
        if not isinstance(terminology,list) or not terminology or any(not isinstance(t,dict) or not t.get("source") or not t.get("version") or not t.get("license_scope") for t in terminology):
            return None,{**unavailable,"reason":"TERMINOLOGY_PROVENANCE_REQUIRED"}
        from app.services.model_usage_policy import usage_gate
        profile=usage_gate({})["profile"]
        license=record.get("license") or {}
        if license.get("status")!="VERIFIED" or profile not in license.get("permitted_scopes",[]) or not license.get("reference"):
            return None,{**unavailable,"reason":"PACK_USAGE_SCOPE_NOT_VERIFIED"}
        scopes=license.get("scope_decisions") or {}
        if any(scopes.get(key) not in {"PERMITTED","PROHIBITED","REQUIRES_SEPARATE_PERMISSION"} for key in ("research","commercial","redistribution","deployment")):
            return None,{**unavailable,"reason":"ALL_USAGE_SCOPES_MUST_BE_REVIEWED"}
        expected=record.get("sha256","")
        if not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected): return None,{**unavailable,"reason":"PACK_SHA256_REQUIRED"}
        with path.open("rb") as handle: actual=hashlib.file_digest(handle,"sha256").hexdigest()
        if actual!=expected:return None,{**unavailable,"reason":"PACK_SHA256_MISMATCH"}
        for key in ("load_verification","representative_evaluation"):
            evidence=record.get(key) or {}
            report=Path(evidence.get("report_path") or "")
            if evidence.get("status")!="PASSED" or evidence.get("pack_sha256")!=actual or not report.is_absolute() or not report.is_file():
                return None,{**unavailable,"reason":"PACK_LOADING_AND_EVALUATION_REQUIRED"}
            if hashlib.sha256(report.read_bytes()).hexdigest()!=evidence.get("report_sha256"):
                return None,{**unavailable,"reason":"PACK_EVALUATION_EVIDENCE_CHANGED"}
        if record["representative_evaluation"].get("scope")!="REPRESENTATIVE_GENERAL_CLINICAL_CONCEPT_LINKING":
            return None,{**unavailable,"reason":"DEMONSTRATION_COVERAGE_NOT_ELIGIBLE"}
        return path,{"status":"VERIFIED_GENERAL_CLINICAL_PACK","general_clinical_linking_enabled":True,"sha256":actual,"version":record["version"],"profile":profile}
    except (OSError,ValueError,TypeError,AttributeError):
        return None,{**unavailable,"reason":"PACK_REVIEW_RECORD_UNAVAILABLE"}
