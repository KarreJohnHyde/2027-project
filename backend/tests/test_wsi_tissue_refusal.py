"""A whole-slide tissue request for an upload that is not a whole-slide image is refused, never a server error.

Found by scripts/db_pool_stress.py on 2026-11-15: GET /uploads/{id}/wsi/tissue on a text report returned 500.
"""
from tests.conftest import get_auth_headers


def test_tissue_grid_of_a_non_slide_upload_is_a_typed_refusal(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "WSI-REFUSAL-SYNTHETIC"}, headers=headers).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", headers=headers, data={"deidentified": "true"},
                         files={"file": ("synthetic.txt", b"SYNTHETIC SOFTWARE FIXTURE - NOT A PATIENT\nNo acute findings.\n", "text/plain")}).json()
    response = client.get(f"/api/v1/uploads/{upload['id']}/wsi/tissue", headers=headers)
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "NOT_A_WHOLE_SLIDE_IMAGE"
