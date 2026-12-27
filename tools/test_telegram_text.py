import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_telegram_seo as seo
from telegram_live_importer import normalize_entities


class RenderedText(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.text = ""
        self.links = []
        self.feed(source)
        self.close()

    def handle_data(self, data):
        self.text += data

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs)["href"])


class TelegramTextTests(unittest.TestCase):
    def test_import_keeps_nested_link_once_in_utf16_text(self):
        text = "🎧 сайт\n\nЕщё"
        link = {"type": "text_link", "offset": 3, "length": 4, "url": "https://example.org/"}
        bold = {"type": "bold", "offset": 0, "length": 12}
        italic = {"type": "italic", "offset": 4, "length": 2}
        for entities in ([bold, link, italic], [italic, link, bold]):
            chunks = normalize_entities(text, entities)
            self.assertEqual([item["text"] for item in chunks], ["🎧 ", "сайт", "\n\nЕщё"])
            self.assertEqual(chunks[1]["href"], link["url"])

    def test_import_keeps_raw_url_when_also_formatted(self):
        text = "https://example.org"
        entities = [{"type": kind, "offset": 0, "length": len(text)} for kind in ("url", "bold")]
        self.assertEqual(normalize_entities(text, entities), [{"type": "text_link", "text": text, "href": text}])

    def test_legacy_overlaps_are_repaired_only_if_text_matches(self):
        link = {"type": "text_link", "text": "хаб", "href": "https://example.org/?a=b&c=d"}
        bold = {"type": "bold", "text": "хаб"}
        for pair in ([bold, link], [link, bold]):
            for text in ("хаб", "хабхаб"):
                result = RenderedText(seo.render_rich_text({"text": text, "entities": pair}))
                self.assertEqual(result.text, text)
                self.assertEqual(result.links, [link["href"]])
        mismatched = {"text": "хаб\n\n<обновлён>", "entities": [link, bold]}
        self.assertEqual(seo.render_rich_text(mismatched), "хаб\n\n&lt;обновлён&gt;")

    def test_imported_filename_is_not_a_relative_link(self):
        entity = {"type": "text_link", "text": "Readme.md", "href": "Readme.md"}
        self.assertEqual(seo.render_rich_text({"text": "Readme.md", "entities": [entity]}), "Readme.md")

    def test_archive_preserves_paragraphs_and_links_in_both_languages(self):
        posts = json.loads(seo.POSTS_JSON_PATH.read_text(encoding="utf-8"))["posts"]
        self.assertTrue(posts)
        for post in posts:
            for lang in ("ru", "en"):
                if seo.post_rich_content(post, lang):
                    continue
                with self.subTest(post=post["id"], lang=lang):
                    translation = (post.get("translations") or {}).get(lang) or {}
                    source = translation if (translation.get("text") or "").strip() else post
                    links = []
                    for entity in source.get("entities") or []:
                        href = entity.get("text") if entity["type"] == "link" else entity.get("href")
                        if re.match(r"^(https?://|mailto:|tel:|tg://)", href or "", re.I):
                            links.append(href)
                    result = RenderedText(seo.render_rich_text(post, lang))
                    self.assertEqual(result.links, links)
                    self.assertEqual(re.sub(r"[ \t]+$", "", result.text, flags=re.M),
                                     re.sub(r"[ \t]+$", "", source.get("text") or "", flags=re.M))


if __name__ == "__main__":
    unittest.main()
