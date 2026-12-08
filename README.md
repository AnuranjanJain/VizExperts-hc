# VizExpert assembly inspection

VizExpert highlights expected assembly parts on CAD and real images. Select a part to compare its CAD stencil, known-good crop and inspected crop. The supplied front samples demonstrate how the app distinguishes a visible fastener, a missing assembly and a changed appearance that needs review.

## Start the local app

Use Python 3.12 or 3.13. The browser bundle and fonts are included. Install the Python dependencies in a virtual environment, then start the local server.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
$env:VIZEXPERT_ARCHIVE = 'C:/path/to/drive-download-20261208T130528Z-1-001.zip'
.venv/Scripts/python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. The archive defaults to the supplied filename in your Downloads directory. Without that archive the app opens in upload mode. Keep the server bound to loopback. If you need a public deployment, add authentication, infrastructure request limits and rate limits, and confirm any asset-sharing rights.

The original archive is not included in the source package. The supplied submission screenshot contains samples from that archive. Inspect files with a CAD image, same-sized indexed/grayscale/red stencil mask, JSON mapping with unique numeric stencil values, and a real photo. An optional known-good photo must already match the CAD coordinate system. The archive adapter reads the second view's sole mapping despite its mismatched bitmap key.

## Inspection behavior

- **Present** means the reference appearance matches or there is strong local detail at the projected region.
- **Absent** requires lost expected detail with appearance evidence that supports removal.
- **Review** means the evidence is insufficient or conflicting. A changed fastener can still be visible.
- **Unverified** covers unusable mask regions or failed registration. A single view cannot inspect hidden parts.

The supplied front baseline is assumed intact for the demo. Variant capture provenance is unconfirmed. Side bolts route to review without a known-good side photo. Reported metrics are image features, not confidence probabilities. The method inspects expected regions and cannot rule out a part being somewhere else.

For automatic registration, use a fixed inspection plane and a known-good image. Fitting to stable assembly features and checking held-out matches reduces alignment errors. Manual mode accepts six pixel-coordinate correspondence rows on the same plane. Use four widely spaced fit points and two independent check points. With a viewpoint change affecting multiple depths, use a CAD view per face or a calibrated 3D pose workflow. The application warps the photograph into stencil coordinates, so it does not interpolate integer stencil IDs.

## CLI and tests

```powershell
.venv/Scripts/python.exe inspection.py $env:VIZEXPERT_ARCHIVE --output reports
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
npm ci
npm run typecheck
npm run build
.venv/Scripts/python.exe -m unittest -v
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m ruff format --check .
.venv/Scripts/python.exe -m mypy app.py alignment.py engine.py inputs.py samples.py inspection.py
.venv/Scripts/python.exe benchmark.py
```

With the app running and Chrome installed, run `.venv/Scripts/python.exe browser_checks.py` for the browser workflow, automated accessibility checks and screenshot capture. The screenshot is written to `VizExpert-submission.png`. The CLI produces standalone HTML and machine-readable JSON using the same verdict engine.

## Position and dimensions

Open **Measurement architecture** in the app, or open `web/architecture.html` via the local server. It covers calibration, registration to datums, matching independently observed features, 2D versus 3D measurement, uncertainty and tolerance decisions.

The current checks cover supplied samples and synthetic registration. Independent physical validation is still needed before relying on results in production.


## Verification on the supplied archive

The five cases ran in 5.45 seconds at 366.1 MiB peak process memory on Windows 11 with 16 logical CPUs. Four front images are 4032 × 3024 and the side image is 2902 × 2176. This measurement includes archive decoding, all part decisions, and preview generation. It excludes browser work.

The verification suite covers nine Python tests, including five-case CLI/API parity, plus a Chrome end-to-end check for uploads, case switching, keyboard controls, export, and mobile layout. The desktop flow passed the automated axe WCAG checks. The screenshot is 2880 × 2222. The upload form's file-size cap was not supplied.

## Hosting

[Vercel supports FastAPI](https://vercel.com/docs/frameworks/backend/fastapi), but its standard [function payload limit](https://vercel.com/docs/functions/limitations) is 4.5 MB for a request or response. The original front BMP mask alone is about 49 MB. The supplied files therefore cannot use the current multipart upload endpoint as-is on Vercel. The app also reads bundled demo cases from a local archive, which is excluded from this repository.

For a hosted sample demo, use approved or synthetic assets, convert the integer mask to lossless PNG, and check the entire multipart request and response sizes. Precomputed sample assets can be served separately from compute. For full-size uploads, keep the API on a host configured for the required request size or upload directly to private object storage and inspect by object ID. Verify access controls and file lifetimes before enabling shared uploads. No hosted deployment has been verified.
