# MedTwin 2.0 engineering instructions

MedTwin is a software-only medical digital twin research platform. The React frontend also supports the Figma Make preview. Check the implementation, exact-revision test evidence and current research protocols before making capability or performance claims.

## Runtime and validation

- `src/` contains the React, Vite, Tailwind and Three.js interface. The browser uses same-origin `/api/v1` routes through the development or deployment proxy. `backend/app/main.py` is the FastAPI entry point, `backend/app/worker.py` consumes durable jobs, and `backend/app/services/` contains inference, evidence, storage and authorization services. See [runtime ownership](docs/architecture/RUNTIME_GRAPH.md) and the [as-built architecture](docs/architecture/AS_BUILT_ARCHITECTURE.md).
- Database setup and migrations live in `backend/app/database.py` and `backend/app/migrations.py`. Preserve supported SQLite/SQLCipher and PostgreSQL behavior. Exercise migrations, tenant isolation, jobs and failure recovery against an identified disposable database and storage root. Preserve source bytes and case, file, run and checkpoint provenance.
- Use `npm run check`, `npm run test:runtime`, `npm run test:anatomy-assets`, `backend/tests`, `scripts/tests` and `tools/browser-qa` for relevant changes. The [CI workflow](.github/workflows/ci.yml) defines public verification. Private acceptance requires `MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1`, disposable PostgreSQL, required local artifacts and a passing `scripts/private_validation_gate.py` verdict using JUnit from that candidate. Record permitted skips separately from passes.

## Research, data and anatomy

- Inspect `ml_training/`, `model_registry/`, `dataset_registry/` and `rights_registry/` before editing model behavior. Follow the applicable [independent evaluation](docs/validation/INDEPENDENT_EVALUATION_PROTOCOL.md), [calibration](docs/validation/CALIBRATION_METRIC_CONTRACT.md), [continual learning](docs/research/MODEL_CONTINUAL_LEARNING_POLICY.md) and [data rights](docs/validation/DATASET_RIGHTS_MATRIX.md) requirements. Record dataset and checkpoint hashes, exact permitted use, patient or documented duplicate grouping, and training, calibration, selection and evaluation provenance. Preserve immutable historical splits and results.
- The strict `>0.98` target applies to eligible, registered higher-is-better primary metrics. Register task-specific criteria for error metrics. Document gaps in the [V9 improvement ledger](docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md) and retain abstention for unsupported inputs or missing applicability evidence. Respect the separate approval gates for sealed cohorts, restricted acquisition, training and model promotion.
- Use the existing resource admission checks and GPU guard under the approved protocol and budget. Verify host headroom and concurrent workload. Preserve canonical artifacts and retain experimental checkpoints and resume state under separate identities.
- Keep generic reference anatomy (L1), patient-to-atlas alignment (L2) and validated patient-specific anatomy (L3) distinct. Preserve source coordinates, laterality and uncertainty, and require the corresponding [registration](docs/validation/ANATOMICAL_REGISTRATION_PROTOCOL.md), [multimodal](docs/validation/MULTIMODAL_PAIRING_PROTOCOL.md) and [forecasting](docs/validation/LONGITUDINAL_FORECASTING_PROTOCOL.md) evidence before advertising a capability.

## Collaboration and publication

- Codex and Claude Code share [the execution ledger](docs/implementation/EXECUTION_LEDGER.md) and [handoff](docs/implementation/LATEST_HANDOFF.md). Check Git, open worktrees and active jobs before editing. Record ownership, exact revisions, test evidence, blockers and the next action. Preserve both agents' work and use independent review for changes affecting scientific validity or release eligibility.
- Keep credentials, patient information, private datasets and databases, checkpoints, OOD references and restricted evidence in their approved local storage. Review staged files before committing. Build a sanitized candidate on public ancestry using the repository's snapshot workflow. Verify privacy, redistribution rights, artifact integrity, private regression and all public CI jobs before advancing `main`. Preserve `NOTICE` and `CITATION.cff`, identify the last verified revision for an authorized revert, and keep prior history intact.

## Figma Make preview

When using the Figma Make preview, Vite already runs on `$PORT` (default 8443). Use the preview panel and hot reload. For native full-stack development, the project launcher is `npm run dev:full`.

- Preview URL: The user can access the running app through the preview panel
- Hot reload: Changes to source files are reflected immediately

## Project Structure

This is the canonical project structure. Start with task-relevant files below. Only follow imports or inspect other files when required, when a documented path is missing, or when the repository contradicts this guide.

- `src/main.tsx` - React entrypoint; imports `src/index.css` and mounts `src/App.tsx` into the `#root` element
- `src/App.tsx` - Primary application component and the usual starting point for UI work
- `src/index.css` - Global CSS entrypoint and Tailwind CSS v4 import
- `index.html` - Vite HTML shell containing the `#root` element and loading `src/main.tsx`
- `package.json` - Project dependencies and the Vite build, development, preview, and formatting scripts
- `vite.config.ts` - Vite configuration with React, Tailwind CSS v4, the development API proxy and the `@` alias for `src`
- `.mise.toml` - Toolchain versions for Node.js and pnpm

## Dependencies

- Runtime: React 19 and React DOM 19
- Styling: Tailwind CSS v4 with the `@tailwindcss/vite` plugin
- Build tooling: Vite 8, TypeScript 5.7, and `@vitejs/plugin-react`
- Formatting: oxfmt

## Styling

This project uses **Tailwind CSS v4** through the `@tailwindcss/vite` plugin configured in `vite.config.ts`. `src/index.css` imports Tailwind with `@import 'tailwindcss';`. Use Tailwind utility classes directly in JSX and put global CSS or Tailwind v4 theme customization in `src/index.css`. This scaffold does not need a Tailwind config file or PostCSS config.

`src/main.tsx` imports `src/index.css`, so global font wiring belongs in `src/index.css`. Keep CSS `@import` statements first, then add any `@font-face` rules and font-family defaults there.

Tailwind emits utility classes in `@layer utilities`, and CSS outside any cascade layer overrides every layer regardless of specificity. Put global element styles, such as resets and defaults for `body`, headings, `button`, or `input`, inside `@layer base { ... }` so utility classes on those elements still apply. Tailwind's Preflight already applies `box-sizing: border-box`, removes default margins, and sets `font: inherit` on form controls, so do not repeat those rules.

## Code quality

- Use double quotes for strings containing apostrophes (`"We're here to help"`), or escape them in single-quoted strings. An unescaped apostrophe in a single-quoted string breaks the build.
- Ensure JSX tags are closed and braces are balanced.
- Export components as default exports.

## MedTwin Engineering Directive Pack

Codex and Claude Code must read and follow:

- docs/claude-engineering/00_MASTER_DIRECTIVE.md
- All applicable engineering directives in docs/claude-engineering/
- Both FigJam references in docs/claude-engineering/figjam/
- docs/implementation/EXECUTION_LEDGER.md
- docs/implementation/LATEST_HANDOFF.md

Preserve existing instructions, scientific protocols,
approval gates, checkpoints, datasets and agent ownership.

Execute authorized engineering work, maintain evidence,
run regression tests and commit reviewed changes.
