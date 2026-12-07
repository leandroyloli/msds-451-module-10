"""Export printable PDF report and static PNG figures from the standalone HTML report."""

from pathlib import Path
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HTML = HERE / "Loli-MSDS451-Final-Term-Project.html"
PDF = HERE / "Loli-MSDS451-Final-Term-Project.pdf"
FIGURES = ROOT / "00_shared/figures"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def export_all():
    FIGURES.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        page.emulate_media(color_scheme="light")
        page.goto(HTML.as_uri(), wait_until="networkidle")
        page.wait_for_timeout(400)

        # Export key figures as crisp 2x PNGs for GitHub / VS Code viewing
        targets = [
            ("#benchmark-history", FIGURES / "01_benchmark_history_2008_2026.png"),
            ("#timing", FIGURES / "02_rebalance_timing.png"),
            ("#risk-frontiers", FIGURES / "03_growth_risk_frontiers.png"),
            ("#study-wealth", FIGURES / "04_walkforward_strict_46m.png"),
            ("#study-wealth-ext", FIGURES / "05_walkforward_extended_10y.png"),
            ("#monte-carlo", FIGURES / "06_monte_carlo_10y_scenarios.png"),
            ("#allocation-visual", FIGURES / "07_recommended_allocation.png"),
        ]
        for selector, out_path in targets:
            loc = page.locator(selector).first
            if loc.count() > 0:
                loc.scroll_into_view_if_needed()
                loc.screenshot(path=str(out_path))
                print(f"Saved {out_path.name}")

        # Export print-ready PDF (light print stylesheet)
        page.emulate_media(media="print", color_scheme="light")
        page.pdf(
            path=str(PDF),
            format="Letter",
            print_background=True,
            margin={"top": "0.55in", "right": "0.55in", "bottom": "0.55in", "left": "0.55in"},
        )
        print(f"Saved {PDF.name} ({PDF.stat().st_size:,} bytes)")
        browser.close()


if __name__ == "__main__":
    export_all()
