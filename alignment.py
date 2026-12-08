"""Map a real image into CAD coordinates for a single inspection plane."""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

PREVIEW_EDGE = 1100
MIN_MATCHES = 16
MAX_HELD_OUT_ERROR = 3.0


@dataclass(frozen=True)
class Alignment:
    status: str
    reason: str
    photo: Image.Image


def _warp(photo: Image.Image, size: tuple[int, int], matrix: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.warpPerspective(np.asarray(photo), matrix, size))


def _fit(
    source: np.ndarray, target: np.ndarray, size: tuple[int, int], robust: bool
) -> np.ndarray | None:
    # Hold back spatially separated correspondences to verify the fit.
    holdout = np.arange(len(source)) % 4 == 0 if robust else np.arange(len(source)) >= 4
    matrix, _ = cv2.findHomography(
        source[~holdout], target[~holdout], cv2.RANSAC if robust else 0, 2.5
    )
    if matrix is None or not np.isfinite(matrix).all():
        return None
    corners = np.asarray(
        [[[0, 0], [size[0], 0], [size[0], size[1]], [0, size[1]]]], dtype=np.float32
    )
    projected = cv2.perspectiveTransform(corners, matrix)[0]
    if not cv2.isContourConvex(projected) or cv2.contourArea(projected, oriented=True) <= 0:
        return None
    prediction = cv2.perspectiveTransform(source[holdout, None], matrix)[:, 0]
    errors = np.linalg.norm(prediction - target[holdout], axis=1)
    if float(np.quantile(errors, 0.75)) > MAX_HELD_OUT_ERROR:
        return None
    return matrix


def register(
    photo: Image.Image,
    size: tuple[int, int],
    mode: str,
    reference: Image.Image | None,
    fixed: np.ndarray,
    points: list[list[float]] | None = None,
) -> Alignment:
    def failure(reason: str) -> Alignment:
        return Alignment("failed", reason, photo.resize(size))

    if mode == "aligned":
        if photo.size != size:
            return failure("Aligned photos must have the CAD dimensions")
        return Alignment("provided", "Controlled view supplied as aligned", photo)

    if mode == "manual":
        try:
            pairs = np.asarray(points, dtype=np.float32)
        except (TypeError, ValueError, OverflowError):
            return failure("Landmarks must be numbered pixel coordinates")
        if pairs.shape != (6, 4) or not np.isfinite(pairs).all():
            return failure("Provide four landmarks and two verification landmarks")
        if (
            np.any(pairs < 0)
            or np.any(pairs >= [*photo.size, *size])
            or len(np.unique(pairs[:, :2], axis=0)) != 6
            or len(np.unique(pairs[:, 2:], axis=0)) != 6
        ):
            return failure("Use six distinct landmarks inside each image")
        source, target = pairs[:, :2], pairs[:, 2:]
        threshold_scale = PREVIEW_EDGE / max(size)
        matrix = _fit(
            source * threshold_scale,
            target * threshold_scale,
            (round(size[0] * threshold_scale), round(size[1] * threshold_scale)),
            False,
        )
        if matrix is not None:
            scale = np.diag([threshold_scale, threshold_scale, 1.0])
            return Alignment(
                "manual",
                "Planar fit checked against two held-out landmarks",
                _warp(photo, size, np.linalg.inv(scale) @ matrix @ scale),
            )
        return failure("Verification landmarks disagree with the planar fit")

    if mode != "auto" or reference is None:
        return failure("Automatic alignment needs an aligned known-good reference")

    factor = min(1.0, PREVIEW_EDGE / max(*photo.size, *size))

    def scaled(image: Image.Image) -> np.ndarray:
        preview_size = tuple(max(8, round(side * factor)) for side in image.size)
        return np.asarray(image.convert("L").resize(preview_size))  # type: ignore[arg-type]

    left, right = scaled(photo), scaled(reference)
    anchor = cv2.resize(fixed, (right.shape[1], right.shape[0]), interpolation=cv2.INTER_NEAREST)
    detector = cv2.ORB.create(nfeatures=3000)
    left_keys, left_features = detector.detectAndCompute(left, None)
    right_keys, right_features = detector.detectAndCompute(right, anchor)
    if left_features is None or right_features is None:
        return failure("Too few fixed assembly features for automatic alignment")
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(left_features, right_features)
    matches = sorted((match for match in matches if match.distance <= 42), key=lambda m: m.distance)
    matches = matches[:140]
    if len(matches) < MIN_MATCHES:
        return failure("Too few reliable landmark matches")
    source = np.asarray([left_keys[match.queryIdx].pt for match in matches], dtype=np.float32)
    target = np.asarray([right_keys[match.trainIdx].pt for match in matches], dtype=np.float32)
    spread = np.ptp(target, axis=0)
    if np.any(spread < min(right.shape) * 0.15):
        return failure("Reliable landmarks are concentrated in one small area")
    matrix = _fit(source, target, (right.shape[1], right.shape[0]), True)
    if matrix is None:
        return failure("Independent feature matches disagree with the alignment")
    left_scale = np.diag([left.shape[1] / photo.width, left.shape[0] / photo.height, 1])
    right_scale = np.diag([right.shape[1] / size[0], right.shape[0] / size[1], 1])
    return Alignment(
        "automatic",
        "Reference alignment checked on held-out feature matches",
        _warp(photo, size, np.linalg.inv(right_scale) @ matrix @ left_scale),
    )
