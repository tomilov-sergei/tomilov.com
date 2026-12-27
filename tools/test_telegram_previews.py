import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import telegram_previews as previews
import telegram_live_importer as importer


class TelegramPreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for key, path in (("OUTPUT", self.root / "webp"), ("CATALOG", self.root / "index.json")):
            patch = mock.patch.object(previews, key, path)
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_visible_photos_and_missing_posters_need_backfill(self):
        photo = {"type": "photo", "width": 320, "height": 900}
        missing = {"type": "animation", "src": "/assets/telegram/video.mp4"}
        existing = {"type": "video", "poster": "/assets/telegram/poster.jpg"}
        posts = [{"media": [existing, photo, missing, photo, photo]}]
        self.assertEqual(previews.variants(photo), {"240": 240, "480": 480})
        self.assertEqual(list(previews.candidates(posts)), [photo, missing, photo])

    def test_backfill_is_in_memory_only_and_preserves_video_layout(self):
        src = "/assets/telegram/live/video.mp4"
        previews.CATALOG.write_text(json.dumps({src: {"poster": "a" * 64}}))
        media = {"type": "video", "src": src}
        posts = [{"media": [media], "richContent": {"blocks": [{"media": media.copy()}]}}]
        previews.attach(posts)
        self.assertEqual(media["src"], src)
        self.assertNotIn("poster", media)
        self.assertEqual(media["feedPoster"], previews.PREFIX + "a" * 64 + ".webp")
        self.assertEqual(posts[0]["richContent"]["blocks"][0]["media"], media)

    def test_encoder_keeps_input_and_publishes_all_outputs_by_digest(self):
        original = self.root / "image.jpg"
        original.write_bytes(b"untouched")

        def fake_encoder(command, **kwargs):
            for name in command:
                if name.endswith(".webp"):
                    Path(name).write_bytes(b"RIFF....WEBP" + Path(name).stem.encode())

        with mock.patch.object(previews.subprocess, "run", side_effect=fake_encoder):
            media = previews.import_previews(original, "photo")
        self.assertEqual(original.read_bytes(), b"untouched")
        self.assertEqual(list(media["canvasPreviews"]), ["240", "480", "960"])
        posts = [{"media": [media]}]
        self.assertEqual(previews.verify({}, posts), 3)
        file = next(previews.OUTPUT.glob("*.webp"))
        file.write_bytes(b"wrong content")
        with self.assertRaises(ValueError):
            previews.verify({}, posts)
        file.unlink()
        with self.assertRaises(ValueError):
            previews.verify({}, posts)

    def test_black_intro_falls_back_to_first_frame_when_no_visible_frame_is_found(self):
        filters = []

        def fake_encoder(command, **kwargs):
            filters.append(command[command.index("-vf") + 1])
            if "blackframe" not in filters[-1]:
                Path(command[-1]).write_bytes(b"RIFF....WEBPposter")

        with mock.patch.object(previews.subprocess, "run", side_effect=fake_encoder):
            media = previews.import_previews("recording.mp4", "video")
        self.assertEqual(len(filters), 2)
        self.assertIn("blackframe", filters[0])
        self.assertNotIn("blackframe", filters[1])
        self.assertIn("feedPoster", media)
        self.assertEqual(previews.verify({}, [{"media": [media]}]), 1)

    def test_failure_does_not_publish_partial_data(self):
        with mock.patch.object(previews.subprocess, "run", side_effect=OSError):
            self.assertEqual(previews.import_previews("input", "video"), {})
        self.assertEqual(list(previews.OUTPUT.iterdir()), [])

    def test_local_import_gets_previews_before_bot_cache_cleanup(self):
        original = self.root / "photo.jpg"
        original.write_bytes(b"pixels")
        entry = importer.media_entry({"file_id": "test"}, "photo")
        fields = {"canvasPreviews": {"240": previews.PREFIX + "b" * 64 + ".webp"}}
        with (mock.patch.object(importer.CONFIG, "bot_api_local_mode", True),
              mock.patch.object(importer, "get_telegram_file", return_value={"file_path": str(original)}),
              mock.patch.object(importer, "upload_file_to_s3", return_value="verified"),
              mock.patch.object(previews, "import_previews", return_value=fields) as make,
              mock.patch.object(importer, "cleanup_verified_local_file") as cleanup):
            result = importer.download_message_media({"message_id": 1, "date": 1}, [entry], {})
        self.assertEqual(result[0]["canvasPreviews"], fields["canvasPreviews"])
        make.assert_called_once_with(original, "photo")
        cleanup.assert_called_once_with(original, "verified", 6)


if __name__ == "__main__":
    unittest.main()
