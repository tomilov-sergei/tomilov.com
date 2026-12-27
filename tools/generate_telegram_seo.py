#!/usr/bin/env python3

import hashlib
import json
import re
import shutil
from pathlib import Path
from zoneinfo import ZoneInfo

import generate_photo_seo as shared
import generate_home_canvas
import english_content
import publish_markdown


ROOT_DIR = Path(__file__).resolve().parent.parent
SCREENSHOTS_DIR = ROOT_DIR / "screenshots"
POSTS_INDEX_DIR = SCREENSHOTS_DIR / "posts"
EN_SCREENSHOTS_DIR = ROOT_DIR / "en/screenshots"
EN_POSTS_INDEX_DIR = EN_SCREENSHOTS_DIR / "posts"
POSTS_JSON_PATH = ROOT_DIR / "assets/telegram/posts.json"
PHOTOS_JSON_PATH = ROOT_DIR / "assets/photos/photos.json"
SITEMAP_PATH = ROOT_DIR / "sitemap.xml"
FEED_PATH = ROOT_DIR / "feed.xml"
EN_FEED_PATH = ROOT_DIR / "en/feed.xml"
SCREENSHOTS_FEED_PATH = SCREENSHOTS_DIR / "feed.xml"
EN_SCREENSHOTS_FEED_PATH = EN_SCREENSHOTS_DIR / "feed.xml"
DISPLAY_TZ = ZoneInfo("Europe/Moscow")
FEED_PAGE_SIZE = 12
COLLECTION_ASSET_VERSION = "20261227-static-1"


def main():
    posts = sorted(
        english_content.read_manifest(POSTS_JSON_PATH, "posts"),
        key=shared.post_sort_key,
        reverse=True,
    )
    photos = sorted(
        english_content.read_manifest(PHOTOS_JSON_PATH, "photos"),
        key=shared.photo_sort_key,
        reverse=True,
    )
    post_ids = {str(post.get("id", "")) for post in posts}

    for lang in shared.LANGUAGES:
        screenshots_dir = screenshots_dir_for_lang(lang)
        posts_index_dir = posts_index_dir_for_lang(lang)
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        remove_stale_post_dirs(post_ids, screenshots_dir)

        for index, post in enumerate(posts):
            post_dir = screenshots_dir / str(post["id"])
            post_dir.mkdir(parents=True, exist_ok=True)
            newer = posts[index - 1] if index > 0 else None
            older = posts[index + 1] if index + 1 < len(posts) else None
            publish_markdown.write_page(post_dir / "index.html", render_post_page(post, newer, older, lang))

        posts_index_dir.mkdir(parents=True, exist_ok=True)
        publish_markdown.write_page(posts_index_dir / "index.html", render_posts_index(posts, lang))
        version = write_feed_data(screenshots_dir, posts, lang)
        publish_markdown.write_page(screenshots_dir / "index.html", render_screenshots_page(posts, lang, version))

    SITEMAP_PATH.write_text(shared.render_sitemap(posts, photos), encoding="utf-8")
    FEED_PATH.write_text(render_main_feed(posts, photos, "ru"), encoding="utf-8")
    EN_FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    EN_FEED_PATH.write_text(render_main_feed(posts, photos, "en"), encoding="utf-8")
    SCREENSHOTS_FEED_PATH.write_text(render_screenshots_feed(posts, "ru"), encoding="utf-8")
    EN_SCREENSHOTS_FEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    EN_SCREENSHOTS_FEED_PATH.write_text(render_screenshots_feed(posts, "en"), encoding="utf-8")
    generate_home_canvas.generate(posts, photos)

    print(f"Generated {len(posts)} post pages")
    print(POSTS_INDEX_DIR.relative_to(ROOT_DIR))
    print(EN_POSTS_INDEX_DIR.relative_to(ROOT_DIR))
    print(SITEMAP_PATH.relative_to(ROOT_DIR))
    print(FEED_PATH.relative_to(ROOT_DIR))
    print(EN_FEED_PATH.relative_to(ROOT_DIR))
    print(SCREENSHOTS_FEED_PATH.relative_to(ROOT_DIR))
    print(EN_SCREENSHOTS_FEED_PATH.relative_to(ROOT_DIR))
    print(ROOT_DIR.joinpath("index.html").relative_to(ROOT_DIR))
    print(ROOT_DIR.joinpath("en/index.html").relative_to(ROOT_DIR))


def screenshots_dir_for_lang(lang):
    return EN_SCREENSHOTS_DIR if lang == "en" else SCREENSHOTS_DIR


def posts_index_dir_for_lang(lang):
    return EN_POSTS_INDEX_DIR if lang == "en" else POSTS_INDEX_DIR


def all_posts_label(lang):
    return "All posts" if lang == "en" else "Все посты"


def back_to_blog_label(lang):
    return "Back to blog" if lang == "en" else "Вернуться в блог"


def posts_index_description(lang):
    if lang == "en":
        return f"A static index of every {shared.CHANNEL_TITLE} post."
    return f"Статический индекс всех постов канала {shared.CHANNEL_TITLE}."


