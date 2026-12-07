"""Embed local analysis artifacts into the standalone HTML report."""

import csv
import json
import re
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull, QhullError


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPORT = HERE / "Loli-MSDS451-Final-Term-Project.html"


def embed(base, key, content):
    start, end = f"<!-- {key}:BEGIN -->", f"<!-- {key}:END -->"
    pattern = re.escape(start) + r".*?" + re.escape(end)
    segment = start + "\n" + content.rstrip() + "\n" + end
    return re.sub(pattern, lambda _: segment, base, flags=re.DOTALL)


def build():
    page = REPORT.read_text(encoding="utf-8")
    section = (HERE / "optimizer-section.html").read_text(encoding="utf-8") + "\n" + (
        HERE / "study-sections.html"
    ).read_text(encoding="utf-8")
    css = (HERE / "study.css").read_text(encoding="utf-8")
    js = (HERE / "study.js").read_text(encoding="utf-8")
    if "<!-- STUDY:BEGIN -->" not in page:
        page, count = re.subn(
            r'      <section class="chapter" id="implementation".*?(?=      <section class="chapter" id="references")',
            "<!-- STUDY:BEGIN -->\n<!-- STUDY:END -->\n\n", page, count=1, flags=re.DOTALL
        )
        if count != 1:
            raise ValueError("The report's implementation heading was not found")
        page = page.replace("</head>", "<!-- STUDY-CSS:BEGIN -->\n<!-- STUDY-CSS:END -->\n</head>", 1)
        page = page.replace("</body>", "<!-- STUDY-JS:BEGIN -->\n<!-- STUDY-JS:END -->\n</body>", 1)
        page = page.replace('      <a href="#references">References</a>',
                            '      <a href="#etf-appendix">ETF appendix</a>\n      <a href="#references">References</a>')
        page = page.replace("Final Term Project · Working draft", "Final Term Project · Analysis draft")
    payload = {
        "portfolio": json.loads((ROOT / "03_portfolio_construction/current-results.json").read_text(encoding="utf-8")),
        "validation": json.loads((ROOT / "05_validation/03_results/validation-results.json").read_text(encoding="utf-8")),
    }
    candidates = payload["portfolio"]["candidate_points"]
    hulls = {}
    for left, right in combinations((1, 2, 3), 2):
        points = np.array([[row["m"][left], row["m"][right], row["m"][0]] for row in candidates])
        try:
            hull = ConvexHull(points)
            hulls[f"{left}{right}"] = [
                triangle.tolist() for triangle, normal in zip(hull.simplices, hull.equations, strict=True)
                if normal[2] > 0 and normal[0] <= 1e-9 and normal[1] <= 1e-9
            ]
        except QhullError:
            hulls[f"{left}{right}"] = []
    payload["portfolio"]["projection_hulls"] = hulls
    with (ROOT / "00_shared/data/validation/catalog.csv").open(encoding="utf-8", newline="") as stream:
        payload["catalog"] = [{
            **row, "usd_obs": int(row["usd_obs"]), "public_reports": int(row["public_reports"]),
            "eligible": row["eligible"] == "True", "volume_usd": float(row["volume_usd"]) if row["volume_usd"] else None,
        } for row in csv.DictReader(stream)]
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("</", "<\\/")
    text = text.replace("expiration · primary", "expiration, primary").replace(" · ", ": ")
    page = embed(page, "STUDY", section)
    page = embed(page, "STUDY-CSS", "<style>\n" + css + "\n</style>")
    javascript = '<script type="application/json" id="study-data">' + text + "</script>\n<script>\n" + js + "\n</script>"
    page = embed(page, "STUDY-JS", javascript)
    REPORT.write_text(page, encoding="utf-8", newline="\n")
    print(f"Updated {REPORT.name} ({len(page):,} characters)")


if __name__ == "__main__":
    build()
