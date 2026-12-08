"""Run the same inspection engine as the web app and export standalone HTML."""

import argparse
import io
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from samples import load_samples


def layer(row: dict) -> str | None:
    if not row["bounds"] or not row["outlines"]:
        return None
    from base64 import b64encode

    left, top, right, bottom = row["bounds"]
    mask = np.zeros((bottom - top, right - left), np.uint8)
    contours = [np.array(points, np.int32) - [left, top] for points in row["outlines"]]
    cv2.fillPoly(mask, [contour.astype(np.int32) for contour in contours], 255)
    stream = io.BytesIO()
    Image.fromarray(mask).save(stream, "PNG")
    return b64encode(stream.getvalue()).decode("ascii")


def run(archive: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    reports = {}
    for index, result in enumerate(load_samples(archive).values(), 1):
        # The standalone viewer uses native coordinates for its mask layers.
        payload = {
            "cad": result["cad"].split(",", 1)[1],
            "photo": result["photo"].split(",", 1)[1],
            "name": result["source"],
            "size": result["size"],
            "rows": result["rows"],
            "layers": [layer(row) for row in result["rows"]],
        }
        data = json.dumps(payload).replace("<", r"\u003c")
        filename = f"{result['view']}{index}.html"
        (output / filename).write_text(template.replace("__DATA__", data), encoding="utf-8")
        reports[result["source"]] = result["rows"]
        print(f"{filename}  {result['source']}")
    (output / "results.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inspect the VizExpert sample archive")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path("reports"))
    args = parser.parse_args()
    run(args.archive, args.output)
