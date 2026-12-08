"""Adapter for the supplied archive and its two independent CAD views."""

from pathlib import Path
from zipfile import ZipFile

from engine import Inspector, preview
from inputs import MAX_MAP_BYTES, decode, mapping, zip_member

CASES = {
    "intact": ("front", "BG_00.png", "Intact reference"),
    "missing": ("front", "BG_00_TestImage.png", "Missing assembly"),
    "changed": ("front", "BG_00_TestImage2.png", "Changed appearance"),
    "obscured": ("front", "BG_00_TestImage3.png", "Obscured fastener"),
    "side": ("side", "TestCase2/BG_00.png", "Side view"),
}


def load_samples(path: Path) -> dict[str, dict]:
    results = {}
    with ZipFile(path) as archive:
        for view, folder in (("front", ""), ("side", "TestCase2/")):
            part_map = mapping(zip_member(archive, folder + "0000.json", MAX_MAP_BYTES))
            cad = decode(zip_member(archive, folder + "FG_00.png"), "CAD")
            mask = decode(zip_member(archive, folder + "Mask_00_00.bmp"), "Mask")
            inspector = Inspector.prepare(cad, mask, part_map)
            cad_preview = preview(cad)
            reference = None
            reference_preview = None
            if view == "front":
                reference = decode(zip_member(archive, "BG_00.png"), "Real")
                reference_preview = preview(reference)
            for key, (case_view, filename, title) in CASES.items():
                if case_view != view:
                    continue
                photo = (
                    reference
                    if key == "intact" and reference
                    else decode(zip_member(archive, filename), "Real")
                )
                result = inspector.inspect(photo, reference)
                fastener = inspector.regions.get(24) if view == "front" else None
                thumbnail = None
                if fastener and fastener.outlines:
                    x, y = zip(*fastener.outlines[0], strict=True)
                    margin = 32
                    crop = photo.crop(
                        (min(x) - margin, min(y) - margin, max(x) + margin, max(y) + margin)
                    )
                    crop.thumbnail((96, 96))
                    thumbnail = preview(crop)
                results[key] = {
                    **result,
                    "cad": cad_preview,
                    "reference": reference_preview,
                    "view": view,
                    "title": title,
                    "source": filename,
                    "thumbnail": thumbnail,
                    "note": (
                        "Supplied variant. Physical capture provenance is unconfirmed."
                        if key in {"missing", "changed", "obscured"}
                        else "Supplied baseline. Treat as a reference for the demo only."
                        if key == "intact"
                        else "No known-good side photo was supplied."
                    ),
                }
    return results
