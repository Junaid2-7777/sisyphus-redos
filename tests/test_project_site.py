"""The public site must remain navigable as static files without JavaScript."""

from __future__ import annotations

import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

SITE = Path(__file__).resolve().parents[1] / "site"
ORIGIN = "https://sisyphus-redos.vercel.app"
PAGES = ("/", "/how-it-works/", "/benchmarks/", "/docs/")


class Page(HTMLParser):
    def __init__(self, route: str) -> None:
        super().__init__()
        self.tags = []
        self.feed((SITE / route.strip("/") / "index.html").read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def attributes(self, tag: str) -> list[dict]:
        return [attrs for name, attrs in self.tags if name == tag]


class ProjectSiteTests(unittest.TestCase):
    def test_pages_are_discoverable_and_identify_the_current_route(self):
        sitemap = ElementTree.parse(SITE / "sitemap.xml")
        locations = {node.text for node in sitemap.iterfind(".//{*}loc")}
        for route in PAGES:
            with self.subTest(route=route):
                page = Page(route)
                self.assertIn(ORIGIN + route, locations)
                canonical = [a["href"] for a in page.attributes("link") if a.get("rel") == "canonical"]
                self.assertEqual(canonical, [ORIGIN + route])
                self.assertEqual(len(page.attributes("h1")), 1)
                links = page.attributes("a")
                self.assertTrue(set(PAGES) <= {a.get("href") for a in links})
                self.assertEqual([a["href"] for a in links if a.get("aria-current") == "page"], [route])

    def test_local_files_and_fragments_resolve(self):
        pages = {route: Page(route) for route in PAGES}
        for route, page in pages.items():
            ids = [a["id"] for _, a in page.tags if "id" in a]
            self.assertEqual(len(ids), len(set(ids)), route)
            for tag, attrs in page.tags:
                for key in ("src", "href"):
                    if key not in attrs:
                        continue
                    link = urlsplit(attrs[key])
                    if link.scheme or link.netloc:
                        continue
                    with self.subTest(route=route, target=attrs[key]):
                        target = link.path or route
                        self.assertTrue(target.startswith("/"))
                        if target in pages:
                            if link.fragment:
                                self.assertIn(link.fragment, [a.get("id") for _, a in pages[target].tags])
                        else:
                            self.assertTrue((SITE / target.lstrip("/")).is_file())

    def test_benchmark_summary_matches_the_published_incident_snapshot(self):
        # 21 Dec 2026 archive at https://sisyphus-redos.vercel.app/benchmarks.json
        rows = Page("/benchmarks/").attributes("tr")
        results = [row["data-outcome"] for row in rows if "data-outcome" in row]
        self.assertCountEqual(results, ["POLYNOMIAL"] * 13 + ["EXPONENTIAL"] * 3 + ["REJECTED"] * 6)
