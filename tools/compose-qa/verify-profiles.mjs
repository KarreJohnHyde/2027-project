// Read-only native Compose verification; never starts services or reads application data.
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const compose = fileURLToPath(new URL("../../docker-compose.yml", import.meta.url));
const environment = { ...process.env, SECRET_KEY: randomBytes(32).toString("hex"), COMPOSE_PROFILES: "" };
const profiles = [
  { name: "default", args: [], expected: ["backend", "frontend"] },
  { name: "worker", args: ["--profile", "worker"], expected: ["backend", "frontend", "worker"] },
  { name: "split-workers", args: ["--profile", "split-workers"], expected: ["backend", "frontend", "document-worker", "inference-worker"] },
];
for (const profile of profiles) {
  const output = execFileSync("docker", ["compose", "-f", compose, ...profile.args, "config", "--services"], { env: environment, encoding: "utf8", timeout: 30000, windowsHide: true });
  const actual = output.trim().split(/\r?\n/).filter(Boolean).sort();
  assert.deepEqual(actual, [...profile.expected].sort(), `Unexpected services in profile ${profile.name}; worker workloads must not overlap`);
}
process.stdout.write(JSON.stringify({ status: "PASSED", configurations: profiles.length, service_profile_isolation: true, containers_started: false }) + "\n");