def post_nav_label(lang):
    return "Adjacent posts" if lang == "en" else "Соседние посты"


def file_label(lang):
    return "File" if lang == "en" else "Файл"


def collection_description(lang):
    if lang == "en":
        return "A personal observatory of digital products and visual culture: notes on interfaces, technology, brands, and beautiful things."
    return "Личная обсерватория цифровых продуктов и визуальной культуры: наблюдения об интерфейсах, технологиях, брендах и красивых вещах."


def search_text(post, lang):
    # Rich messages already carry a flattened copy of their text. Include link
    # targets as well, even when their visible label is completely different.
    text = shared.post_text(post, lang)
    entities = shared.post_entities(post, lang)
    values = [text]
    for entity in entities:
        label = shared.clean_text(entity.get("text"))
        if label and label not in text:
            values.append(label)
        if entity.get("href"):
            values.append(entity["href"])
    rich = post_rich_content(post, lang)
    if rich:
        def collect(node):
            if isinstance(node, dict):
                if node.get("url"):
                    values.append(node["url"])
                for key, child in node.items():
                    if key != "media":
                        collect(child)
            elif isinstance(node, list):
                for child in node:
                    collect(child)
        collect(rich)
        if not text:
            values.append(publish_markdown.Page(render_rich_message(rich, post, lang)).root.text())
    return shared.clean_text(" ".join(values)).lower()


