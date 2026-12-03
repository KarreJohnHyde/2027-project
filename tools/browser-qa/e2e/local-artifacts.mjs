import { expect, test } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const { models } = JSON.parse(readFileSync(new URL("../../../model_registry/models.json", import.meta.url), "utf8"));

export function modelArtifact(modelId, key) {
  const entry = models.find((model) => model.model_id === modelId);
  const path = entry?.artifact_bundle?.[key];
  if (!path) throw new Error(`No ${key} registered for ${modelId}`);
  return path;
}

export function missingLocalArtifacts(paths) {
  const missing = paths.filter((path) => !existsSync(resolve(root, path)));
  if (missing.length) {
    const reason = `Local artifacts unavailable: ${missing.join(", ")}`;
    if (process.env.MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS === "1") expect(missing, reason).toEqual([]);
    test.info().annotations.push({ type: "artifact availability", description: reason });
  }
  return missing;
}
