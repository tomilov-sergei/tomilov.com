"""Small, replaceable presentation assets. Never write to the Telegram originals."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote

import media_storage

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "assets/tg-previews"
CATALOG = ROOT / "assets/canvas/previews.json"
PREFIX = "/assets/tg-previews/"
EDGES = (240, 480, 960)


def variants(media):
    if media.get("type") == "photo":
        edge = max(media.get("width") or 0, media.get("height") or 0)
        return {str(size): size for size in EDGES if not edge or size < edge}
    if media.get("type") in {"video", "animation"} and not media.get("poster"):
        return {"poster": 720}
    return {}


def fields(files):
    urls = {key: f"{PREFIX}{digest}.webp" for key, digest in files.items()}
    if "poster" in urls:
        return {"feedPoster": urls["poster"]}
    return {"canvasPreviews": urls} if urls else {}


def encode(source, sizes, ffmpeg, *, skip_black=True):
    """Use a single video frame, never copy any metadata or audio."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "2"]
    if str(source).startswith("https://"):
        # The backfill can use HTTP range requests for distant MP4 headers.
        command += ["-rw_timeout", "15000000", "-tls_verify", "1",
                    "-protocol_whitelist", "https,tls,tcp,file"]
        for bundle in ("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/cert.pem"):
            if Path(bundle).is_file():
                command += ["-ca_file", bundle]
                break
    else:
        command += ["-protocol_whitelist", "file"]
    poster = "poster" in sizes and skip_black
    if poster:
        command += ["-t", "4"]
    command += ["-i", str(source)]
    with tempfile.TemporaryDirectory(dir=OUTPUT, prefix=".encode-") as directory:
        outputs = {}
        for label, edge in sizes.items():
            output = Path(directory) / f"{label}.webp"
            outputs[label] = output
            scale = f"scale={edge}:{edge}:force_original_aspect_ratio=decrease,setsar=1"
            if poster:
                # Screen recordings and fades may start on a completely black frame.
                scale = ("blackframe=amount=0:threshold=30,"
                         "metadata=mode=select:key=lavfi.blackframe.pblack:value=98:function=less," + scale)
            command += ["-map", "0:v:0", "-an", "-frames:v", "1", "-map_metadata", "-1",
                        "-vf", scale,
                        "-c:v", "libwebp", "-quality", "78", "-compression_level", "4", str(output)]
        subprocess.run(command, check=True, stderr=subprocess.PIPE, timeout=60)
        if poster and (not outputs["poster"].exists() or not outputs["poster"].stat().st_size):
            return encode(source, sizes, ffmpeg, skip_black=False)
        result = {}
        for label, output in outputs.items():
            with output.open("rb") as stream:
                header = stream.read(12)
            if header[:4] != b"RIFF" or header[8:] != b"WEBP" or output.stat().st_size <= 12:
                raise ValueError("Invalid WebP output")
            digest = media_storage.sha256_file(output)
            output.chmod(0o644)
            output.replace(OUTPUT / f"{digest}.webp")
            result[label] = digest
        return result


def import_previews(source, media_type):
    """Optional at import time. A failed thumbnail must never lose a post."""
    sizes = variants({"type": media_type})
    if not sizes:
        return {}
    try:
        return fields(encode(source, sizes, "ffmpeg"))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Telegram preview skipped: {type(error).__name__}", file=sys.stderr, flush=True)
        return {}


def catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {}


def attach(posts):
    """Join the historical backfill in memory, including rich-message copies."""
    records = catalog()

    def visit(item):
        if isinstance(item, list):
            for entry in item:
                visit(entry)
        elif isinstance(item, dict):
            if item.get("src") in records:
                item.update(fields(records[item["src"]]))
            for child in item.values():
                if isinstance(child, (list, dict)):
                    visit(child)

    if records:
        for post in posts:
            visit(post.get("media"))
            if post.get("richContent"):
                visit(post["richContent"])
                visit((post.get("translations") or {}).get("en", {}).get("richContent"))


def candidates(posts):
    for post in posts:
        # Only the first three eligible layers of a stack can appear on the board.
        layer = 0
        for media in post.get("media", []):
            if media.get("type") == "photo" or media.get("poster"):
                layer += 1
            if media.get("type") == "photo" and layer > 3:
                continue
            if variants(media) and not media.get("canvasPreviews") and not media.get("feedPoster"):
                yield media


def live_digests(posts):
    for post in posts:
        for media in post.get("media", []):
            urls = list(media.get("canvasPreviews", {}).values())
            if media.get("feedPoster"):
                urls.append(media["feedPoster"])
            for url in urls:
                match = re.fullmatch(r"/assets/tg-previews/([0-9a-f]{64})\.webp", url)
                if not match:
                    raise ValueError("Invalid Telegram preview URL")
                yield match[1]


def verify(records, posts=(), *, list_local=False):
    digests = {digest for record in records.values() for digest in record.values()}
    digests.update(live_digests(posts))
    for digest in sorted(digests):
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid preview digest")
        path = OUTPUT / f"{digest}.webp"
        if list_local and not path.exists():
            continue  # Another machine or the live importer can own this file.
        if path.is_symlink() or not path.is_file() or media_storage.sha256_file(path) != digest:
            raise ValueError(f"Missing or damaged preview: {path.name}")
        if list_local:
            print(path.name)
    return len(digests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Allow missing sources from the site's public media bucket")
    parser.add_argument("--verify", action="store_true", help="Check static and live previews without encoding")
    parser.add_argument("--list-local", action="store_true", help="List verified local derivatives for rsync")
    args = parser.parse_args()
    records = catalog()
    posts = json.loads((ROOT / "assets/telegram/posts.json").read_text(encoding="utf-8"))["posts"]
    if args.verify or args.list_local:
        if not records:
            parser.error("Missing or empty Telegram preview catalog")
        count = verify(records, posts, list_local=args.list_local)
        if not args.list_local:
            print(f"Verified {count} Telegram preview files")
        return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        parser.error("ffmpeg with libwebp is required for backfill")
    from generate_home_canvas import TELEGRAM_MEDIA_BASE
    pending = {item["src"]: item for item in candidates(posts)}

    def build(src):
        sizes = variants(pending[src])
        try:
            if records.get(src, {}).keys() == sizes.keys():
                try:
                    verify({src: records[src]})
                    return records[src]
                except ValueError:
                    pass
            local = (ROOT / unquote(src).lstrip("/")).resolve()
            if not src.startswith("/assets/telegram/") or not local.is_relative_to((ROOT / "assets/telegram").resolve()):
                raise ValueError("Not a Telegram source")
            if local.is_file():
                return encode(local, sizes, ffmpeg)
            if args.fetch:
                return encode(TELEGRAM_MEDIA_BASE + src, sizes, ffmpeg)
            raise FileNotFoundError("Use --fetch for missing originals")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"{src}: {error}", file=sys.stderr, flush=True)
            return None

    generated = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        for i, (src, result) in enumerate(zip(pending, executor.map(build, pending)), 1):
            if result:
                generated[src] = result
            if i % 100 == 0:
                print(f"Processed {i}/{len(pending)}", flush=True)
    if len(generated) != len(pending):
        raise SystemExit(f"Failed on {len(pending) - len(generated)} media, existing catalog retained")
    verify(generated)
    media_storage.atomic_json(CATALOG, generated, 0o644)
    print(f"Prepared {len(generated)} media, {sum(map(len, generated.values()))} previews")


if __name__ == "__main__":
    main()
