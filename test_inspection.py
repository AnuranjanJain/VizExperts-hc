import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from alignment import register
from app import DEFAULT_ARCHIVE, app
from engine import Inspector
from inputs import mapping
from inspection import run


def image_bytes(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


class InspectionTests(unittest.TestCase):
    def test_thin_edge_remains_unverified(self):
        mask = Image.new("L", (100, 100))
        mask.paste(3, (0, 10, 100, 11))
        image = Image.new("RGB", mask.size)
        result = Inspector.prepare(image, mask, {3: "Edge"}).inspect(image)
        self.assertEqual(result["rows"][0]["status"], "unverified")

    def test_id_validation(self):
        for payload in (
            b'[{"Name":"part","StencilValue":0}]',
            b'[{"Name":"part","StencilValue":true}]',
            b'[{"Name":"part","StencilValue":1},{"Name":"another","StencilValue":1}]',
            b"not json",
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                mapping(payload)

    def test_manual_verification(self):
        photo = Image.new("RGB", (200, 200))
        points = [
            [x, y, x + 5, y + 5]
            for x, y in ((20, 20), (160, 20), (160, 160), (20, 160), (50, 50), (110, 110))
        ]
        fixed = np.zeros((200, 200), np.uint8)
        self.assertEqual(
            register(photo, photo.size, "manual", None, fixed, points).status, "manual"
        )
        points[5][2] += 40
        self.assertEqual(
            register(photo, photo.size, "manual", None, fixed, points).status, "failed"
        )

    def test_automatic_held_out_registration(self):
        rng = np.random.default_rng(101)
        reference = Image.fromarray(rng.integers(30, 240, (480, 640), dtype=np.uint8))
        photo = Image.new("L", reference.size, 20)
        photo.paste(reference, (8, 6))
        fixed = np.full((480, 640), 255, np.uint8)
        result = register(photo, photo.size, "auto", reference, fixed)
        self.assertEqual(result.status, "automatic")
        a, b = np.asarray(result.photo), np.asarray(reference)
        self.assertLess(np.abs(a[30:420, 30:580].astype(float) - b[30:420, 30:580]).mean(), 5)

    def test_archive_cli_and_web_agree(self):
        archive = Path(os.environ.get("VIZEXPERT_ARCHIVE", str(DEFAULT_ARCHIVE)))
        if not archive.is_file():
            self.skipTest("Set VIZEXPERT_ARCHIVE for the five sample regressions")
        with tempfile.TemporaryDirectory() as directory, TestClient(app) as client:
            output = Path(directory)
            run(archive, output)
            batch = json.loads((output / "results.json").read_text(encoding="utf-8"))
            expected = json.loads(Path("expectations.json").read_text(encoding="utf-8-sig"))
            for case, evidence in expected.items():
                result = client.get(f"/api/samples/{case}").json()
                rows = result["rows"]
                self.assertEqual(len(rows), 32)
                self.assertEqual(rows, batch[result["source"]])
                self.assertTrue(any(row["status"] == "unverified" for row in rows))
                for status in ("present", "absent", "review"):
                    for stencil in evidence.get(status, []):
                        row = next(row for row in rows if row["id"] == stencil)
                        self.assertEqual(row["status"], status, (case, stencil))


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        mask = Image.new("L", (64, 64))
        mask.paste(1, (12, 12, 52, 52))
        image = Image.new("RGB", mask.size, "gray")
        self.files = {
            "real": ("real.png", image_bytes(image), "image/png"),
            "cad": ("cad.png", image_bytes(image), "image/png"),
            "mask": ("mask.png", image_bytes(mask), "image/png"),
            "parts": ("parts.json", b'[{"Name":"<script>","StencilValue":1}]', "application/json"),
        }

    def test_alignment_failure_suppresses_verdict(self):
        response = self.client.post("/api/inspect", files=self.files, data={"mode": "auto"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"][0]["status"], "unverified")

    def test_unknown_content_and_large_upload(self):
        self.files["real"] = ("real.png", b"not an image", "image/png")
        self.assertEqual(self.client.post("/api/inspect", files=self.files).status_code, 422)
        response = self.client.post("/api/inspect", headers={"content-length": "999999999"})
        self.assertEqual(response.status_code, 413)

    def test_part_names_are_data(self):
        response = self.client.post("/api/inspect", files=self.files)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows"][0]["name"], "<script>")
        self.assertIn("default-src 'self'", response.headers["content-security-policy"])

    def test_external_origin_rejected(self):
        response = self.client.post("/api/inspect", headers={"origin": "https://example.com"})
        self.assertEqual(response.status_code, 403)
