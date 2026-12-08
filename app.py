"""Local inspection service. Images are processed per request and never persisted."""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from engine import Inspector, preview
from inputs import MAX_IMAGE_BYTES, MAX_MAP_BYTES, decode, mapping
from samples import CASES, load_samples

ROOT = Path(__file__).resolve().parent
DEFAULT_ARCHIVE = Path.home() / "Downloads" / "drive-download-20261208T130528Z-1-001.zip"
MAX_BODY_BYTES = 160_000_000
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
}


@asynccontextmanager
async def lifespan(service: FastAPI) -> AsyncIterator[None]:
    archive = Path(os.getenv("VIZEXPERT_ARCHIVE", str(DEFAULT_ARCHIVE)))
    service.state.samples = (
        await anyio.to_thread.run_sync(load_samples, archive) if archive.is_file() else {}
    )
    service.state.inspection_slot = anyio.Lock()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


@app.middleware("http")
async def secure(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "Cross-origin uploads are disabled"}, status_code=403)
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or len(length) > 12:
            return JSONResponse({"detail": "Content-Length is required"}, status_code=411)
        if int(length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "Upload exceeds the total size limit"}, status_code=413)
    result = await call_next(request)
    result.headers.update(SECURITY_HEADERS)
    return result


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/architecture")
def architecture():
    return FileResponse(ROOT / "web" / "architecture.html")


@app.get("/api/samples")
def sample_index(request: Request):
    samples = request.app.state.samples
    return [
        {
            "id": key,
            "title": title,
            "view": view,
            "fastener": next((r for r in samples[key]["rows"] if r["id"] == 24), None),
            "thumbnail": samples[key]["thumbnail"],
        }
        for key, (view, _, title) in CASES.items()
        if key in samples
    ]


@app.get("/api/samples/{case}")
def sample(case: str, request: Request):
    data = request.app.state.samples.get(case)
    if data is None:
        raise HTTPException(404, "Sample case is unavailable")
    return data


async def field(form, key: str, limit: int, optional: bool = False) -> bytes | None:
    entry = form.get(key)
    if optional and (entry is None or isinstance(entry, UploadFile) and not entry.filename):
        return None
    if not isinstance(entry, UploadFile):
        raise ValueError(f"Choose a {key} file")
    if entry.size is not None and entry.size > limit:
        raise ValueError(f"{key} file exceeds the size limit")
    data = await entry.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"{key} file is empty or too large")
    return data


def inspect_upload(real, cad, mask, parts, reference, mode, points):
    cad_image = decode(cad, "CAD")
    known_good = decode(reference, "Reference") if reference else None
    inspector = Inspector.prepare(cad_image, decode(mask, "Mask"), mapping(parts))
    result = inspector.inspect(decode(real, "Real"), known_good, mode, points)
    return {
        **result,
        "cad": preview(cad_image),
        "reference": preview(known_good) if known_good else None,
        "view": "upload",
        "title": "Uploaded inspection",
        "source": "Uploaded files",
        "note": "Results apply to the selected CAD view.",
    }


@app.post("/api/inspect")
async def inspect(request: Request):
    slot = request.app.state.inspection_slot
    if slot.locked():
        raise HTTPException(429, "Another inspection is running. Try again in a moment.")
    async with slot:
        try:
            async with request.form(max_files=5, max_fields=2, max_part_size=4000) as form:
                mode = str(form.get("mode", "aligned"))
                if mode not in {"aligned", "auto", "manual"}:
                    raise ValueError("Choose a supported alignment method")
                points = json.loads(str(form.get("points", "[]"))) if mode == "manual" else None
                files = [
                    await field(form, name, MAX_IMAGE_BYTES) for name in ("real", "cad", "mask")
                ]
                parts = await field(form, "parts", MAX_MAP_BYTES)
                reference = await field(form, "reference", MAX_IMAGE_BYTES, optional=True)
            return await anyio.to_thread.run_sync(
                partial(
                    inspect_upload, files[0], files[1], files[2], parts, reference, mode, points
                )
            )
        except (ValueError, RecursionError) as exc:
            raise HTTPException(
                422, str(exc) if not isinstance(exc, RecursionError) else "Invalid landmark JSON"
            ) from exc
