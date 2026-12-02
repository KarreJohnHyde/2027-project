import assert from "node:assert/strict";
import test from "node:test";
import { datasetName, licenceLabel } from "./displayNames.ts";

test("licenceLabel recognizes open licences in both object and string saved-report formats", () => {
  assert.equal(licenceLabel("CC BY 4.0"), "CC BY 4.0");
  assert.equal(licenceLabel("CC BY-SA 4.0 (Medical Segmentation Decathlon Task01, BraTS 2016/2017)"), "CC BY-SA 4.0");
  assert.equal(licenceLabel("CC BY-NC-SA 4.0 (KiTS19 data); local non-commercial research only"), "CC BY-NC-SA 4.0");
  assert.equal(licenceLabel("Open Data Commons Attribution License v1.0"), "ODC-By 1.0");
  assert.equal(licenceLabel({ name: "Open Data Commons Attribution License v1.0" }), "ODC-By 1.0");
  assert.equal(licenceLabel({ name: "CC0 1.0", status: "VERIFIED" }), "CC0 1.0");
  assert.equal(licenceLabel({ status: "PERMISSION_UNVERIFIED", authorization_status: "VERIFIED" }), "Publisher research release; citation required; owner-authorized local use");
  assert.equal(licenceLabel("derived from CC BY 4.0; PERMISSION_UNVERIFIED"), "Individual research agreement required (not verified)");
  assert.equal(licenceLabel("Apache-2.0 (TotalSegmentator code and 'total' task weights)"), "Apache-2.0");
  assert.equal(licenceLabel("Library Apache-2.0; weights trained on datasets with their own research-use terms"), "Apache-2.0 (code); pretrained weights under dataset research terms");
  assert.equal(licenceLabel("NLM public research release (free public use; cite the dataset paper)"), "Public research release; citation required");
  assert.equal(licenceLabel("CREATIS ACDC public research release; mandatory citation; explicit licence terms not published"), "Public research release; citation required (terms unpublished)");
  assert.equal(licenceLabel(null), "Licence not verified");
  assert.equal(licenceLabel(""), "Licence not verified");
});

test("datasetName maps all saved-report dataset IDs without raw source acronyms", () => {
  const mappedIds = [
    "uci-breast-cancer-wisconsin-diagnostic",
    "uci-cervical-cancer-risk-factors",
    "uci-chronic-kidney-disease",
    "uci-diabetes-130-hospitals",
    "uci-diabetes-130-us-hospitals",
    "uci-heart-disease",
    "uci-hepatitis",
    "uci-indian-liver-patient",
    "uci-parkinsons",
    "uci-thyroid-hypothyroid",
    "mitbih-arrhythmia-1.0.0",
    "msd-task04-hippocampus",
    "hc18-fetal-head",
    "fetal-planes-db",
    "nih-malaria-cell-images",
  ];
  for (const id of mappedIds) {
    const label = datasetName(id);
    assert.ok(label.length > 0, id);
    assert.doesNotMatch(label, /^(Uci|Mitbih|Msd|Hc18|Nih)\b/, `${id} -> ${label}`);
  }
});