def write_feed_data(directory, posts, lang):
    # Ordinals refer to one exact ordering and rendering of the collection.
    # Include the static first page in the fingerprint so edits there count too.
    target = directory / "feed"
    target.mkdir(exist_ok=True)
    cards = [render_feed_post(post, lang) for post in posts]
    search = [search_text(post, lang) for post in posts]
    topics = [generate_home_canvas.classify_post(post) for post in posts]

    def compact(data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))

    content = compact([lang, FEED_PAGE_SIZE, cards, search, topics])
    version = hashlib.sha256(content.encode()).hexdigest()[:16]

    def write(part, items):
        payload = compact({"version": version, "part": part, "items": items})
        publish_markdown.write_changed(target / f"{part}.json", payload)

    write("search", search)
    write("topics", topics)
    for start in range(FEED_PAGE_SIZE, len(cards), FEED_PAGE_SIZE):
        write(str(start // FEED_PAGE_SIZE), cards[start:start + FEED_PAGE_SIZE])
    for path in target.glob("*.json"):
        if re.fullmatch(r"[1-9][0-9]*", path.stem) and int(path.stem) * FEED_PAGE_SIZE >= len(cards):
            path.unlink()
    return version


def render_screenshots_page(posts, lang="ru", feed_version=""):
    page_path = "/screenshots/"
    description = collection_description(lang)
    intro = (
        "What is worth noticing in digital products right now—and what becomes visible when these observations accumulate over the years."
        if lang == "en"
        else "Что сейчас стоит замечать в цифровых продуктах — и какие паттерны становятся видны, когда наблюдения копятся годами."
    )
    search_label = "Search the collection" if lang == "en" else "Поиск по коллекции"
    search_placeholder = "interface, brand, AI…" if lang == "en" else "интерфейс, бренд, AI…"
    telegram_label = "Telegram channel" if lang == "en" else "Канал в Телеграме"
    feed = "\n        ".join(render_feed_post(post, lang) for post in posts[:FEED_PAGE_SIZE])

    return f"""<!doctype html>
<html lang="{shared.tr(lang, 'html_lang')}">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width">
    <title>{shared.CHANNEL_TITLE} — {shared.tr(lang, 'site_name')}</title>
    <meta name="description" content="{shared.escape_attr(description)}">
    <link rel="canonical" href="{shared.localized_url(page_path, lang)}">
{shared.alternate_links(page_path, lang)}
    <link rel="alternate" type="application/rss+xml" title="{shared.CHANNEL_TITLE}" href="{shared.localized_url('/screenshots/feed.xml', lang)}">
    <meta property="og:type" content="website">
    <meta property="og:title" content="{shared.CHANNEL_TITLE}">
    <meta property="og:description" content="{shared.escape_attr(description)}">
    <meta property="og:image" content="{shared.SITE_URL}/assets/og.png">
    <meta property="og:url" content="{shared.localized_url(page_path, lang)}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{shared.CHANNEL_TITLE}">
    <meta name="twitter:description" content="{shared.escape_attr(description)}">
    <meta name="twitter:image" content="{shared.SITE_URL}/assets/og.png">
    <link rel="icon" href="/assets/favicon.png?v=20261004-circle-32">
    <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&family=Lora:wght@600&family=Manrope:wght@800&display=swap">
    <link rel="stylesheet" href="/styles.css?v={COLLECTION_ASSET_VERSION}">
  </head>
  <body>
    <main class="page screenshots-page" data-page-lang="{lang}">
      {shared.render_header(page_path, lang)}

      <section class="screenshots-intro" aria-labelledby="screenshots-title">
        <p class="eyebrow">{shared.CHANNEL_TITLE}</p>
        <h1 id="screenshots-title">{shared.tr(lang, 'blog')}</h1>
        <p class="collection-intro">{intro}</p>
        <div class="intro-links">
          <a href="{shared.localized_path('/screenshots/posts/', lang)}">{all_posts_label(lang)}</a>
          <a href="https://t.me/screenshot_of_the_day" target="_blank" rel="noopener">{telegram_label}</a>
        </div>
      </section>

      <section class="collection-tools" aria-label="{shared.escape_attr(search_label)}">
        <label class="collection-search">
          <span>{search_label}</span>
          <input type="search" data-post-search placeholder="{shared.escape_attr(search_placeholder)}" autocomplete="off">
        </label>
        {render_topic_filters(lang)}
        <p class="collection-result" data-post-result aria-live="polite"></p>
      </section>

      <section class="screenshot-feed" data-telegram-feed data-static-post-feed data-feed-version="{feed_version}" data-post-count="{len(posts)}" aria-live="polite">
        {feed}
      </section>

      <div class="feed-actions">
        <button class="button load-more" type="button" data-load-more hidden>{'Load more' if lang == 'en' else 'Показать ещё'}</button>
      </div>
    </main>
    <script src="/script.js?v={COLLECTION_ASSET_VERSION}"></script>
  </body>
</html>
"""


def render_topic_filters(lang):
    labels = {
        "ru": (("all", "Все"), ("ai", "AI"), ("photos", "Фото"), ("products", "Продукты"), ("design", "Дизайн"), ("brands", "Бренды"), ("games", "Игры")),
        "en": (("all", "All"), ("ai", "AI"), ("photos", "Photos"), ("products", "Products"), ("design", "Design"), ("brands", "Brands"), ("games", "Games")),
    }
    buttons = "".join(
        f'<button type="button" data-post-topic="{value}" aria-pressed="{"true" if value == "all" else "false"}">{label}</button>'
        for value, label in labels[lang]
    )
    aria = "Topics" if lang == "en" else "Темы"
    return f'<div class="collection-topics" aria-label="{aria}">{buttons}</div>'


def render_feed_post(post, lang="ru"):
    rich_content = post_rich_content(post, lang)
    items = post.get("media") or []
    classes = "screenshot-post"
    if not rich_content and len(items) == 1 and items[0].get("type") in {"photo", "sticker"}:
        width, height = int(items[0].get("width") or 0), int(items[0].get("height") or 0)
        if height > width > 0:
            classes += " has-single-portrait"
    media = (
        f"        {render_media(items, post, lang, eager_first=False, feed=True)}\n"
        if items and not rich_content
        else ""
    )
    text_value = shared.post_text(post, lang)
    title = post_title(post, 140, lang)
    text = (
        f'          {render_rich_message(rich_content, post, lang, feed=True)}\n'
        if rich_content
        else f'          <div class="screenshot-text">{render_rich_text(post, lang)}</div>\n' if text_value else ""
    )
    reactions = f"\n            {render_reactions(post.get('reactions') or [])}" if post.get("reactions") else ""
    topic = generate_home_canvas.classify_post(post)

    return f"""<article class="{classes}" id="post-{shared.escape_attr(post.get('id'))}" data-post-topic="{topic}">
{media}        <div class="screenshot-body">
          <h2 class="visually-hidden">{shared.escape_html(title)}</h2>
{text}          <div class="screenshot-meta">
            <a class="screenshot-date" href="{shared.escape_attr(post.get('telegramUrl'))}" target="_blank" rel="noopener"><time datetime="{shared.escape_attr(shared.iso_date(post.get('date')))}">{shared.escape_html(format_post_date(post, lang))}</time></a>
            <a class="screenshot-permalink" href="{shared.localized_path('/screenshots/' + str(post['id']) + '/', lang)}">{"Open note" if lang == "en" else "Открыть заметку"}</a>{reactions}
          </div>
        </div>
      </article>"""


def render_post_page(post, newer, older, lang="ru"):
    page_path = f"/screenshots/{post['id']}/"
    url = shared.localized_url(page_path, lang)
    title = f"{post_title(post, 72, lang)} — {shared.CHANNEL_TITLE}"
    description = post_description(post, lang)
    image = shared.post_social_image(post)
    social_image = image or f"{shared.SITE_URL}/assets/og.png"
    json_ld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post_title(post, 110, lang),
        "description": description,
        "datePublished": shared.iso_date(post.get("date")),
        "dateModified": shared.iso_date(post.get("edited") or post.get("date")),
        "mainEntityOfPage": url,
        "url": url,
        "author": {"@type": "Person", "name": shared.tr(lang, "site_name"), "url": shared.SITE_URL},
        "publisher": {"@type": "Person", "name": shared.tr(lang, "site_name"), "url": shared.SITE_URL},
        "isPartOf": {"@type": "Blog", "name": shared.CHANNEL_TITLE, "url": shared.localized_url("/screenshots/", lang)},
    }
    if image:
        json_ld["image"] = [image]
    newer_link = f'<a href="{shared.localized_path("/screenshots/" + str(newer["id"]) + "/", lang)}">{shared.tr(lang, "newer")}</a>' if newer else "<span></span>"
    older_link = f'<a href="{shared.localized_path("/screenshots/" + str(older["id"]) + "/", lang)}">{shared.tr(lang, "older")}</a>' if older else "<span></span>"

    return f"""<!doctype html>
<html lang="{shared.tr(lang, 'html_lang')}">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width">
    <title>{shared.escape_html(title)}</title>
    <meta name="description" content="{shared.escape_attr(description)}">
    <link rel="canonical" href="{url}">
{shared.alternate_links(page_path, lang)}
    <link rel="alternate" type="application/rss+xml" title="{shared.escape_attr(shared.CHANNEL_TITLE)}" href="{shared.localized_url('/screenshots/feed.xml', lang)}">
    <meta property="og:type" content="article">
    <meta property="og:title" content="{shared.escape_attr(post_title(post, 90, lang))}">
    <meta property="og:description" content="{shared.escape_attr(description)}">
    <meta property="og:image" content="{shared.escape_attr(social_image)}">
    <meta property="og:url" content="{url}">
    <meta property="article:published_time" content="{shared.escape_attr(shared.iso_date(post.get('date')))}">
    <meta property="article:modified_time" content="{shared.escape_attr(shared.iso_date(post.get('edited') or post.get('date')))}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{shared.escape_attr(post_title(post, 90, lang))}">
    <meta name="twitter:description" content="{shared.escape_attr(description)}">
    <meta name="twitter:image" content="{shared.escape_attr(social_image)}">
    <link rel="icon" href="/assets/favicon.png?v=20261004-circle-32">
    <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&family=Lora:wght@600&family=Manrope:wght@800&display=swap">
    <link rel="stylesheet" href="/styles.css?v={shared.asset_version()}">
    <script type="application/ld+json">{shared.json_script(json_ld)}</script>
  </head>
  <body>
    <main class="page screenshots-page" data-page-lang="{lang}">
      {shared.render_header(page_path, lang)}

      <nav class="post-breadcrumb" aria-label="{shared.tr(lang, 'breadcrumbs')}">
        <a href="{shared.localized_path('/screenshots/', lang)}">{shared.tr(lang, 'blog')}</a>
        <span aria-hidden="true">/</span>
        <a href="{shared.localized_path('/screenshots/posts/', lang)}">{all_posts_label(lang)}</a>
      </nav>

      {render_static_post(post, lang)}

      <nav class="post-nav" aria-label="{post_nav_label(lang)}">
        {newer_link}
        {older_link}
      </nav>
    </main>
    <script src="/script.js?v={shared.script_version()}"></script>
  </body>
</html>
"""


def render_posts_index(posts, lang="ru"):
    page_path = "/screenshots/posts/"
    description = posts_index_description(lang)
    title = all_posts_label(lang)
    items = "\n        ".join(render_post_index_link(post, lang) for post in posts)

    return f"""<!doctype html>
<html lang="{shared.tr(lang, 'html_lang')}">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width">
    <title>{title} — {shared.CHANNEL_TITLE}</title>
    <meta name="description" content="{shared.escape_attr(description)}">
    <link rel="canonical" href="{shared.localized_url(page_path, lang)}">
{shared.alternate_links(page_path, lang)}
    <link rel="alternate" type="application/rss+xml" title="{shared.escape_attr(shared.CHANNEL_TITLE)}" href="{shared.localized_url('/screenshots/feed.xml', lang)}">
    <meta property="og:type" content="website">
    <meta property="og:title" content="{title} — {shared.CHANNEL_TITLE}">
    <meta property="og:description" content="{shared.escape_attr(description)}">
    <meta property="og:image" content="{shared.SITE_URL}/assets/og.png">
    <meta property="og:url" content="{shared.localized_url(page_path, lang)}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title} — {shared.CHANNEL_TITLE}">
    <meta name="twitter:description" content="{shared.escape_attr(description)}">
    <meta name="twitter:image" content="{shared.SITE_URL}/assets/og.png">
    <link rel="icon" href="/assets/favicon.png?v=20261004-circle-32">
    <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@500;700&family=Lora:wght@600&family=Manrope:wght@800&display=swap">
    <link rel="stylesheet" href="/styles.css?v={shared.asset_version()}">
  </head>
  <body>
    <main class="page screenshots-page" data-page-lang="{lang}">
      {shared.render_header(page_path, lang)}

      <section class="screenshots-intro compact" aria-labelledby="posts-title">
        <p class="eyebrow">{shared.tr(lang, 'static_index')}</p>
        <h1 id="posts-title">{title}</h1>
        <a href="{shared.localized_path('/screenshots/', lang)}">{back_to_blog_label(lang)}</a>
      </section>

      <section class="post-index-list" aria-label="{title} Screenshot of the Day">
        {items}
      </section>
    </main>
  </body>
</html>
"""


def render_post_index_link(post, lang="ru"):
    return f"""<a class="post-index-item" href="{shared.localized_path("/screenshots/" + str(post['id']) + "/", lang)}">
          <time datetime="{shared.escape_attr(shared.iso_date(post.get('date')))}">{shared.escape_html(format_post_date(post, lang))}</time>
          <span>{shared.escape_html(post_title(post, 120, lang))}</span>
        </a>"""


def render_static_post(post, lang="ru"):
    rich_content = post_rich_content(post, lang)
    media = (
        f"        {render_media(post.get('media') or [], post, lang)}\n"
        if post.get("media") and not rich_content
        else ""
    )
    text_value = shared.post_text(post, lang)
    text = (
        f'          {render_rich_message(rich_content, post, lang)}\n'
        if rich_content
        else f'          <div class="screenshot-text">{render_rich_text(post, lang)}</div>\n' if text_value else ""
    )
    reactions = f"\n            {render_reactions(post.get('reactions') or [])}" if post.get("reactions") else ""

    return f"""<article class="screenshot-post" id="post-{shared.escape_attr(post.get('id'))}">
{media}        <div class="screenshot-body">
          <h1 class="post-title">{shared.escape_html(post_title(post, 140, lang))}</h1>
{text}          <div class="screenshot-meta">
            <a class="screenshot-date" href="{shared.escape_attr(post.get('telegramUrl'))}" target="_blank" rel="noopener"><time datetime="{shared.escape_attr(shared.iso_date(post.get('date')))}">{shared.escape_html(format_post_date(post, lang))}</time></a>{reactions}
          </div>
        </div>
      </article>"""


def render_media(items, post, lang="ru", eager_first=True, *, feed=False):
    class_name = f"screenshot-media{' is-grid' if len(items) > 1 else ' is-single'}"
    body = "\n          ".join(render_media_item(item, post, index, lang, eager_first, feed=feed) for index, item in enumerate(items))
    return f"""<div class="{class_name}">
          {body}
        </div>"""


def render_media_item(media, post, index, lang="ru", eager_first=True, *, feed=False):
    width, height = int(media.get("width") or 0), int(media.get("height") or 0)
    aspect = f' style="aspect-ratio: {width} / {height}"' if width and height else ""
    alt = shared.escape_attr(media_alt(post, index, lang))
    src = shared.escape_attr(shared.telegram_asset_url(media.get("src")))

    if media.get("type") in {"photo", "sticker"}:
        image = f'<img src="{src}" loading="{"eager" if eager_first and index == 0 else "lazy"}" decoding="async" alt="{alt}">'
        if feed:
            image = f'<a class="screenshot-image-trigger" data-screenshot-image href="{src}">{image}</a>'
        return f"""<div class="screenshot-media-item is-image"{aspect}>
            {image}
          </div>"""

    if media.get("type") in {"video", "animation"}:
        poster_url = shared.escape_attr(shared.telegram_asset_url(media.get("poster") or media.get("feedPoster")))
        poster = f' poster="{poster_url}"' if poster_url else ""
        loop = " loop muted" if media.get("type") == "animation" else ""
        container_style, player_style = aspect, ""
        # A small Bot API poster can set the player's intrinsic width. For single
        # landscape clips, let the video size the row using the original frame ratio.
        if (poster and media.get("sourceMessageId") and width > height > 0
                and len(post.get("media") or []) == 1):
            container_style = ' style="min-height: 0; padding: 0; grid-template-columns: minmax(0, 1fr)"'
            player_style = f' style="width: 100%; aspect-ratio: {width} / {height}"'
        if feed:
            # A real link keeps playback available without JavaScript. An inert
            # preview never asks the browser to probe an MP4 for its first frame.
            label = "Watch video" if lang == "en" else "Смотреть видео"
            animation = " data-animation" if loop else ""
            preview = f'<img class="screenshot-video-poster" src="{poster_url}" loading="lazy" decoding="async" alt="">' if poster_url else ""
            if width and height:
                player_style = f' style="width: 100%; height: auto; aspect-ratio: {width} / {height}; max-height: min(82vh, 900px)"'
            return f"""<div class="screenshot-media-item is-video"{container_style}>
            <a class="screenshot-video-preview" data-feed-video{animation} href="{src}" aria-label="{label}"{player_style}>{preview}<span class="screenshot-video-play" aria-hidden="true"></span></a>
          </div>"""
        if not poster_url:
            src = f'{src.split("#")[0]}#t=0.001'
        preload = "none" if poster_url else "metadata"
        return f"""<div class="screenshot-media-item is-video"{container_style}>
            <video src="{src}" controls preload="{preload}" playsinline{poster}{loop}{player_style}></video>
          </div>"""

    if media.get("type") in {"audio", "voice_note"}:
        return f"""<div class="screenshot-media-item is-audio">
            <audio src="{src}" controls preload="metadata"></audio>
          </div>"""

    return f"""<div class="screenshot-media-item">
            <a href="{src}">{shared.escape_html(media.get('name') or file_label(lang))}</a>
          </div>"""


def aligned_entities(text, entities):
    if "".join(entity.get("text", "") for entity in entities) == text:
        return entities

    # Older imports emitted the same span once per Telegram annotation (e.g.
    # bold + link). Accept a repair only when it recovers the exact source text.
    repaired = []
    for entity in entities:
        if (repaired and entity.get("text") == repaired[-1].get("text")
                and entity.get("type") != repaired[-1].get("type")
                and "plain" not in (entity.get("type"), repaired[-1].get("type"))):
            if entity.get("type") == "text_link":
                repaired[-1] = entity
        else:
            repaired.append(entity)
    return repaired if "".join(entity.get("text", "") for entity in repaired) == text else []


def render_rich_text(post, lang="ru"):
    # Use the original text for both languages. SEO excerpts collapse whitespace,
    # so their offsets and paragraph breaks do not match Telegram's entities.
    translated = shared.translation(post, lang)
    source = translated if (translated.get("text") or "").strip() else post
    text = source.get("text") or ""
    entities = aligned_entities(text, source.get("entities") or [])
    if not entities:
        return strip_line_end_whitespace(escape_text_html(text))

    chunks = []
    for entity in entities:
        value = escape_text_html(entity.get("text", ""))
        if entity.get("type") == "text_link":
            chunks.append(render_rich_link(entity.get("href"), value))
        elif entity.get("type") == "link":
            chunks.append(render_rich_link(entity.get("text"), value))
        else:
            chunks.append(value)

    return strip_line_end_whitespace("".join(chunks))


def post_rich_content(post, lang="ru"):
    rich_content = post.get("richContent")

    if not isinstance(rich_content, dict):
        return None

    if lang == "en":
        translated = shared.translation(post, lang)
        if isinstance(translated.get("richContent"), dict):
            return translated["richContent"]
        if str(translated.get("text") or "").strip():
            return None

    return rich_content


def render_rich_message(rich_content, post, lang="ru", *, feed=False):
    direction = ' dir="rtl"' if rich_content.get("isRtl") else ""
    body = render_rich_blocks(rich_content.get("blocks") or [], post, lang, feed=feed)
    return f'<div class="screenshot-rich"{direction}>{body}</div>'


def render_rich_blocks(blocks, post, lang="ru", *, feed=False):
    return "".join(render_rich_block(block, post, lang, feed=feed) for block in blocks if isinstance(block, dict))


def render_rich_block(block, post, lang="ru", *, feed=False):
    block_type = block.get("type")

    if block_type == "paragraph":
        return f'<p>{render_rich_inline(block.get("text"), post)}</p>'

    if block_type == "heading":
        level = min(6, max(2, int(block.get("size") or 1) + 1))
        return f'<h{level}>{render_rich_inline(block.get("text"), post)}</h{level}>'

    if block_type == "pre":
        language = block.get("language")
        class_name = f' class="language-{shared.escape_attr(language)}"' if language else ""
        return f'<pre><code{class_name}>{render_rich_inline(block.get("text"), post)}</code></pre>'

    if block_type == "footer":
        return f'<footer>{render_rich_inline(block.get("text"), post)}</footer>'

    if block_type == "divider":
        return "<hr>"

    if block_type == "mathematical_expression":
        return f'<pre class="screenshot-rich-math"><code>{shared.escape_html(block.get("expression") or "")}</code></pre>'

    if block_type == "anchor":
        return f'<span id="{rich_anchor_id(post, block.get("name"))}"></span>'

    if block_type == "list":
        items = block.get("items") or []
        ordered = any(item.get("value") is not None or item.get("type") for item in items if isinstance(item, dict))
        tag = "ol" if ordered else "ul"
        content = "".join(render_rich_list_item(item, post, lang, feed=feed) for item in items if isinstance(item, dict))
        return f"<{tag}>{content}</{tag}>"

    if block_type == "blockquote":
        credit = render_rich_credit(block.get("credit"), post)
        return f'<blockquote>{render_rich_blocks(block.get("blocks") or [], post, lang, feed=feed)}{credit}</blockquote>'

    if block_type == "pullquote":
        credit = render_rich_credit(block.get("credit"), post)
        return f'<blockquote class="is-pullquote"><p>{render_rich_inline(block.get("text"), post)}</p>{credit}</blockquote>'

    if block_type in {"collage", "slideshow"}:
        media = collect_rich_block_media(block.get("blocks") or [])
        rendered = render_media(media, post, lang, eager_first=False, feed=feed) if media else ""
        return f'<figure class="screenshot-rich-gallery is-{block_type}">{rendered}{render_rich_caption(block.get("caption"), post)}</figure>'

    if block_type == "table":
        rows = "".join(render_rich_table_row(row, post) for row in block.get("cells") or [] if isinstance(row, list))
        caption = render_rich_inline(block.get("caption"), post)
        caption_html = f"<caption>{caption}</caption>" if caption else ""
        classes = []
        if block.get("is_bordered"):
            classes.append("is-bordered")
        if block.get("is_striped"):
            classes.append("is-striped")
        class_name = f' class="{" ".join(classes)}"' if classes else ""
        return f'<div class="screenshot-rich-table"><table{class_name}>{caption_html}<tbody>{rows}</tbody></table></div>'

    if block_type == "details":
        opened = " open" if block.get("is_open") else ""
        return f'<details{opened}><summary>{render_rich_inline(block.get("summary"), post)}</summary>{render_rich_blocks(block.get("blocks") or [], post, lang, feed=feed)}</details>'

    if block_type == "map":
        location = block.get("location") or {}
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            return ""
        label = "Open map" if lang == "en" else "Открыть карту"
        href = f"https://www.openstreetmap.org/?mlat={latitude}&mlon={longitude}#map={block.get('zoom') or 15}/{latitude}/{longitude}"
        return f'<figure class="screenshot-rich-map"><a href="{shared.escape_attr(href)}" target="_blank" rel="noopener">{label}</a>{render_rich_caption(block.get("caption"), post)}</figure>'

    if block_type in {"photo", "video", "animation", "audio", "voice_note"}:
        media = block.get("media")
        rendered = render_media([media], post, lang, eager_first=False, feed=feed) if isinstance(media, dict) else ""
        unavailable = "" if rendered else f'<p class="screenshot-rich-unavailable">{"Media unavailable" if lang == "en" else "Медиа недоступно"}</p>'
        return f'<figure class="screenshot-rich-media">{rendered}{unavailable}{render_rich_caption(block.get("caption"), post)}</figure>'

    if block.get("text") is not None:
        return f'<p>{render_rich_inline(block.get("text"), post)}</p>'

    return render_rich_blocks(block.get("blocks") or [], post, lang, feed=feed)


def render_rich_list_item(item, post, lang="ru", *, feed=False):
    checkbox = ""
    if item.get("has_checkbox"):
        checked = " checked" if item.get("is_checked") else ""
        checkbox = f'<input type="checkbox" disabled{checked} aria-hidden="true">'
    value = f' value="{int(item["value"])}"' if item.get("value") is not None else ""
    return f'<li{value}>{checkbox}{render_rich_blocks(item.get("blocks") or [], post, lang, feed=feed)}</li>'


def render_rich_table_row(row, post):
    cells = "".join(render_rich_table_cell(cell, post) for cell in row if isinstance(cell, dict))
    return f"<tr>{cells}</tr>"


def render_rich_table_cell(cell, post):
    tag = "th" if cell.get("is_header") else "td"
    attrs = []
    for source, target in (("colspan", "colspan"), ("rowspan", "rowspan")):
        if cell.get(source):
            attrs.append(f'{target}="{int(cell[source])}"')
    styles = []
    if cell.get("align") in {"left", "center", "right"}:
        styles.append(f'text-align:{cell["align"]}')
    if cell.get("valign") in {"top", "middle", "bottom"}:
        styles.append(f'vertical-align:{cell["valign"]}')
    if styles:
        attrs.append(f'style="{";".join(styles)}"')
    attributes = f' {" ".join(attrs)}' if attrs else ""
    return f'<{tag}{attributes}>{render_rich_inline(cell.get("text"), post)}</{tag}>'


def render_rich_caption(caption, post):
    if not isinstance(caption, dict):
        return ""
    text = render_rich_inline(caption.get("text"), post)
    credit = render_rich_credit(caption.get("credit"), post)
    return f"<figcaption>{text}{credit}</figcaption>" if text or credit else ""


def render_rich_credit(value, post):
    credit = render_rich_inline(value, post)
    return f"<cite>{credit}</cite>" if credit else ""


def collect_rich_block_media(blocks):
    values = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if isinstance(block.get("media"), dict):
            values.append(block["media"])
        values.extend(collect_rich_block_media(block.get("blocks") or []))
    return values


def render_rich_inline(value, post):
    if isinstance(value, str):
        return escape_text_html(value)
    if isinstance(value, list):
        return "".join(render_rich_inline(item, post) for item in value)
    if not isinstance(value, dict):
        return ""

    rich_type = value.get("type")
    text = render_rich_inline(value.get("text"), post)
    wrappers = {
        "bold": "strong",
        "italic": "em",
        "underline": "u",
        "strikethrough": "s",
        "code": "code",
        "marked": "mark",
        "subscript": "sub",
        "superscript": "sup",
    }

    if rich_type in wrappers:
        tag = wrappers[rich_type]
        return f"<{tag}>{text}</{tag}>"
    if rich_type == "spoiler":
        return f'<span class="screenshot-rich-spoiler">{text}</span>'
    if rich_type == "custom_emoji":
        return shared.escape_html(value.get("alternative_text") or "")
    if rich_type == "mathematical_expression":
        return f'<code class="screenshot-rich-inline-math">{shared.escape_html(value.get("expression") or "")}</code>'
    if rich_type == "url":
        return render_rich_link(value.get("url"), text)
    if rich_type == "email_address":
        return render_rich_link(f'mailto:{value.get("email_address") or ""}', text)
    if rich_type == "phone_number":
        return render_rich_link(f'tel:{value.get("phone_number") or ""}', text)
    if rich_type == "mention":
        return render_rich_link(f'https://t.me/{value.get("username") or ""}', text)
    if rich_type == "text_mention" and value.get("user_id") is not None:
        return render_rich_link(f'tg://user?id={value["user_id"]}', text)
    if rich_type in {"anchor", "reference"}:
        name = value.get("name")
        return f'<span id="{rich_anchor_id(post, name)}">{text}</span>'
    if rich_type == "anchor_link":
        return f'<a href="#{rich_anchor_id(post, value.get("anchor_name"))}">{text}</a>'
    if rich_type == "reference_link":
        return f'<a href="#{rich_anchor_id(post, value.get("reference_name"))}">{text}</a>'
    return text


def render_rich_link(href, text):
    href = str(href or "")
    if not re.match(r"^(?:https?://|mailto:|tel:|tg://)", href, flags=re.IGNORECASE):
        return text
    return f'<a href="{shared.escape_attr(href)}" target="_blank" rel="noopener">{text}</a>'


def rich_anchor_id(post, name):
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(name or "top")).strip("-") or "top"
    return shared.escape_attr(f'rich-{post.get("id", "post")}-{safe_name}')


