"""The public site must remain navigable as static files without JavaScript."""

from __future__ import annotations

import re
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
    def test_all_pages_use_the_same_persistent_header_and_footer(self):
        # A visitor can open any URL first. Navigation replaces only the main content.
        headers = set()
        footers = set()
        for route in PAGES:
            with self.subTest(route=route):
                page = Page(route)
                self.assertEqual(len(page.attributes("header")), 1)
                self.assertEqual(len(page.attributes("footer")), 1)
                self.assertEqual([a.get("id") for a in page.attributes("main")], ["main"])
                self.assertIn("#top", [a.get("href") for a in page.attributes("a")])
                html = (SITE / route.strip("/") / "index.html").read_text(encoding="utf-8")
                header = html.split("<header>", 1)[1].split("</header>", 1)[0]
                headers.add(header.replace(' aria-current="page"', ''))
                footers.add(html.split("<footer>", 1)[1].split("</footer>", 1)[0])
                dividers = [a for a in page.attributes("div") if a.get("class") == "meander"]
                self.assertGreaterEqual(len(dividers), len(page.attributes("section")))
                self.assertTrue(all(a.get("aria-hidden") == "true" for a in dividers))
        self.assertEqual(len(headers), 1)
        self.assertEqual(len(footers), 1)

    def test_home_intro_can_replay_after_refresh(self):
        page = Page("/")
        self.assertTrue(any(a.get("class") == "curtain" for a in page.attributes("div")))
        self.assertNotIn("sessionStorage", (SITE / "index.html").read_text(encoding="utf-8"))

    def test_footer_artwork_starts_before_scrolling(self):
        # Jumping to the end during a slow load left a blank band above the credits.
        for route in PAGES:
            with self.subTest(route=route):
                images = Page(route).attributes("img")
                horizon, = [image for image in images if image.get("class") == "horizon"]
                self.assertNotEqual(horizon.get("loading"), "lazy")
                self.assertEqual(horizon.get("fetchpriority"), "low")

    def test_slow_stylesheet_cannot_delay_the_transition_opt_in(self):
        # A delayed CSS response aborted transitions when entering the docs in Chrome.
        # Both pages must opt in before the first render, including a cold cache.
        for route in PAGES:
            with self.subTest(route=route):
                markup = (SITE / route.strip("/") / "index.html").read_text(encoding="utf-8")
                head = markup.split('<link rel="stylesheet"', 1)[0]
                self.assertIn("prefers-reduced-motion: no-preference", head)
                self.assertRegex(head, r"@view-transition\s*\{\s*navigation:\s*auto")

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
                for key in ("src", "href", "srcset"):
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
                            path = SITE / target.lstrip("/")
                            self.assertTrue(path.is_file())
                            if tag == "use":
                                svg = ElementTree.parse(path)
                                self.assertIn(link.fragment, [node.get("id") for node in svg.iter()])

    def test_artwork_and_type_are_served_from_the_site(self):
        for sheet in (SITE / "assets").glob("*.css"):
            sources = re.findall(r"url\(([^)]+)\)", sheet.read_text(encoding="utf-8"))
            for source in sources:
                with self.subTest(sheet=sheet.name, source=source):
                    asset = sheet.parent / source.strip("\"'")
                    self.assertTrue(asset.is_file())
                    if asset.suffix == ".svg":
                        ElementTree.parse(asset)
                    elif asset.suffix == ".woff2":
                        self.assertEqual(asset.read_bytes()[:4], b"wOF2")

    def test_benchmark_summary_matches_the_published_incident_snapshot(self):
        # 21 Dec 2026 archive at https://sisyphus-redos.vercel.app/benchmarks.json
        rows = Page("/benchmarks/").attributes("tr")
        results = [row["data-outcome"] for row in rows if "data-outcome" in row]
        self.assertCountEqual(results, ["POLYNOMIAL"] * 13 + ["EXPONENTIAL"] * 3 + ["REJECTED"] * 6)
