import importlib.util
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

import generate_photo_seo
import publish_markdown as markdown


class MarkdownPublicationTests(unittest.TestCase):
    def test_collector_landing_is_separate_from_download_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "release"
            shared = Path(directory) / "shared"
            shared.mkdir()
            (shared / "index.html").write_text("Installer")
            (root / "en").mkdir(parents=True)
            (root / "collector").symlink_to(shared, target_is_directory=True)
            (root / "llms.txt").write_text("[Collector](https://tomilov.com/collector.md)")
            (root / "about.md").write_text("# About")
            source = "<head></head><main><h1>Collector</h1><a href='/collector/'>Install</a></main>"
            routes = {"/collector": "collector.html", "/en/collector": "en/collector.html"}
            for name in routes.values():
                (root / name).write_text(source)
            sitemap = ET.fromstring(generate_photo_seo.render_sitemap([], []))
            urls = [loc.text for loc in sitemap.findall("{*}url/{*}loc") if "collector" in loc.text]
            self.assertCountEqual(urls, [markdown.SITE + path for path in routes])
            index = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{}</urlset>'
            entries = "".join(f"<url><loc>{url}</loc></url>" for url in urls)
            (root / "sitemap.xml").write_text(index.format(entries))
            markdown.publish_site(root)
            markdown.publish_site(root)
            for route, name in routes.items():
                html = (root / name).read_text()
                self.assertEqual(html.count(f'type="text/markdown" href="{route}.md"'), 1)
                self.assertTrue((root / name).with_suffix(".md").read_text().endswith(f"<{markdown.SITE}{route}>\n"))

            for path in ("/collector/", "/collector/releases/123/", "/en/collector/"):
                with self.subTest(path=path):
                    (root / "sitemap.xml").write_text(index.format(f"<url><loc>{markdown.SITE}{path}</loc></url>"))
                    with self.assertRaisesRegex(ValueError, "Unexpected sitemap path"):
                        markdown.publish_site(root)
            with self.assertRaises(ValueError):
                markdown.write_page(root / "collector/index.html", source, root)
            self.assertTrue((root / "collector").is_symlink())
            self.assertEqual(list(shared.iterdir()), [shared / "index.html"])
            self.assertEqual((shared / "index.html").read_text(), "Installer")

    def test_site_checker_resolves_only_the_two_landing_pages_as_files(self):
        spec = importlib.util.spec_from_file_location("check_site", Path(__file__).with_name("check-site.py"))
        checker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)
        page = checker.ROOT / "collector.html"
        self.assertEqual(checker.local_target("/collector", page), page)
        self.assertEqual(checker.local_target("https://tomilov.com/en/collector#faq", page),
                         checker.ROOT / "en/collector.html")
        self.assertIsNone(checker.local_target("/collector/", page))

    def test_blog_keeps_paragraphs_and_video_link(self):
        source = """<main><h1>Blog</h1>
            <div class="screenshot-text">Go to <a href="/reference">this page</a>!

Second paragraph</div>
            <a data-feed-video href="/movie.mp4" aria-label="Watch video"><img src="/poster.webp"></a></main>"""
        output = markdown.render_page(source, "/screenshots/")
        self.assertIn("Go to [this page](https://tomilov.com/reference)!\n\nSecond paragraph", output)
        self.assertIn("[Watch video](https://tomilov.com/movie.mp4)", output)
        self.assertNotIn("poster.webp", output)

    def test_content_keeps_media_links_tables_and_code(self):
        html = """<html><head><title>Site</title></head><body><main>
            <nav><a href="/">Navigation</a></nav>
            <article><h1>Post</h1><p>A <a href="../posts/">link</a> and <strong>a detail</strong>.</p>
            <img src="/image.jpg" alt="Public picture">
            <table><thead><tr><th>One</th><th>Two</th></tr></thead>
            <tbody><tr><td>A</td><td>B | C</td></tr></tbody></table>
            <pre><code>one


two</code></pre><script>boilerplate()</script></article>
            </main></body></html>"""
        output = markdown.render_page(html, "/screenshots/10/")
        self.assertTrue(output.startswith("# Post\n\n"))
        self.assertIn("[link](https://tomilov.com/screenshots/posts/)", output)
        self.assertIn("![Public picture](https://tomilov.com/image.jpg)", output)
        self.assertIn("| One | Two |\n| --- | --- |\n| A | B \\| C |", output)
        self.assertIn("```\none\n\n\ntwo\n```", output)
        self.assertNotIn("boilerplate", output)
        self.assertNotIn("Navigation", output)

    def test_live_update_replaces_the_pair_and_removes_stale_markdown(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / "screenshots/10/index.html"
            page.parent.mkdir(parents=True)
            source = "<html><head></head><body><main><h1>Post</h1></main></body></html>"
            alternate = page.parent.with_name("10.md")
            markdown.write_page(page, source, root)
            self.assertFalse(alternate.exists())

            (root / markdown.READY).touch()
            markdown.write_page(page, source, root)
            updated = page.read_text().replace("Post", "Updated post")
            markdown.write_page(page, updated, root)
            self.assertEqual(page.read_text().count('type="text/markdown"'), 1)
            self.assertTrue(alternate.read_text().startswith("# Updated post"))

            markdown.remove_page(page.parent, root)
            self.assertFalse(alternate.exists())


if __name__ == "__main__":
    unittest.main()
