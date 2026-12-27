import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import english_content
import generate_home_canvas as canvas
import generate_telegram_seo as blog


class EnglishContentTests(unittest.TestCase):
    def test_release_merges_only_current_sources_and_preserves_live_data(self):
        def post(number, text, en=None):
            data = {"id": number, "text": text}
            if en:
                data["translations"] = {"en": en}
            return data

        old = {"text": "Release", "translatedAt": "2026-10-10"}
        newer = {"text": "Newer", "translatedAt": "2026-11-11"}
        entries = english_content.translations([post(i, "Текст", old) for i in range(4)], "posts")
        live = [post(0, "Текст"), post(1, "Правка"), post(2, "Текст", newer), post(4, "Новый")]
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            snapshot = root / ".english.json"
            snapshot.write_text(json.dumps({"posts": entries}))
            source = root / "posts.json"
            source.write_text(json.dumps({"posts": live}))
            directory = root / "en/screenshots"
            directory.mkdir(parents=True)
            with patch.object(english_content, "ROOT", root), patch.object(english_content, "SNAPSHOT", snapshot):
                result = english_content.read_manifest(source, "posts")
                attribute = english_content.feed_attribute(directory, "posts", result)
            self.assertEqual([item["id"] for item in result], [0, 1, 2, 4])
            self.assertEqual(result[0]["translations"]["en"], old)
            self.assertNotIn("translations", result[1])
            self.assertEqual(result[2]["translations"]["en"], newer)
            self.assertNotIn("translations", result[3])
            self.assertEqual(json.loads(source.read_text())["posts"], live)
            self.assertEqual(attribute, ' data-feed-src="/en/screenshots/posts.json"')
            self.assertEqual(json.loads((directory / "posts.json").read_text())["posts"], result)

    def test_multiline_links_survive_generation(self):
        link = {"text": "Article", "type": "text_link", "href": "https://example.com/"}
        translation = {"text": "Title\n\nArticle", "entities": [{"text": "Title\n\n"}, link]}
        rendered = blog.render_rich_text({"translations": {"en": translation}}, "en")
        self.assertIn('Title\n\n<a href="https://example.com/"', rendered)

    def test_rich_inline_translation_keeps_spaces(self):
        rich = {"blocks": [{"type": "paragraph", "text": ["A ", {"type": "bold", "text": "new"}, " idea"]}]}
        post = {"richContent": {"blocks": []}, "translations": {"en": {"text": "A new idea", "richContent": rich}}}
        self.assertIn("A <strong>new</strong> idea", blog.render_rich_message(blog.post_rich_content(post, "en"), post, "en"))

    def test_film_and_place_on_canvas(self):
        photo = {"technical": {"cameraLine": "Leica M6 — плёнка", "lensLine": "Плёночная фотография"},
                 "location": {"label": "Москва"}, "translations": {"en": {"locationLabel": "Moscow"}}}
        self.assertEqual(canvas.photo_title(photo, "en"), "Leica M6 — film · Film photograph · Moscow")
        self.assertEqual(canvas.photo_title(photo, "ru"), "Leica M6 — плёнка · Плёночная фотография · Москва")
