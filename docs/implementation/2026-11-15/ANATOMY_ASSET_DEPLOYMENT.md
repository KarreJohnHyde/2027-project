# Anatomy asset inventory and deployment decision (2026-11-15)

## Inventory

`scripts/anatomy_asset_inventory.py` measured every model file referenced by `public/anatomy/manifest.json` and
`public/anatomy/atlas-index.json`. Results: `ANATOMY_ASSET_INVENTORY.csv` and `.json` in this folder (metadata only).

| Measure | Value |
| --- | --- |
| Referenced model files (variant tiers and atlas chunk tiers) | 173 |
| Present on the development workstation | 173 (884 MB) |
| Tracked in Git | 0 (only `manifest.json` and `atlas-index.json` are) |
| Recorded SHA-256 matching the file | 173 of 173 |
| Structurally valid glTF 2.0 binaries | 173 of 173 (meshopt-compressed, quantized; 21 with WebP textures) |
| Unreferenced model file on disk | 1 (`lungs-transparent-alebogino/preview.glb`) |

Redistribution class, from each record's licence:

| Class | Files | Licences |
| --- | --- | --- |
| Public with attribution | 26 | CC-BY-4.0 |
| Public with attribution, share-alike | 140 | CC-BY-SA-4.0 (8 variant tiers, 132 atlas chunks) |
| Public, non-commercial only | 5 | CC-BY-NC-4.0, CC-BY-NC-SA-4.0 |
| Not redistributable | 2 | Sketchfab Standard (local research only) |

Every variant is generic reference anatomy (`L1_GENERIC_REFERENCE`, not patient-registered).

## Why the hosted build had no models

`public/anatomy/*.glb` is not in Git, so CI and any hosted build (Vercel) contain the manifests but none of the models.
The anatomy studio then started loads that failed; the error boundary showed a message, but the renderer also reported
the failure as an uncaught page error, which made the new report-export browser test fail on `main` (`388cded`).

## Change made (no upload)

- `src/anatomy/data.ts`: `assetUrl()` serves model files (`.glb`, `.gltf`, `.bin`, textures) from
  `VITE_ANATOMY_ASSET_BASE_URL` when it is set; manifests stay with the site. `probeAsset()` checks a file with a cached
  `HEAD` request and counts it available only for a 2xx, non-HTML answer (single-page-app fallbacks return `index.html`).
- `src/anatomy/AnatomyViewport.tsx`: before any loader starts, every layer's files are probed; only fully published
  layers render, the rest show "Anatomy model not published in this deployment" (`data-testid="anatomy-assets-unavailable"`).
  Results for an earlier layer set are discarded when the layers change, so a slow answer cannot show another organ.
- `tools/browser-qa/e2e/report-export.spec.mjs`: `MEDTWIN_E2E_NO_ANATOMY_ASSETS=1` reproduces the CI build; the test
  requires the explicit unavailable state and zero page errors in both modes (no error filtering).
- Client-side checksum verification of 40-80 MB models is not done in the browser; checksums are verified by the inventory.

## Storage options

| | Git LFS | Object storage (Vercel Blob, already a backend dependency) |
| --- | --- | --- |
| Fit for 884 MB of binaries | Poor: GitHub's free LFS allowance is 1 GB storage and 1 GB bandwidth a month; one full download by a visitor or CI run uses most of it | Good: sized and billed for large static files; CDN caching |
| Versioning | Tied to commits | Versioned paths (the manifest already records SHA-256 per file) |
| Deployment coupling | Clone/checkout must fetch LFS objects | Independent of the build; one setting (`VITE_ANATOMY_ASSET_BASE_URL`) |
| Access control | Repository visibility | Per-store; public read for redistributable files only |

**Decision: object storage (Vercel Blob) with versioned paths, configured through `VITE_ANATOMY_ASSET_BASE_URL`.**

## Not done, owner approval required

Uploading is publication. Before any upload the owner must approve: the store and its cost; uploading only the 166
files classed "public with attribution" (CC-BY, CC-BY-SA); whether the 5 non-commercial files may be served publicly at
all; keeping the 2 Sketchfab Standard files local only; and publishing the attribution page with the assets. Patient
derived meshes must never go to this public store.