def render_reactions(reactions):
    items = "\n              ".join(
        f"<span>{shared.escape_html(reaction_label(reaction))}</span>"
        for reaction in reactions
    )
    return f"""<div class="screenshot-reactions">
              {items}
            </div>"""


def reaction_label(reaction):
    return f"{reaction.get('emoji')} {reaction.get('count')}"


def render_screenshots_feed(posts, lang="ru"):
    return shared.render_rss_feed(
        title=shared.CHANNEL_TITLE,
        description=f"New {shared.CHANNEL_TITLE} posts." if lang == "en" else f"Новые посты канала {shared.CHANNEL_TITLE}.",
        link=shared.localized_url("/screenshots/", lang),
        self_url=shared.localized_url("/screenshots/feed.xml", lang),
        items=[post_feed_item(post, lang) for post in posts[: shared.FEED_LIMIT]],
        lang=lang,
    )


def render_main_feed(posts, photos, lang="ru"):
    items = [post_feed_item(post, lang) for post in posts] + [shared.photo_feed_item(photo, lang) for photo in photos]
    items = sorted(items, key=lambda item: item["sortDate"], reverse=True)[: shared.FEED_LIMIT]
    return shared.render_rss_feed(
        title=shared.tr(lang, "site_name"),
        description=shared.tr(lang, "main_feed_description"),
        link=shared.localized_url("/", lang),
        self_url=shared.localized_url("/feed.xml", lang),
        items=items,
        lang=lang,
    )


