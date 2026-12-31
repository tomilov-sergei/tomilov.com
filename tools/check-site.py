#!/usr/bin/env python3

import argparse
import json
import re
import sys
from html import unescape
from html.parser import HTMLParser
from itertools import product
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

import english_content
import publish_markdown


ROOT = Path(__file__).resolve().parent.parent
SITE_HOSTS = {"tomilov.com", "www.tomilov.com"}
SHARED_ASSET_PREFIXES = (
    "/assets/barcelona-guide/",
    "/assets/photos/",
    "/assets/telegram/",
    "/assets/tg-previews/",
)
RUNTIME_ENDPOINTS = {
    "/collector/",
    "/photos/upload",
    "/telegram/webhook",
}
CANVAS_CHUNK_PATTERN = re.compile(r"^(?:ru|en)-[a-z0-9-]+-\d+\.json$")


class ReferenceParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.references = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        for attribute in ("href", "src", "poster"):
            value = values.get(attribute)
            if value:
                self.references.append(value)

        srcset = values.get("srcset")
        if srcset:
            for candidate in srcset.split(","):
                value = candidate.strip().split(" ", 1)[0]
                if value:
                    self.references.append(value)


def public_html_files():
    files = [ROOT / "index.html", ROOT / "collector.html"]
    for directory in ("about", "barcelona-guide", "en", "photos", "places", "research", "screenshots"):
        files.extend(sorted((ROOT / directory).rglob("*.html")))
    return files


def local_target(reference, source):
    parsed = urlsplit(reference)
    if parsed.scheme in {"data", "mailto", "tel", "javascript", "blob"}:
        return None
    if parsed.netloc and parsed.hostname not in SITE_HOSTS:
        return None

    path = unquote(parsed.path)
    if not path:
        return None
    if any(path.startswith(prefix) for prefix in SHARED_ASSET_PREFIXES):
        return None
    if path in RUNTIME_ENDPOINTS:
        return None
    if path in publish_markdown.FILE_ROUTES:
        return ROOT / publish_markdown.FILE_ROUTES[path]

    if path.startswith("/"):
        target = ROOT / path.lstrip("/")
    else:
        target = source.parent / path

    if path.endswith("/"):
        target = target / "index.html"
    elif target.is_dir():
        target = target / "index.html"

    return target


def check_html(errors):
    files = public_html_files()
    checked_references = 0

    for path in files:
        if not path.is_file():
            errors.append(f"Missing HTML file: {path.relative_to(ROOT)}")
            continue

        parser = ReferenceParser()
        parser.feed(path.read_text(encoding="utf-8"))

        for reference in parser.references:
            target = local_target(reference, path)
            if target is None:
                continue
            checked_references += 1
            if not target.exists():
                errors.append(
                    f"Broken reference in {path.relative_to(ROOT)}: "
                    f"{reference} -> {target.relative_to(ROOT)}"
                )

    return len(files), checked_references


def read_manifest(path, collection):
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get(collection)
    if not isinstance(items, list):
        raise ValueError(f"{path.relative_to(ROOT)} must contain a {collection} list")
    english_content.apply_release_translations(items, collection)
    return payload, items


def check_post_body(post, path, lang, errors):
    translated = (post.get("translations") or {}).get(lang) or {}
    source = translated if (translated.get("text") or "").strip() else post
    text = source.get("text") or ""
    if source.get("richContent") or not text.strip():
        return
    html = path.read_text(encoding="utf-8")
    match = re.search(r'<div class="screenshot-text">(.*?)</div>', html, re.S)
    if not match:
        errors.append(f"Missing post body: {path.relative_to(ROOT)}")
        return
    body = match[1]
    rendered = unescape(re.sub(r"<[^>]+>", "", body))
    if re.sub(r"[ \t]+$", "", rendered, flags=re.M) != re.sub(r"[ \t]+$", "", text, flags=re.M):
        errors.append(f"Post text or paragraph breaks changed: {path.relative_to(ROOT)}")
    links = []
    for entity in source.get("entities") or []:
        href = entity.get("text") if entity.get("type") == "link" else entity.get("href")
        if re.match(r"^(https?://|mailto:|tel:|tg://)", href or "", re.I):
            links.append(href)
    if [unescape(url) for url in re.findall(r'<a href="([^"]+)"', body)] != links:
        errors.append(f"Post links changed: {path.relative_to(ROOT)}")


