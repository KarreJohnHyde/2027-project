"""Patient/atlas eligibility, separate from coordinate-fit mathematics.

No independently validated real registration reference is registered. Caller
coordinates, manifest approval or an environment flag cannot supply that evidence.
Native source-space masks and generic L1 anatomy remain separate capabilities.
"""
REASON = "REGISTRATION_EVIDENCE_UNAVAILABLE"
NOTICE = "Independent real source/atlas references and validated geometry are unavailable; coordinate mathematics does not activate patient mapping."


def capability() -> dict:
    return {"state":"UNVALIDATED", "reason_code":REASON, "clinical_mapping_enabled":False,
            "real_independent_reference_registered":False, "notice":NOTICE,
            "generic_l1_available":True, "native_source_geometry_separate":True,
            "predictive_anatomy_status":"PREDICTIVE_ANATOMY_UNVALIDATED"}


def public_mapping_state(level, region, mapping_status) -> dict:
    recorded = getattr(level,"value",level)
    blocked = recorded != "L1"
    return {"representation_level":"L1" if blocked else recorded,
            "anatomical_region":None,
            "mapping_status":f"UNVALIDATED: {REASON}; historical mapping retained for review." if blocked else mapping_status,
            "recorded_representation_level":recorded, "recorded_anatomical_region":region,
            "recorded_mapping_status":mapping_status, "independent_reference_status":"UNVALIDATED"}
