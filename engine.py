"""Inspect stencil regions and expose the evidence behind each verdict."""

import base64
import io
from dataclasses import dataclass
from typing import Literal, TypedDict

import cv2
import numpy as np
from PIL import Image

from alignment import register

MIN_CORE_PIXELS = 400
MIN_CHANGED_FRACTION = 0.15
CHANGE_LEVEL = 15
SMOOTH_CONTRAST = 6
LOW_DETAIL_GRADIENT = 1.0
PREVIEW_SIZE = (1600, 1600)
Status = Literal["present", "absent", "review", "unverified"]
Bounds = tuple[int, int, int, int]


class PartResult(TypedDict):
    id: int
    name: str
    status: Status
    reason: str
    bounds: Bounds | None
    outlines: list[list[list[int]]]
    metrics: dict[str, float]


@dataclass(frozen=True)
class Region:
    bounds: Bounds
    core: np.ndarray
    outlines: list[list[list[int]]]


@dataclass
class Inspector:
    size: tuple[int, int]
    parts: dict[int, str]
    regions: dict[int, Region]
    fixed: np.ndarray

    @classmethod
    def prepare(cls, cad: Image.Image, mask: Image.Image, parts: dict[int, str]) -> "Inspector":
        if cad.size != mask.size:
            raise ValueError("CAD and mask dimensions differ")
        labels = np.asarray(mask)
        regions: dict[int, Region] = {}
        for stencil in parts:
            binary = (labels == stencil).astype(np.uint8) * 255
            x, y, width, height = cv2.boundingRect(binary)
            if min(width, height) < 3:
                continue
            core = cv2.erode(
                binary[y : y + height, x : x + width],
                np.ones((3, 3), np.uint8),
                borderType=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
            if cv2.countNonZero(core) < MIN_CORE_PIXELS:
                continue
            contours, _ = cv2.findContours(core, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            outlines = [
                (cv2.approxPolyDP(contour, 1.5, True)[:, 0] + [x, y]).tolist()
                for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:32]
                if cv2.contourArea(contour) >= 20
            ]
            regions[stencil] = Region((x, y, x + width, y + height), core > 0, outlines)
        if not regions:
            fixed = np.zeros(labels.shape, np.uint8)
        else:
            largest = max(regions, key=lambda p: np.count_nonzero(regions[p].core))
            fixed = (labels == largest).astype(np.uint8) * 255
        return cls(cad.size, parts, regions, fixed)

    def inspect(
        self,
        photo: Image.Image,
        reference: Image.Image | None = None,
        mode: str = "aligned",
        points: list[list[float]] | None = None,
    ) -> dict:
        if reference is not None and reference.size != self.size:
            raise ValueError("The known-good photo must already align with the CAD view")
        aligned = register(photo, self.size, mode, reference, self.fixed, points)
        gray = np.asarray(aligned.photo.convert("L"))
        baseline = np.asarray(reference.convert("L")) if reference is not None else None
        rows = []
        for stencil, name in self.parts.items():
            region = self.regions.get(stencil)
            status: Status
            metrics: dict[str, float]
            if not region:
                status, reason, metrics = "unverified", "Too little usable mask area", {}
            elif aligned.status == "failed":
                status, reason, metrics = "unverified", "Registration failed", {}
            else:
                status, reason, metrics = assess(gray, baseline, region, aligned.status)
            row: PartResult = {
                "id": stencil,
                "name": name,
                "status": status,
                "reason": reason,
                "bounds": region.bounds if region else None,
                "outlines": region.outlines if region else [],
                "metrics": metrics,
            }
            rows.append(row)
        return {
            "alignment": {"status": aligned.status, "reason": aligned.reason},
            "size": self.size,
            "rows": rows,
            "photo": preview(aligned.photo),
        }


def assess(
    gray: np.ndarray, reference: np.ndarray | None, region: Region, alignment: str
) -> tuple[Status, str, dict[str, float]]:
    left, top, right, bottom = region.bounds
    image = gray[top:bottom, left:right].astype(np.float32)
    pixels = image[region.core]
    contrast = float(pixels.std())
    gradient = float(np.hypot(*np.gradient(image))[region.core].mean())
    metrics = {"contrast": round(contrast, 2), "gradient": round(gradient, 2)}
    if alignment in {"manual", "automatic"} and (pixels == 0).mean() > 0.15:
        return "unverified", "Region may extend outside the warped photo", metrics

    if reference is not None:
        canonical = reference[top:bottom, left:right].astype(np.float32)
        expected = canonical[region.core]
        # Subtract a robust illumination shift while preserving local edges.
        delta = pixels - expected
        changed = float((np.abs(delta - np.median(delta)) > CHANGE_LEVEL).mean())
        expected_gradient = float(np.hypot(*np.gradient(canonical))[region.core].mean())
        metrics["changed_fraction"] = round(changed, 3)
        metrics["reference_gradient"] = round(expected_gradient, 2)
        if changed >= MIN_CHANGED_FRACTION:
            if gradient < LOW_DETAIL_GRADIENT and gradient < 0.55 * expected_gradient:
                return "absent", "Expected edge detail drops sharply in the same region", metrics
            if contrast < SMOOTH_CONTRAST and float(expected.std()) > 12:
                return "absent", "Expected geometry gives way to a nearly uniform surface", metrics
            return "review", "Appearance changed while local detail remains", metrics
        if gradient >= 1 or len(pixels) >= 100_000:
            return "present", "Local appearance matches the known-good crop", metrics

    # Without a real reference, strong detail is supporting evidence only.
    if contrast >= 17 and (gradient >= 2.3 or len(pixels) >= 100_000):
        return "present", "Strong local detail at the expected location", metrics
    return "review", "Local detail does not establish presence or absence", metrics


def preview(image: Image.Image) -> str:
    image = image.copy()
    image.thumbnail(PREVIEW_SIZE)
    output = io.BytesIO()
    image.save(output, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")