def check_manifests(errors, require_english=False):
    posts_payload, posts = read_manifest(ROOT / "assets/telegram/posts.json", "posts")
    _, photos = read_manifest(ROOT / "assets/photos/photos.json", "photos")

    check_unique_ids(posts, "Telegram post", errors)
    check_unique_ids(photos, "Photo", errors)

    for post in posts:
        post_id = str(post.get("id", ""))
        for prefix in ("screenshots", "en/screenshots"):
            path = ROOT / prefix / post_id / "index.html"
            if not path.is_file():
                errors.append(f"Missing generated post page: {path.relative_to(ROOT)}")
            else:
                check_post_body(post, path, "en" if prefix.startswith("en/") else "ru", errors)

    for photo in photos:
        photo_id = str(photo.get("id", ""))
        for prefix in ("photos", "en/photos"):
            path = ROOT / prefix / photo_id / "index.html"
            if not path.is_file():
                errors.append(f"Missing generated photo page: {path.relative_to(ROOT)}")

    text_posts = [post for post in posts if str(post.get("text", "")).strip()]
    translated_posts = 0
    for post in text_posts:
        translation = (post.get("translations") or {}).get("en") or {}
        if (translation.get("text") or "").strip():
            translated_posts += 1
        elif require_english:
            errors.append(f"Missing English text for post {post['id']}")

    labeled_photos = translated_photos = 0
    for photo in photos:
        location = photo.get("location") or {}
        fields = {"caption": photo.get("caption"), "alt": photo.get("alt"),
                  "locationLabel": location.get("label") or location.get("name")}
        expected = [name for name, value in fields.items() if (value or "").strip()]
        if not expected:
            continue
        labeled_photos += 1
        translation = (photo.get("translations") or {}).get("en") or {}
        missing = [key for key in expected if not (translation.get(key) or "").strip()]
        if not missing:
            translated_photos += 1
        elif require_english:
            errors.append(f"Missing English fields for photo {photo['id']}: {', '.join(missing)}")

    return {
        "posts": len(posts),
        "photos": len(photos),
        "hdr_photos": sum(bool(photo.get("hdr")) for photo in photos),
        "sdr_photos": sum(not photo.get("hdr") for photo in photos),
        "missing_media": len(posts_payload.get("missing") or []),
        "translated_posts": translated_posts,
        "text_posts": len(text_posts),
        "translated_photos": translated_photos,
        "labeled_photos": labeled_photos,
    }


