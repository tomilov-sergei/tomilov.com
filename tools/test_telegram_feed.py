import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_telegram_seo as blog


def post(number):
    return {
        "id": str(number), "date": "2026-07-21T19:04:56Z",
        "telegramUrl": f"https://t.me/screenshot_of_the_day/{number}",
        "text": f"Фото {number}", "entities": [{"text": "Фото", "href": "https://example.com/ru"}],
        "translations": {"en": {
            "text": f"Photo {number}", "entities": [{"text": "Photo", "href": "https://example.com/en"}],
        }},
    }


class TelegramFeedTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.posts = [post(number) for number in range(25)]

    def part(self, name, version):
        data = json.loads((self.directory / "feed" / f"{name}.json").read_text())
        self.assertEqual(data["part"], name)
        self.assertEqual(data["version"], version)
        return data["items"]

    def test_static_first_page_and_localized_chunks(self):
        for lang in ("ru", "en"):
            version = blog.write_feed_data(self.directory, self.posts, lang)
            page = blog.render_screenshots_page(self.posts, lang, version)
            self.assertIn(f'data-feed-version="{version}"', page)
            self.assertIn('data-post-count="25"', page)
            self.assertEqual(page.count('<article class="screenshot-post'), 12)
            self.assertNotIn("posts.json", page)
            self.assertFalse((self.directory / "feed/0.json").exists())
            expected = [blog.render_feed_post(item, lang) for item in self.posts]
            self.assertIn(expected[0], page)
            self.assertIn(expected[11], page)
            self.assertNotIn(expected[12], page)
            self.assertEqual(self.part("1", version) + self.part("2", version), expected[12:])
            self.assertEqual(self.part("topics", version), ["photos"] * 25)
            label = "фото" if lang == "ru" else "photo"
            self.assertEqual(self.part("search", version)[24], f"{label} 24 https://example.com/{lang}")

    def test_snapshot_covers_first_page_order_and_content(self):
        def publish():
            return blog.write_feed_data(self.directory, self.posts, "ru")

        first = publish()
        self.assertEqual(first, publish())
        self.posts[0]["text"] += "!"
        edited = publish()
        self.assertNotEqual(first, edited)
        self.assertEqual(len(self.part("1", edited)), 12)
        self.posts.reverse()
        self.assertNotEqual(edited, publish())
        self.posts.pop()
        publish()
        self.assertFalse((self.directory / "feed/2.json").exists())

    def test_nested_video_preview_defers_playback_and_preserves_links(self):
        item = post(8)
        media = {"type": "animation", "src": "/assets/telegram/video.mp4", "width": 1280, "height": 720}
        item["media"] = [media]
        item["richContent"] = {"blocks": [{
            "type": "details", "summary": "Подробнее", "blocks": [
                {"type": "paragraph", "text": {"type": "url", "text": "Фото", "url": "https://example.com/path"}},
                {"type": "video", "media": media},
            ],
        }]}
        self.assertIn("https://example.com/path", blog.search_text(item, "ru"))
        for key in (None, "feedPoster", "poster"):
            if key:
                media[key] = f"/assets/tg-previews/{key}.webp"
            card = blog.render_feed_post(item)
            self.assertEqual(card.count("data-feed-video"), 1)
            self.assertIn('aria-label="Смотреть видео"', card)
            self.assertIn("data-animation", card)
            self.assertIn("aspect-ratio: 1280 / 720", card)
            self.assertNotIn("<video", card)
            self.assertNotIn("#t=", card)
            self.assertIn("/video.mp4", card)
            if key:
                self.assertIn(f'/{key}.webp" loading="lazy"', card)
                self.assertIn(f'poster="{media[key]}"', blog.render_static_post(item))

    def test_portrait_photo_keeps_keyboard_link_and_size(self):
        item = post(7)
        item["media"] = [{"type": "photo", "src": "/images/p.jpg", "width": 600, "height": 800}]
        card = blog.render_feed_post(item, "en")
        self.assertIn("has-single-portrait", card)
        self.assertIn('data-screenshot-image href="/images/p.jpg"', card)
        self.assertIn('loading="lazy"', card)
        self.assertIn('href="/en/screenshots/7/"', card)


if __name__ == "__main__":
    unittest.main()
