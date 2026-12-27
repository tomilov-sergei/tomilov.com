#!/usr/bin/env python3

import importlib.util
import hashlib
import json
import media_storage
import telegram_previews
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent


class Config:
    port = int(os.environ.get("PORT", "8787"))
    webhook_path = os.environ.get("TELEGRAM_WEBHOOK_PATH", "/telegram/webhook")
    webhook_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    bot_api_base_url = os.environ.get("TELEGRAM_BOT_API_BASE_URL", "https://api.telegram.org").rstrip("/")
    bot_file_base_url = os.environ.get("TELEGRAM_BOT_FILE_BASE_URL", "https://api.telegram.org/file").rstrip("/")
    bot_api_local_mode = os.environ.get("TELEGRAM_BOT_API_LOCAL_MODE", "0") == "1"
    channel_username = os.environ.get("TELEGRAM_CHANNEL_USERNAME", "screenshot_of_the_day")
    channel_id = os.environ.get("TELEGRAM_CHANNEL_ID", "")
    posts_json_path = Path(os.environ.get("POSTS_JSON_PATH", ROOT_DIR / "assets/telegram/posts.json")).resolve()
    data_dir = Path(os.environ.get("TELEGRAM_LIVE_DATA_DIR", ROOT_DIR / ".telegram-live")).resolve()
    s3_bucket = os.environ.get("S3_BUCKET", "")
    s3_endpoint = os.environ.get("S3_ENDPOINT", "https://s3.twcstorage.ru")
    s3_region = os.environ.get("S3_REGION", "ru-1")
    s3_prefix = os.environ.get("S3_PREFIX", "assets/telegram").strip("/")
    s3_acl = os.environ.get("S3_ACL", "public-read")
    s3_access_key = os.environ.get("S3_ACCESS_KEY", "")
    s3_secret_access_key = os.environ.get("S3_SECRET_ACCESS_KEY", "")
    upload_posts_json_to_s3 = os.environ.get("UPLOAD_POSTS_JSON_TO_S3", "1") != "0"
    seo_generator_path = Path(os.environ.get("TELEGRAM_SEO_GENERATOR_PATH", ROOT_DIR / "tools/generate_telegram_seo.py")).resolve()