def check_home_canvas(errors, expected_cards, expected_photos):
    counts = []
    feature_runtime = (ROOT / "assets/js/features.js").read_text(encoding="utf-8")
    bootstrap = (ROOT / "script.js").read_text(encoding="utf-8")
    asset_version_match = re.search(r'const assetVersion = "([^"]+)";', bootstrap)
    asset_version = asset_version_match.group(1) if asset_version_match else ""
    if 'const homeCanvasCardSelector = "[data-canvas-card]";' not in feature_runtime:
        errors.append("Home canvas runtime is not bound to generated data-canvas-card elements")
    if "data-home-node" in feature_runtime:
        errors.append("Home canvas runtime still references the retired data-home-node attribute")
    if "await Promise.all(visible.map((item) => hydrateHomeCanvasNode(item.node)))" not in feature_runtime:
        errors.append("Home canvas media loading does not wait for asynchronous card hydration")
    if not asset_version:
        errors.append("JavaScript bootstrap has no assetVersion")

    for lang, path in (("ru", ROOT / "index.html"), ("en", ROOT / "en/index.html")):
        source = path.read_text(encoding="utf-8")
        count = source.count('class="home-canvas-node ')
        interactive_count = source.count(" data-canvas-card=")
        script_version_match = re.search(r'/script\.js\?v=([^"]+)', source)
        script_version = script_version_match.group(1) if script_version_match else ""
        chunk_paths = sorted(
            path
            for path in (ROOT / "assets/canvas").glob(f"{lang}-*.json")
            if CANVAS_CHUNK_PATTERN.fullmatch(path.name)
        )
        chunks = {chunk.stem[len(lang) + 1:]: chunk.read_text(encoding="utf-8") for chunk in chunk_paths}
        chunk_source = "\n".join(chunks.values())
        contents = {chunk: json.loads(data) for chunk, data in chunks.items()}
        for card in re.findall(r' data-canvas-card="([^"]*)"', source):
            chunk, _, key = card.partition("|")
            if not contents.get(chunk, {}).get(key):
                errors.append(f"Missing home card content in {lang}: {card}")
        preview_count = chunk_source.count('/assets/photos/canvas/')
        fallback_count = chunk_source.count('data-fallback-src=\\"https://tomilov.com/assets/photos/')
        counts.append(count)
        if count != expected_cards:
            errors.append(
                f"Home canvas card count mismatch in {path.relative_to(ROOT)}: "
                f"expected {expected_cards}, found {count}"
            )
        if interactive_count != expected_cards:
            errors.append(
                f"Home canvas interactive card count mismatch in {path.relative_to(ROOT)}: "
                f"expected {expected_cards}, found {interactive_count}"
            )
        if f'<link rel="modulepreload" href="/assets/js/features.js?v={asset_version}">' not in source:
            errors.append(f"Home module preload mismatch in {lang}")
        if script_version != asset_version:
            errors.append(
                f"Home canvas asset version mismatch in {path.relative_to(ROOT)}: "
                f"bootstrap={asset_version or 'missing'}, page={script_version or 'missing'}"
            )
        if "<!-- home-canvas-generated:start -->" not in source or "<!-- home-canvas-generated:end -->" not in source:
            errors.append(f"Missing home canvas generation markers in {path.relative_to(ROOT)}")
        if len(chunk_paths) < 7:
            errors.append(
                f"Home canvas chunk count mismatch for {lang}: expected at least 7, found {len(chunk_paths)}"
            )
        if preview_count != expected_photos or fallback_count != expected_photos:
            errors.append(
                f"Home canvas photo preview mismatch in {path.relative_to(ROOT)}: "
                f"expected {expected_photos}, previews={preview_count}, fallbacks={fallback_count}"
            )

    if len(set(counts)) > 1:
        errors.append(f"Localized home canvas counts differ: {counts}")
    return counts[0] if counts else 0


def check_unique_ids(items, label, errors):
    seen = set()
    for item in items:
        value = str(item.get("id", ""))
        if not value:
            errors.append(f"{label} has no id")
        elif value in seen:
            errors.append(f"Duplicate {label.lower()} id: {value}")
        seen.add(value)


def check_xml(errors):
    paths = [
        ROOT / "sitemap.xml",
        ROOT / "feed.xml",
        ROOT / "screenshots/feed.xml",
        ROOT / "photos/feed.xml",
        ROOT / "en/feed.xml",
        ROOT / "en/screenshots/feed.xml",
        ROOT / "en/photos/feed.xml",
    ]
    roots = {}

    for path in paths:
        try:
            roots[path] = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as error:
            errors.append(f"Invalid XML {path.relative_to(ROOT)}: {error}")

    sitemap = roots.get(ROOT / "sitemap.xml")
    if sitemap is None:
        return 0

    namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locations = [
        node.text.strip()
        for node in sitemap.findall("s:url/s:loc", namespace)
        if node.text
    ]
    if len(locations) != len(set(locations)):
        errors.append("sitemap.xml contains duplicate URLs")

    required_photo_indexes = {
        "https://tomilov.com/photos/film/",
        "https://tomilov.com/photos/iphone/",
        "https://tomilov.com/en/photos/film/",
        "https://tomilov.com/en/photos/iphone/",
    }
    for location in sorted(required_photo_indexes - set(locations)):
        errors.append(f"Sitemap is missing photo index: {location}")

    required_pages = {
        "/about/iskra/", "/about/iskra/privacy/", "/barcelona-guide/", "/research/", "/collector",
        "/research/iphone-duo/", "/research/speed-and-business/", "/research/aesthetics-and-business/",
    }
    urls = set(locations)
    for path in required_pages:
        if f"https://tomilov.com{path}" not in urls:
            errors.append(f"Sitemap is missing page: {path}")

    # Both language versions must remain discoverable after either live generator runs.
    for location in urls:
        path = urlsplit(location).path
        if path.startswith(publish_markdown.DOWNLOAD_PREFIXES):
            errors.append(f"Collector downloads cannot be published as site pages: {location}")
        counterpart = path[3:] if path.startswith("/en/") else "/en" + path
        if f"https://tomilov.com{counterpart}" not in urls:
            errors.append(f"Missing language counterpart in sitemap: {location}")

    for location in locations:
        target = local_target(location, ROOT / "sitemap.xml")
        if target is not None and not target.exists():
            errors.append(f"Sitemap URL has no local page: {location}")

    return len(locations)


