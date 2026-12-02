// Same isolated encrypted stack as the main suite, explicitly without a worker.
import { defineConfig } from "@playwright/test";
import base from "./playwright.config.mjs";

const backend = base.webServer[0];
// Inherited by test workers; never printed or included in application output.
process.env.MEDTWIN_INLINE_QA_DB ??= backend.env.DATABASE_URL;
process.env.MEDTWIN_INLINE_QA_DB_KEY ??= backend.env.MEDTWIN_DB_KEY;

export default defineConfig({
  ...base,
  testDir: "inline-e2e",
  webServer: [
    { ...backend, env: { ...backend.env, MEDTWIN_JOB_EXECUTION: "inline", MEDTWIN_CPU_SLOTS: "1" } },
    base.webServer[2],
  ],
});