def post_feed_item(post, lang="ru"):
    link = shared.localized_url(f"/screenshots/{post.get('id')}/", lang)
    media = shared.post_social_image(post)
    date = shared.post_datetime(post)
    return {
        "title": post_title(post, 120, lang),
        "link": link,
        "guid": link,
        "pubDate": date,
        "sortDate": date,
        "description": post_description(post, lang),
        "category": shared.CHANNEL_TITLE,
        "mediaUrl": media,
        "mediaType": shared.guess_mime_type(media) if media else "",
    }


def remove_stale_post_dirs(post_ids, screenshots_dir=SCREENSHOTS_DIR):
    for entry in screenshots_dir.iterdir():
        if not entry.is_dir() or not entry.name.isdigit() or entry.name in post_ids:
            continue
        publish_markdown.remove_page(entry)
        shutil.rmtree(entry)


def media_alt(post, index, lang="ru"):
    title = post_title(post, 90, lang)
    suffix = f"media {index + 1}" if lang == "en" else f"медиа {index + 1}"
    return title if index == 0 else f"{title}, {suffix}"


def post_title(post, max_length=72, lang="ru"):
    text = shared.post_text(post, lang)
    fallback = shared.tr(lang, "post_from").format(date=format_post_date(post, lang))
    return truncate_js_string(text or fallback, max_length)


def post_description(post, lang="ru"):
    text = shared.post_text(post, lang)
    fallback = shared.tr(lang, "post_by_date").format(date=format_post_date(post, lang))
    return truncate_js_string(text or fallback, 156)


def format_post_date(post, lang="ru"):
    value = post.get("date") or shared.post_datetime(post)
    date = shared.parse_date(value).astimezone(DISPLAY_TZ)
    if lang == "en":
        months = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ]
        return f"{months[date.month - 1]} {date.day}, {date.year}"

    months = [
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ]
    return f"{date.day} {months[date.month - 1]} {date.year} г."


def truncate_js_string(value, max_length):
    value = str(value)
    if utf16_code_units(value) <= max_length:
        return value
    return utf16_slice(value, max_length - 1).strip() + "…"


def utf16_code_units(value):
    return len(str(value).encode("utf-16-le", "surrogatepass")) // 2


def utf16_slice(value, code_units):
    data = str(value).encode("utf-16-le", "surrogatepass")[: code_units * 2]
    return data.decode("utf-16-le", "replace")


def escape_text_html(value=""):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def strip_line_end_whitespace(value=""):
    return re.sub(r"[ \t]+$", "", str(value), flags=re.MULTILINE)


if __name__ == "__main__":
    main()