CONFIG = Config()
UPDATE_QUEUE = queue.Queue()
WORKER_STATE = {"lastError": None, "retrySeconds": 0}
PERSIST_LOCK = threading.Lock()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--process-update":
        process_update(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
        return

    (CONFIG.data_dir / "inbox").mkdir(parents=True, exist_ok=True)
    worker = threading.Thread(target=worker_loop, daemon=True)
    worker.start()

    server = ThreadingHTTPServer(("127.0.0.1", CONFIG.port), WebhookHandler)
    print(f"Telegram live importer listening on 127.0.0.1:{CONFIG.port}{CONFIG.webhook_path}", flush=True)
    server.serve_forever()


class WebhookHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            health = health_status()
            self.send_json(200 if health["ok"] else 503, health)
            return

        self.send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path != CONFIG.webhook_path:
            self.send_json(404, {"ok": False, "error": "not_found"})
            return

        if CONFIG.webhook_secret and self.headers.get("X-Telegram-Bot-Api-Secret-Token") != CONFIG.webhook_secret:
            self.send_json(401, {"ok": False, "error": "bad_secret"})
            return

        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 5 * 1024 * 1024:
                raise ValueError("request body is too large")

            update = json.loads(self.rfile.read(size).decode("utf-8"))
            persist_update(update)
            self.send_json(200, {"ok": True})
        except Exception as error:
            print(type(error).__name__, file=sys.stderr, flush=True)
            self.send_json(400, {"ok": False, "error": "bad_request"})

    def log_message(self, format, *args):
        return

    def send_json(self, status, payload):
        body = f"{json.dumps(payload)}\n".encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def health_status():
    ages = []
    for path in (CONFIG.data_dir / "pending").glob("*.json"):
        try:
            ages.append(time.time() - path.stat().st_mtime)
        except FileNotFoundError:
            pass
    oldest = int(max(ages, default=0))
    failure_path = CONFIG.data_dir / "last-error.json"
    last_failure = json.loads(failure_path.read_text()) if failure_path.exists() else {}
    return {"ok": oldest <= 900 and not WORKER_STATE["lastError"],
            "pending": len(ages), "oldestPendingSeconds": oldest, "lastFailure": last_failure, "s3": dict(media_storage.TRANSFER_STATS), **WORKER_STATE}


def process_pending_once():
    pending = CONFIG.data_dir / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    for path in sorted(pending.glob("*.json"), key=lambda p: int(p.stem)):
        completed = CONFIG.data_dir / "completed" / path.name
        # Recovery after completion was durable but unlink was interrupted.
        if completed.exists():
            path.unlink()
            continue
        update = json.loads(path.read_text())
        archive = CONFIG.data_dir / "inbox" / path.name
        if not archive.exists():
            media_storage.atomic_json(archive, update)
        WORKER_STATE["updateId"] = update["update_id"]
        process_update(update)
        with PERSIST_LOCK:
            media_storage.atomic_json(completed, {"update_id": update["update_id"]})
            path.unlink()
        WORKER_STATE.update(stage="idle", lastError=None, retrySeconds=0, lastCompletedUpdate=update["update_id"])
        print(f"Telegram completed update={update['update_id']}", flush=True)


def worker_loop():
    failures = 0
    while True:
        try:
            process_pending_once()
        except Exception as error:
            failures = min(failures + 1, 6)
            delay = min(30 * 2 ** (failures - 1), 900)
            WORKER_STATE.update(lastError=type(error).__name__, retrySeconds=delay)
            try:
                media_storage.atomic_json(CONFIG.data_dir / "last-error.json", {
                    "id": str(time.time_ns()), "occurredAt": int(time.time()),
                    "errorType": type(error).__name__, "updateId": WORKER_STATE.get("updateId"),
                    "stage": WORKER_STATE.get("stage")})
            except OSError:
                print("Telegram error checkpoint unavailable", file=sys.stderr, flush=True)
            print(f"Telegram pending retry: {type(error).__name__} "
                  f"update={WORKER_STATE.get('updateId')} retrySeconds={delay}", file=sys.stderr, flush=True)
            time.sleep(delay)
        else:
            failures = 0
            WORKER_STATE.update(lastError=None, retrySeconds=0)
            time.sleep(1)


def process_update(update):
    message = update.get("channel_post") or update.get("edited_channel_post")

    if not message or not is_target_channel(message.get("chat", {})):
        return

    # Persist publication boundaries so a late SEO failure never repeats media
    # transfer or manifest publication. Bind state to the exact incoming event.
    fingerprint = hashlib.sha256(json.dumps(update, sort_keys=True).encode()).hexdigest()
    checkpoint = CONFIG.data_dir / "progress" / f"{update['update_id']}.json"
    state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {"fingerprint": fingerprint}
    if state["fingerprint"] != fingerprint:
        raise RuntimeError("Update checkpoint/payload mismatch")
    if "prepared" not in state:
        WORKER_STATE["stage"] = "media"
        db = read_posts_json()
        missing_before = len(db.setdefault("missing", []))
        rich_content = get_message_rich_content(message, db)
        media = collect_rich_media(rich_content) if rich_content else get_message_media(message, db)
        if len(db["missing"]) != missing_before:
            raise RuntimeError("Media upload incomplete; update retained for retry")
        text = get_message_text(message)
        if not text.strip() and not media and not rich_content:
            return
        state["prepared"] = {"text": text, "media": media, "rich_content": rich_content,
                             "importedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        media_storage.atomic_json(checkpoint, state)
    if "manifest" not in state:
        WORKER_STATE["stage"] = "manifest"
        db = read_posts_json()
        prepared = state["prepared"]
        upsert_post(db, message, prepared["text"], prepared["media"], prepared["rich_content"],
                    bool(update.get("edited_channel_post")))
        db["importedAt"] = prepared["importedAt"]
        write_posts_json(db)
        state["manifest"] = media_storage.sha256_file(CONFIG.posts_json_path)
        media_storage.atomic_json(checkpoint, state)
    if media_storage.sha256_file(CONFIG.posts_json_path) != state["manifest"]:
        raise RuntimeError("Manifest changed outside pending update; operator review required")
    if not state.get("published"):
        WORKER_STATE["stage"] = "publish"
        if CONFIG.upload_posts_json_to_s3:
            upload_posts_json_to_s3()
        state["published"] = True
        media_storage.atomic_json(checkpoint, state)
    WORKER_STATE["stage"] = "seo"
    regenerate_seo_pages()


def upsert_post(db, message, text, media, rich_content, is_edit):
    message_id = message["message_id"]
    media_group_id = message.get("media_group_id")
    post = find_post(db["posts"], message_id, media_group_id)

    if not post:
        post = {
            "id": str(message_id),
            "messageIds": [],
            "mediaGroupId": media_group_id,
            "telegramUrl": f"https://t.me/{CONFIG.channel_username}/{message_id}",
            "date": iso_from_unix(message["date"]),
            "dateUnixtime": message["date"],
            "edited": None,
            "text": "",
            "entities": [],
            "richContent": None,
            "media": [],
            "reactions": [],
        }
        db["posts"].append(post)

    if message_id not in post["messageIds"]:
        post["messageIds"].append(message_id)
        post["messageIds"].sort()

    if media_group_id and not post.get("mediaGroupId"):
        post["mediaGroupId"] = media_group_id

    first_message_id = post["messageIds"][0]
    post["id"] = str(first_message_id)
    post["telegramUrl"] = f"https://t.me/{CONFIG.channel_username}/{first_message_id}"

    if rich_content is not None:
        post["text"] = text
        post["entities"] = []
        post["richContent"] = rich_content
    elif text.strip() or is_edit:
        post["text"] = text
        post["entities"] = normalize_entities(text, message.get("caption_entities") or message.get("entities") or [])
        post["richContent"] = None

    if media or rich_content is not None:
        post["media"] = [item for item in post["media"] if item.get("sourceMessageId") != message_id]
        post["media"].extend(media)
        post["media"].sort(key=lambda item: (item.get("sourceMessageId", 0), item.get("sourceBlockPath", "")))

    if is_edit:
        post["edited"] = iso_from_unix(message.get("edit_date", int(time.time())))

    db["posts"].sort(key=lambda item: item.get("dateUnixtime", 0), reverse=True)
    db["importedAt"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def find_post(posts, message_id, media_group_id):
    if media_group_id:
        for post in posts:
            if post.get("mediaGroupId") == media_group_id:
                return post

    for post in posts:
        if message_id in post.get("messageIds", []):
            return post

    return None


def get_message_media(message, db):
    entries = []

    if message.get("photo"):
        photo = max(message["photo"], key=photo_size_score)
        entries.append(media_entry(photo, "photo"))

    if message.get("video"):
        entries.append(media_entry(message["video"], "video"))

    if message.get("animation"):
        entries.append(media_entry(message["animation"], "animation"))

    if message.get("audio"):
        entries.append(media_entry(message["audio"], "audio"))

    if message.get("voice"):
        entries.append(media_entry(message["voice"], "voice_note"))

    if message.get("sticker"):
        sticker_type = "video" if message["sticker"].get("is_video") else "sticker"
        entries.append(media_entry(message["sticker"], sticker_type))

    if message.get("document"):
        document = message["document"]
        # Telegram exposes animation as document too for compatibility. Dedup
        # only by Telegram identity; equal filename/size is not evidence.
        duplicate = any(
            (document.get("file_unique_id") and document["file_unique_id"] == entry["telegram_file"].get("file_unique_id"))
            or (document.get("file_id") and document["file_id"] == entry["telegram_file"].get("file_id"))
            for entry in entries)
        if not duplicate:
            entries.append(media_entry(document, media_type_from_mime(document.get("mime_type", ""))))

    return download_message_media(message, entries, db)


def download_message_media(message, entries, db):
    """Download normalized media entries and return the public site records."""

    media = []

    for entry in entries:
        if entry["type"] == "file":
            continue

        try:
            telegram_file = get_telegram_file(entry["telegram_file"]["file_id"])
            file_path = telegram_file["file_path"]
            key = build_s3_key(message, entry, file_path)
            content_type = entry["telegram_file"].get("mime_type") or content_type_from_path(file_path)
            local_path = Path(file_path) if CONFIG.bot_api_local_mode else None

            if local_path and local_path.is_absolute() and local_path.exists():
                uploaded_size = local_path.stat().st_size
                verified_digest = upload_file_to_s3(key, local_path, content_type=content_type)
                previews = telegram_previews.import_previews(local_path, entry["type"])
                cleanup_verified_local_file(local_path, verified_digest, uploaded_size)
            else:
                if media_storage.backend() == "s3":
                    uploaded_size, previews = stream_telegram_to_s3(key, file_path, content_type, entry["type"])
                else:
                    body = download_telegram_file(file_path)
                    previews = upload_bytes_to_s3(key, body, content_type, entry["type"])
                    uploaded_size = len(body)
        except Exception as error:
            db.setdefault("missing", []).append({
                "messageId": message["message_id"],
                "fileId": entry["telegram_file"].get("file_id"),
                "type": entry["type"],
                "size": entry["size"],
                "error": type(error).__name__,
                "recordedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            })
            print(type(error).__name__, file=sys.stderr, flush=True)
            continue

        media.append({
            "type": entry["type"],
            **previews,
            "src": f"/{encode_path(key)}",
            "width": entry["width"],
            "height": entry["height"],
            "size": entry["size"] or uploaded_size,
            "mimeType": content_type,
            "duration": entry["duration"],
            "name": entry["name"] or Path(telegram_file["file_path"]).name,
            "sourceMessageId": message["message_id"],
            "sourceBlockPath": entry.get("sourceBlockPath", ""),
        })

    return media


def get_message_rich_content(message, db):
    rich_message = message.get("rich_message")

    if not isinstance(rich_message, dict):
        return None

    return {
        "blocks": [
            normalize_rich_block(block, message, db, f"{index:04d}")
            for index, block in enumerate(rich_message.get("blocks") or [])
            if isinstance(block, dict)
        ],
        "isRtl": bool(rich_message.get("is_rtl")),
    }


def normalize_rich_block(block, message, db, block_path):
    block_type = block.get("type", "")
    normalized = {"type": block_type}

    if "text" in block:
        normalized["text"] = normalize_rich_text(block.get("text"))

    if "credit" in block:
        normalized["credit"] = normalize_rich_text(block.get("credit"))

    if "caption" in block:
        normalized["caption"] = (
            normalize_rich_text(block.get("caption"))
            if block_type == "table"
            else normalize_rich_caption(block.get("caption"))
        )

    if "summary" in block:
        normalized["summary"] = normalize_rich_text(block.get("summary"))

    for key in (
        "size", "language", "expression", "name", "is_bordered", "is_striped",
        "is_open", "zoom", "width", "height", "has_spoiler",
    ):
        if key in block:
            normalized[key] = block[key]

    if block_type in {"photo", "video", "animation", "audio", "voice_note"}:
        entry = rich_media_entry(block, block_type, block_path)
        downloaded = download_message_media(message, [entry], db) if entry else []
        normalized["media"] = downloaded[0] if downloaded else None

    if isinstance(block.get("blocks"), list):
        normalized["blocks"] = [
            normalize_rich_block(child, message, db, f"{block_path}.{index:04d}")
            for index, child in enumerate(block["blocks"])
            if isinstance(child, dict)
        ]

    if isinstance(block.get("items"), list):
        normalized["items"] = [
            normalize_rich_list_item(item, message, db, f"{block_path}.item{index:04d}")
            for index, item in enumerate(block["items"])
            if isinstance(item, dict)
        ]

    if isinstance(block.get("cells"), list):
        normalized["cells"] = [
            [normalize_rich_table_cell(cell) for cell in row if isinstance(cell, dict)]
            for row in block["cells"]
            if isinstance(row, list)
        ]

    if isinstance(block.get("location"), dict):
        normalized["location"] = {
            key: block["location"][key]
            for key in ("latitude", "longitude", "horizontal_accuracy")
            if key in block["location"]
        }

    return normalized


def normalize_rich_list_item(item, message, db, block_path):
    normalized = {
        "blocks": [
            normalize_rich_block(block, message, db, f"{block_path}.{index:04d}")
            for index, block in enumerate(item.get("blocks") or [])
            if isinstance(block, dict)
        ]
    }

    for key in ("label", "has_checkbox", "is_checked", "value", "type"):
        if key in item:
            normalized[key] = item[key]

    return normalized


def normalize_rich_table_cell(cell):
    normalized = {}

    if "text" in cell:
        normalized["text"] = normalize_rich_text(cell.get("text"))

    for key in ("is_header", "colspan", "rowspan", "align", "valign"):
        if key in cell:
            normalized[key] = cell[key]

    return normalized


def normalize_rich_caption(caption):
    if not isinstance(caption, dict):
        return None

    normalized = {"text": normalize_rich_text(caption.get("text", ""))}

    if "credit" in caption:
        normalized["credit"] = normalize_rich_text(caption.get("credit"))

    return normalized


def normalize_rich_text(value):
    if isinstance(value, str):
        return value

    if isinstance(value, list):
        return [normalize_rich_text(item) for item in value]

    if not isinstance(value, dict):
        return ""

    normalized = {"type": value.get("type", "")}

    if "text" in value:
        normalized["text"] = normalize_rich_text(value.get("text"))

    for key in (
        "url", "email_address", "phone_number", "bank_card_number", "username",
        "hashtag", "cashtag", "bot_command", "name", "anchor_name", "reference_name",
        "custom_emoji_id", "alternative_text", "expression", "unix_time", "date_time_format",
    ):
        if key in value:
            normalized[key] = value[key]

    if isinstance(value.get("user"), dict) and value["user"].get("id") is not None:
        normalized["user_id"] = value["user"]["id"]

    return normalized


def rich_media_entry(block, block_type, block_path):
    field = block_type

    if block_type == "voice_note":
        field = "voice_note"

    value = block.get(field)

    if block_type == "photo" and isinstance(value, list) and value:
        value = max(value, key=photo_size_score)

    if not isinstance(value, dict):
        return None

    return media_entry(value, block_type, source_block_path=block_path)


def photo_size_score(value):
    return (
        value.get("file_size") or 0,
        (value.get("width") or 0) * (value.get("height") or 0),
    )


def collect_rich_media(rich_content):
    media = []

    def visit(blocks):
        for block in blocks or []:
            if block.get("media"):
                media.append(block["media"])
            visit(block.get("blocks"))
            for item in block.get("items") or []:
                visit(item.get("blocks"))

    visit((rich_content or {}).get("blocks"))
    return media


def media_entry(value, media_type, source_block_path=""):
    return {
        "telegram_file": value,
        "type": media_type,
        "width": value.get("width"),
        "height": value.get("height"),
        "size": value.get("file_size"),
        "duration": value.get("duration"),
        "name": value.get("file_name"),
        "sourceBlockPath": source_block_path,
    }


def get_telegram_file(file_id):
    if not CONFIG.bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to download media")

    payload = telegram_json("getFile", {"file_id": file_id})

    if not payload.get("ok"):
        raise RuntimeError(f"Telegram getFile failed: {payload}")

    return payload["result"]


def telegram_json(method, params):
    query = urllib.parse.urlencode(params)
    url = f"{CONFIG.bot_api_base_url}/bot{CONFIG.bot_token}/{method}?{query}"

    with urllib.request.urlopen(url, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def download_telegram_file(file_path):
    url = f"{CONFIG.bot_file_base_url}/bot{CONFIG.bot_token}/{file_path}"

    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def read_posts_json():
    if CONFIG.posts_json_path.exists():
        db = json.loads(CONFIG.posts_json_path.read_text(encoding="utf-8"))
        db.setdefault("posts", [])
        db.setdefault("channelUsername", CONFIG.channel_username)
        return db

    return {
        "source": "Telegram Bot API",
        "channelUsername": CONFIG.channel_username,
        "importedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "posts": [],
        "missing": [],
    }


def write_posts_json(db):
    media_storage.atomic_json(CONFIG.posts_json_path, db, mode=0o664)


def upload_posts_json_to_s3():
    upload_file_to_s3(f"{CONFIG.s3_prefix}/posts.json", CONFIG.posts_json_path)


def regenerate_seo_pages():
    if not CONFIG.seo_generator_path.exists():
        raise RuntimeError("Telegram SEO generator is unavailable")
    command = get_seo_generator_command()
    if not command:
        raise RuntimeError("Telegram SEO generator is unsupported")
    try:
        with media_storage.generation_lock():
            subprocess.run(command, cwd=ROOT_DIR, check=True, timeout=120,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        raise RuntimeError("Telegram SEO regeneration failed; retry required") from None


def get_seo_generator_command():
    suffix = CONFIG.seo_generator_path.suffix.lower()

    if suffix == ".py":
        return [sys.executable, str(CONFIG.seo_generator_path)]

    if suffix == ".mjs":
        node = shutil.which("node")

        if not node:
            print("Telegram SEO generation skipped: node was not found", file=sys.stderr, flush=True)
            return None

        return [node, str(CONFIG.seo_generator_path)]

    return None


def cleanup_verified_local_file(path, digest, size):
    """Remove only the exact downloaded file after full S3 verification.

    Bot API working-root files and temp/state trees are never eligible. TDLib's
    maintainer explicitly permits removal of downloaded files (issue #303).
    """
    root_value = os.environ.get("TELEGRAM_CACHE_ROOT")
    if not root_value:
        return False
    root = Path(root_value).resolve()
    path = Path(path)
    try:
        relative = path.relative_to(Path(root_value))
        # <bot directory>/<download type>/<filename>, never root/binlogs/temp.
        types = {"photos", "videos", "documents", "animations", "video_notes", "voice", "audio", "thumbnails"}
        if len(relative.parts) != 3 or relative.parts[1] not in types:
            return False
        current = root
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return False
        path = current
        before = path.stat()
        if not path.is_file() or before.st_nlink != 1 or before.st_size != size:
            return False
        if media_storage.sha256_file(path) != digest:
            return False
        after = path.stat()
        if (before.st_ino, before.st_mtime_ns, before.st_size) != (after.st_ino, after.st_mtime_ns, after.st_size):
            return False
        path.unlink()
        return True
    except (ValueError, OSError):
        # Retention failure must not turn a verified upload into a lost post.
        print("Telegram verified cache cleanup deferred", file=sys.stderr, flush=True)
        return False


def stream_telegram_to_s3(key, file_path, content_type, media_type):
    # Telegram cloud downloads need bounded staging for retryable signed uploads.
    # Local Bot API files use upload_file_to_s3 directly, without a second copy.
    max_bytes = int(os.environ.get("TELEGRAM_MAX_STAGING_BYTES", str(128 * 1024 * 1024)))
    url = f"{CONFIG.bot_file_base_url}/bot{CONFIG.bot_token}/{file_path}"
    with media_storage.private_temp() as tmp:
        path = tmp / "payload"
        size = 0
        with urllib.request.urlopen(url, timeout=120) as response, path.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise RuntimeError("Telegram staging limit exceeded; update retained")
                output.write(chunk)
        upload_file_to_s3(key, path, content_type)
        return size, telegram_previews.import_previews(path, media_type)


def upload_bytes_to_s3(key, body, content_type, media_type):
    suffix = Path(key).suffix or ".bin"
    CONFIG.data_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(dir=CONFIG.data_dir, suffix=suffix, delete=False) as file:
        temporary = Path(file.name)
        file.write(body)

    try:
        upload_file_to_s3(key, temporary, content_type=content_type)
        return telegram_previews.import_previews(temporary, media_type)
    finally:
        temporary.unlink(missing_ok=True)


def upload_file_to_s3(key, file_path, content_type=None):
    mutable_manifest = key == f"{CONFIG.s3_prefix}/posts.json"
    store = media_storage.Store()
    return store.put_verified(key, file_path, content_type=content_type,
                       replace=mutable_manifest,
                       cache="no-cache" if mutable_manifest else media_storage.IMMUTABLE)


def put_or_multipart(client, key, file_path):
    part_size = 64 * 1024 * 1024

    if file_path.stat().st_size > part_size:
        client.upload_multipart(key, file_path, part_size)
    else:
        client.put_object(key, file_path)


def get_s3_client():
    module = s3_module()
    return module.S3Client(
        access_key=CONFIG.s3_access_key,
        secret_key=CONFIG.s3_secret_access_key,
        endpoint=CONFIG.s3_endpoint,
        region=CONFIG.s3_region,
        bucket=CONFIG.s3_bucket,
        acl=CONFIG.s3_acl,
        insecure=os.environ.get("S3_INSECURE", "0") == "1",
    )


_S3_MODULE = None


def s3_module():
    global _S3_MODULE

    if _S3_MODULE:
        return _S3_MODULE

    path = Path(__file__).with_name("s3-upload-static-assets.py")
    spec = importlib.util.spec_from_file_location("s3_upload_static_assets", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _S3_MODULE = module
    return module


def is_target_channel(chat):
    if CONFIG.channel_id and str(chat.get("id")) != CONFIG.channel_id:
        return False

    if chat.get("username") and chat["username"] != CONFIG.channel_username:
        return False

    return True


def get_message_text(message):
    if isinstance(message.get("rich_message"), dict):
        return plain_rich_blocks(message["rich_message"].get("blocks") or [])

    return message.get("caption") or message.get("text") or ""


def plain_rich_blocks(blocks):
    values = []

    for block in blocks:
        if not isinstance(block, dict):
            continue

        block_type = block.get("type")

        if block_type in {"paragraph", "heading", "pre", "footer", "pullquote"}:
            values.append(plain_rich_text(block.get("text")))
        elif block_type == "mathematical_expression":
            values.append(str(block.get("expression") or ""))
        elif block_type == "blockquote":
            values.append(plain_rich_blocks(block.get("blocks") or []))
            values.append(plain_rich_text(block.get("credit")))
        elif block_type == "list":
            for item in block.get("items") or []:
                label = str(item.get("label") or "").strip()
                item_text = plain_rich_blocks(item.get("blocks") or [])
                values.append(f"{label} {item_text}".strip())
        elif block_type in {"collage", "slideshow", "details"}:
            if block_type == "details":
                values.append(plain_rich_text(block.get("summary")))
            values.append(plain_rich_blocks(block.get("blocks") or []))
        elif block_type == "table":
            for row in block.get("cells") or []:
                values.append("\t".join(plain_rich_text(cell.get("text")) for cell in row if isinstance(cell, dict)))

        caption = block.get("caption")
        if block_type == "table":
            values.append(plain_rich_text(caption))
        elif isinstance(caption, dict):
            values.append(plain_rich_text(caption.get("text")))
            values.append(plain_rich_text(caption.get("credit")))

    return "\n\n".join(value.strip() for value in values if value and value.strip())


def plain_rich_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(plain_rich_text(item) for item in value)
    if not isinstance(value, dict):
        return ""
    if value.get("type") == "custom_emoji":
        return str(value.get("alternative_text") or "")
    if value.get("type") == "mathematical_expression":
        return str(value.get("expression") or "")
    return plain_rich_text(value.get("text"))


def normalize_entities(text, entities):
    if not entities:
        return []

    # Telegram offsets count UTF-16 units. Our flat manifest needs each unit
    # exactly once, with a link taking precedence over overlapping formatting.
    raw = text.encode("utf-16-le")
    annotations = [None] * (len(raw) // 2)
    priority = {"url": 1, "text_link": 2}
    for entity in sorted(entities, key=lambda item: priority.get(item["type"], 0)):
        start = entity["offset"]
        end = start + entity["length"]
        if 0 <= start < end <= len(annotations):
            annotations[start:end] = [entity] * (end - start)

    chunks = []
    start = 0
    for end in range(1, len(annotations) + 1):
        if end < len(annotations) and annotations[end] is annotations[start]:
            continue
        entity = annotations[start] or {"type": "plain"}
        entity_text = raw[start * 2:end * 2].decode("utf-16-le")
        chunks.append({
            "type": "text_link" if entity["type"] == "url" else entity["type"],
            "text": entity_text,
            "href": entity.get("url") or (entity_text if entity["type"] == "url" else None),
        })
        start = end
    return chunks


def build_s3_key(message, entry, file_path):
    date = datetime.fromtimestamp(message["date"], timezone.utc)
    basename = safe_filename(entry["name"] or Path(file_path).name)
    return f"{CONFIG.s3_prefix}/live/{date:%Y/%m/%d}/{message['message_id']}-{entry['type']}-{basename}"


def media_type_from_mime(mime_type):
    if mime_type.startswith("image/"):
        return "photo"
    if mime_type.startswith("video/"):
        return "video"
    if mime_type.startswith("audio/"):
        return "audio"
    return "file"


def content_type_from_path(file_path):
    content_type, _ = mimetypes.guess_type(file_path)
    return content_type or "application/octet-stream"


def persist_update(update):
    with PERSIST_LOCK:
        _persist_update(update)


def _persist_update(update):
    update_id = update.get("update_id")
    if not isinstance(update_id, int) or update_id < 0:
        raise ValueError("Invalid update ID")
    name = f"{update_id}.json"
    if (CONFIG.data_dir / "completed" / name).exists():
        return
    pending = CONFIG.data_dir / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    if not (pending / name).exists():
        media_storage.atomic_json(pending / name, update)


def iso_from_unix(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z")


def encode_path(value):
    return "/".join(urllib.parse.quote(part) for part in value.split("/"))


def safe_filename(value):
    value = re.sub(r"[^\w. -]+", "-", value, flags=re.UNICODE)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:120] or "file"


def trim_slashes(value):
    return value.strip("/")


if __name__ == "__main__":
    main()