def check_feed(path, source, post_count, errors):
    version = re.search(r'data-feed-version="([0-9a-f]{16})"', source)
    if not version or f'data-post-count="{post_count}"' not in source:
        errors.append(f"Missing blog feed version or count in {path.relative_to(ROOT)}")
        return
    directory = path.parent / "feed"
    ids = []

    def check_cards(html):
        if "<video" in html:
            errors.append(f"Unexpected video preload in {path.relative_to(ROOT)}")
        ids.extend(re.findall(r'<article class="screenshot-post[^"]*" id="post-([0-9]+)"', html))

    check_cards(source)
    parts = {"topics": post_count, "search": post_count}
    for offset in range(12, post_count, 12):
        parts[str(offset // 12)] = min(12, post_count - offset)
    for part, count in parts.items():
        file = directory / f"{part}.json"
        data = json.loads(file.read_text(encoding="utf-8"))
        items = data.get("items")
        if (data.get("version") != version[1] or data.get("part") != part
                or not isinstance(items, list) or len(items) != count
                or not all(isinstance(item, str) for item in items)):
            errors.append(f"Invalid blog feed data: {file.relative_to(ROOT)}")
            continue
        if part.isdigit():
            check_cards("".join(items))
    if len(ids) != post_count or len(set(ids)) != post_count:
        errors.append(f"Incomplete or duplicated feed entries in {path.relative_to(ROOT)}")


def check_page_contracts(errors, manifest_summary):
    for path in (ROOT / "research/index.html", ROOT / "en/research/index.html"):
        source = path.read_text(encoding="utf-8")
        if source.count("<h1") != 1 or "research-grid" not in source:
            errors.append(f"Research index structure is incomplete: {path.relative_to(ROOT)}")
        if source.count('<a class="research-card') != 3:
            errors.append(f"Research index must contain three article cards: {path.relative_to(ROOT)}")
        prefix = "/en" if path.is_relative_to(ROOT / "en") else ""
        for article_path in ("speed-and-business", "aesthetics-and-business", "iphone-duo"):
            if f'href="{prefix}/research/{article_path}/"' not in source:
                errors.append(f"Research index is missing {article_path}: {path.relative_to(ROOT)}")

    for prefix in ("", "/en"):
        places = ROOT / prefix.lstrip("/") / "places/index.html"
        if f'href="{prefix}/barcelona-guide/"' not in places.read_text(encoding="utf-8"):
            errors.append(f"Missing local guide: {places.relative_to(ROOT)}")

    for prefix, slug in product(("", "/en"), ("speed-and-business", "aesthetics-and-business")):
        research_article = ROOT / prefix.lstrip("/") / "research" / slug / "index.html"
        canonical_url = f"https://tomilov.com{prefix}/research/{slug}/"
        sources_title = "Primary sources" if prefix else "Первоисточники"
        research_source = research_article.read_text(encoding="utf-8")
        if (
            research_source.count("<h1") != 1
            or research_source.count('<article class="paper">') != 1
            or research_source.count('class="a-intro"') != 1
            or research_source.count('class="a-appendix"') != 1
        ):
            errors.append(f"Research article structure is incomplete: {research_article.relative_to(ROOT)}")
        if research_source.count('<ol class="bib">') != 1 or sources_title not in research_source:
            errors.append(f"Research article sources are missing: {research_article.relative_to(ROOT)}")
        if f'<link rel="canonical" href="{canonical_url}">' not in research_source:
            errors.append(f"Research article canonical is missing: {research_article.relative_to(ROOT)}")
        if '"@type":"Report"' not in research_source or f'href="{prefix}/research/"' not in research_source:
            errors.append(f"Research article metadata is incomplete: {research_article.relative_to(ROOT)}")

    for path in (ROOT / "about/index.html", ROOT / "en/about/index.html"):
        source = path.read_text(encoding="utf-8")
        if source.count("<h1") != 1:
            errors.append(f"About page must contain exactly one h1: {path.relative_to(ROOT)}")
        if "about-socials" not in source or "work-kicker" not in source:
            errors.append(f"About page structure is incomplete: {path.relative_to(ROOT)}")

    for path in (ROOT / "screenshots/index.html", ROOT / "en/screenshots/index.html"):
        source = path.read_text(encoding="utf-8")
        if "data-static-post-feed" not in source or "data-post-search" not in source:
            errors.append(f"Blog collection controls are missing: {path.relative_to(ROOT)}")
        if source.count('<article class="screenshot-post') != 12:
            errors.append(f"Blog page must contain 12 static fallback posts: {path.relative_to(ROOT)}")
        check_feed(path, source, manifest_summary["posts"], errors)

    for path in (ROOT / "photos/index.html", ROOT / "en/photos/index.html"):
        source = path.read_text(encoding="utf-8")
        if source.count('loading="eager"') != 1:
            errors.append(f"Photo feed must eagerly load exactly one image: {path.relative_to(ROOT)}")
        if source.count('type="image/webp"') != manifest_summary["sdr_photos"]:
            errors.append(f"Every SDR feed image must have a WebP source: {path.relative_to(ROOT)}")
        if source.count('data-fallback-src=') != manifest_summary["sdr_photos"]:
            errors.append(f"Every optimized SDR image must preserve its original fallback: {path.relative_to(ROOT)}")
        if source.count('class="photo-hdr-badge"') != manifest_summary["hdr_photos"]:
            errors.append(f"HDR feed badge count does not match the manifest: {path.relative_to(ROOT)}")


def check_english(errors):
    # Check rendered pages and lazy-loaded cards as well as translation fields.
    english = ROOT / "en"
    files = [*english.rglob("*.html"), *english.rglob("feed.xml")]
    files.extend(p for p in (ROOT / "assets/canvas").glob("en-*.json") if CANVAS_CHUNK_PATTERN.fullmatch(p.name))
    for path in files:
        source = path.read_text(encoding="utf-8")
        if path.suffix == ".html":
            if '<html lang="en">' not in source:
                errors.append(f"Incorrect English document language: {path.relative_to(ROOT)}")
            for lang in ("ru", "en"):
                if f'hreflang="{lang}"' not in source:
                    errors.append(f"Missing {lang} alternate: {path.relative_to(ROOT)}")
        text = unescape(source).replace(">рус<", "><")
        match = re.search(r"[а-яА-ЯёЁ]+", text)
        if match:
            errors.append(f"Check Cyrillic text in {path.relative_to(ROOT)}: {match.group()}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--english", action="store_true", help="Audit translation coverage and Cyrillic text in English output")
    args = parser.parse_args()
    errors = []

    try:
        html_count, reference_count = check_html(errors)
        manifest_summary = check_manifests(errors, args.english)
        if args.english:
            check_english(errors)
        canvas_count = check_home_canvas(
            errors,
            manifest_summary["posts"] + manifest_summary["photos"],
            manifest_summary["photos"],
        )
        sitemap_count = check_xml(errors)
        check_page_contracts(errors, manifest_summary)
    except (json.JSONDecodeError, OSError, ValueError) as error:
        errors.append(str(error))
        html_count = reference_count = sitemap_count = canvas_count = 0
        manifest_summary = {}

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"site_check_failed errors={len(errors)}", file=sys.stderr)
        return 1

    print(
        "site_check_ok "
        f"html={html_count} references={reference_count} sitemap_urls={sitemap_count} "
        f"posts={manifest_summary['posts']} photos={manifest_summary['photos']} "
        f"canvas_cards={canvas_count} "
        f"post_translations={manifest_summary['translated_posts']}/{manifest_summary['text_posts']} "
        f"photo_translations={manifest_summary['translated_photos']}/{manifest_summary['labeled_photos']} "
        f"missing_media={manifest_summary['missing_media']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
