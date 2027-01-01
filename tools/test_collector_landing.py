"""Regression checks for the two static Collector landing pages."""

import hashlib
import re
import unittest
from urllib.parse import urlsplit

from publish_markdown import Element, Page, ROOT, SITE


ROUTES = {"ru": "/collector", "en": "/en/collector"}


def elements(node):
    yield node
    for child in node.children:
        if isinstance(child, Element):
            yield from elements(child)


def by_class(nodes, name):
    return [n for n in nodes if name in n.attrs.get("class", "").split()]


class CollectorLandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {}
        for lang, route in ROUTES.items():
            html = (ROOT / (route.lstrip("/") + ".html")).read_text(encoding="utf-8")
            cls.pages[lang] = html, list(elements(Page(html).root))

    def test_theme_inheritance_and_stylesheet_version(self):
        css = (ROOT / "assets/css/collector.css").read_bytes()
        # A forced scheme on a demo also overrides light-dark() on every child.
        forced = re.compile(r"\bcolor-scheme\s*:\s*(?:only\s+)?(?:light|dark)\s*(?:!important\s*)?[;}]", re.I)
        self.assertNotRegex(css.decode("utf-8"), forced)
        revision = hashlib.sha256(css).hexdigest()[:12]
        for lang, (html, nodes) in self.pages.items():
            with self.subTest(lang=lang):
                self.assertNotRegex(html, forced)
                links = [n.attrs.get("href") for n in nodes if n.attrs.get("rel") == "stylesheet"]
                self.assertIn(f"/assets/css/collector.css?v={revision}", links)

    def test_language_and_download_routes(self):
        for lang, (html, nodes) in self.pages.items():
            with self.subTest(lang=lang):
                root = nodes[0]
                self.assertEqual(root.find("html").attrs["lang"].split("-")[0], lang)
                self.assertEqual(root.find("main").attrs["data-page-lang"], lang)
                self.assertEqual(bool(re.search("[А-Яа-яЁё]", root.find("h1").text())), lang == "ru")
                links = [n.attrs for n in nodes if n.tag == "a"]
                switch = [a for a in links if "data-language-link" in a]
                self.assertEqual({a["data-lang"]: a["href"] for a in switch}, ROUTES)
                self.assertEqual([a["data-lang"] for a in switch if a.get("aria-current") == "true"], [lang])
                canonical = [n.attrs["href"] for n in nodes if n.attrs.get("rel") == "canonical"]
                self.assertEqual(canonical, [SITE + ROUTES[lang]])
                cta = by_class(nodes, "full-cta")
                self.assertEqual([(n.tag, n.attrs["href"]) for n in cta], [("a", "#co-end")])
                self.assertEqual([a["href"] for a in links if "data-get" in a], ["/collector/"] * 2)
                self.assertNotRegex(html, r"(?i)file://|/Users/|/tmp/|;base64,")
                # Only the two fallback links may address the independent release store.
                release_refs = [value for n in nodes for key, value in n.attrs.items()
                                if key in ("src", "href") and re.match(r"^/(?:en/)?collector/", urlsplit(value).path)]
                self.assertEqual(release_refs, ["/collector/"] * 2)

    def test_sections_and_shared_assets(self):
        signatures = []
        for lang, (_, nodes) in self.pages.items():
            with self.subTest(lang=lang):
                ids = {n.attrs["id"]: n for n in nodes if "id" in n.attrs}
                self.assertTrue({"co-finder", "co-search", "co-boards", "co-mcp", "co-end"} <= ids.keys())
                self.assertEqual([n.tag for n in by_class(nodes, "co-source-name")], ["button"] * 4)
                self.assertEqual(len(by_class(nodes, "bd-set")), 3)
                self.assertEqual(sum(n.attrs.get("aria-controls") == "mc-example" for n in nodes), 3)
                faq = list(elements(ids["co-faq"]))
                self.assertFalse(any(n.tag == "details" or "hidden" in n.attrs for n in faq))
                questions = [n for n in faq if n.tag == "article"]
                self.assertTrue(questions)
                for item in questions:
                    self.assertTrue(item.find("h3").text().strip() and item.find("p").text().strip())
                scripts = [n.attrs["src"] for n in nodes if n.tag == "script" and "src" in n.attrs]
                styles = [n.attrs["href"] for n in nodes if n.attrs.get("rel") == "stylesheet"]
                for refs, suffix in ((scripts, ".js"), (styles, ".css")):
                    self.assertTrue(any(urlsplit(r).path.endswith("/collector" + suffix) for r in refs))
                images = [(n.attrs["data-art"], n.attrs["src"]) for n in nodes if "data-art" in n.attrs]
                signatures.append((scripts, styles, list(ids), len(questions), images))
        if len(signatures) == 2:
            self.assertEqual(signatures[0], signatures[1])

    def test_preview_loading_and_budgets(self):
        for lang, (_, nodes) in self.pages.items():
            with self.subTest(lang=lang):
                all_files, eager = set(), set()
                loading = "eager"
                for node in nodes:
                    attrs = node.attrs
                    if attrs.get("id") == "co-finder":
                        loading = "lazy"
                    if "data-art" not in attrs:
                        continue
                    self.assertEqual(node.tag, "img")
                    self.assertIn("alt", attrs)
                    for attr in ("width", "height"):
                        self.assertRegex(attrs[attr], r"^[1-9]\d*$")
                    self.assertEqual(attrs["loading"], loading, attrs["src"])
                    self.assertRegex(attrs["src"], r"^/assets/collector/[\w.-]+$")
                    path = ROOT / attrs["src"].lstrip("/")
                    self.assertTrue(path.is_file() and path.stat().st_size, path)
                    all_files.add(path)
                    if loading == "eager":
                        eager.add(path)
                self.assertTrue(eager and all_files - eager)
                self.assertLessEqual(sum(p.stat().st_size for p in eager), 140_000)
                self.assertLessEqual(sum(p.stat().st_size for p in all_files), 600_000)
