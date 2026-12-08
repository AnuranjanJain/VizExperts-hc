"""Exercise the local operator workflow and capture the actual submission screen."""

import io
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

BASE_URL = os.getenv("VIZEXPERT_URL", "http://127.0.0.1:8765")
ROOT = Path(__file__).resolve().parent
AXE = ROOT / "node_modules" / "axe-core" / "axe.min.js"


def png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, channel=os.getenv("VIZEXPERT_BROWSER", "chrome")
        )
        page = browser.new_page(
            viewport={"width": 1440, "height": 1040}, device_scale_factor=2, bypass_csp=True
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE_URL, wait_until="networkidle")
        expect(page.locator("#verdict")).to_have_text("Absent")
        expect(page.locator("#evidence-title")).to_have_text("Upper-right fastener")
        page.evaluate("document.fonts.ready")
        page.add_script_tag(path=AXE)
        violations = page.evaluate(
            "async () => (await axe.run({runOnly: ['wcag2a','wcag2aa','wcag21aa']})).violations"
        )
        assert not violations, [(v["id"], [n["target"] for n in v["nodes"]]) for v in violations]
        page.get_by_role("button", name="Changed Review").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#verdict")).to_have_text("Review")
        expect(page.locator("#evidence-title")).to_have_text("Upper-right fastener")
        page.locator("#case").select_option("intact")
        expect(page.locator("#verdict")).to_have_text("Present")
        page.locator("#case").select_option("missing")
        expect(page.locator("#verdict")).to_have_text("Absent")
        page.get_by_role("button", name="10 Upper-right washer Absent").click()
        expect(page.locator("#evidence-title")).to_have_text("Upper-right washer")
        outlines = page.get_by_role("checkbox", name="Part outlines")
        outlines.focus()
        page.keyboard.press("Space")
        expect(outlines).not_to_be_checked()
        outlines.check()
        page.get_by_role("button", name="Zoom in").click()
        page.get_by_role("button", name="Reset view").click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Export report").click()
        assert download.value.suggested_filename == "vizexpert-inspection.json"

        page.locator("#case").select_option("side")
        expect(page.get_by_text("No known-good photo supplied", exact=True)).to_be_visible()
        page.get_by_role("button", name="Inspect your files").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).not_to_be_visible()
        page.get_by_role("button", name="Inspect your files").click()
        mask = Image.new("L", (64, 64))
        mask.paste(1, (8, 8, 56, 56))
        image = png(Image.new("RGB", mask.size, "gray"))
        for key, content in {"real": image, "cad": image, "mask": png(mask)}.items():
            page.locator(f'input[name="{key}"]').set_input_files(
                {"name": f"{key}.png", "mimeType": "image/png", "buffer": content}
            )
        page.locator('input[name="parts"]').set_input_files(
            {
                "name": "parts.json",
                "mimeType": "application/json",
                "buffer": b'[{"Name":"<script>","StencilValue":1}]',
            }
        )
        page.get_by_role("button", name="Run inspection").click()
        expect(page.get_by_role("dialog")).not_to_be_visible()
        expect(page.locator("#evidence-title")).to_have_text("<script>")
        expect(page.locator("#verdict")).to_have_text("Review")
        page.get_by_role("link", name="Measurement architecture").click()
        expect(page.get_by_role("heading", name="From presence to measurement")).to_be_visible()
        page.goto(BASE_URL, wait_until="networkidle")
        expect(page.locator("#verdict")).to_have_text("Absent")
        page.evaluate("document.fonts.ready")
        page.screenshot(
            path=ROOT / "VizExpert-submission.png", full_page=True, animations="disabled"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("#evidence-title")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        (ROOT / ".qa").mkdir(exist_ok=True)
        page.screenshot(path=ROOT / ".qa" / "mobile.png", full_page=True, animations="disabled")
        assert not errors, errors
        browser.close()
    print("Browser flow, keyboard controls, WCAG axe checks, and screenshot passed.")


if __name__ == "__main__":
    main()
