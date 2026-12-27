"""Use translations from the release alongside the live, read-only media manifests."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import publish_markdown
import telegram_previews


ROOT = Path(__file__).resolve().parent.parent
# Each deployed release has its own snapshot outside the Nginx document root.
SNAPSHOT = (ROOT.parent / f".{ROOT.name}.english.json" if ROOT.parent.name == "releases"
            else ROOT / ".english.json")
MANIFESTS = {"posts": "assets/telegram/posts.json", "photos": "assets/photos/photos.json"}


def source_key(item, collection):
    if collection == "posts":
        source = [item.get(field) for field in ("text", "entities", "richContent")]
    else:
        location = item.get("location") or {}
        source = [item.get("caption"), item.get("alt"), location.get("label") or location.get("name")]
    return hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()


def translations(items, collection):
    return {
        str(item["id"]): {"source": source_key(item, collection), "en": item["translations"]["en"]}
        for item in items if (item.get("translations") or {}).get("en")
    }


def apply(items, collection, entries):
    applied = {}
    for item in items:
        entry = entries.get(str(item["id"]))
        if not entry or entry["source"] != source_key(item, collection):
            continue
        current = (item.get("translations") or {}).get("en")
        if current and (current.get("translatedAt") or "") >= (entry["en"].get("translatedAt") or ""):
            continue
        item["translations"] = {**(item.get("translations") or {}), "en": entry["en"]}
        applied[str(item["id"])] = entry
    return applied


def apply_release_translations(items, collection):
    if SNAPSHOT.is_file():
        apply(items, collection, json.loads(SNAPSHOT.read_text(encoding="utf-8"))[collection])


def read_manifest(path, collection):
    items = json.loads(path.read_text(encoding="utf-8"))[collection] if path.exists() else []
    apply_release_translations(items, collection)
    if collection == "posts":
        telegram_previews.attach(items)
    return items


def feed_attribute(directory, collection, items):
    """The interactive English feed must use the same records as the static pages."""
    if not SNAPSHOT.is_file():
        return ""
    target = directory / f"{collection}.json"
    publish_markdown.write_changed(target, json.dumps({collection: items}, ensure_ascii=False, separators=(",", ":")))
    return f' data-feed-src="/{target.relative_to(ROOT).as_posix()}"'


def package(target):
    # git archive excludes the two shared asset trees. Only include translations
    # for unchanged records that are still present in the downloaded manifests.
    snapshot = {}
    for collection, path in MANIFESTS.items():
        committed = json.loads(subprocess.check_output(["git", "show", f"HEAD:{path}"], cwd=ROOT))
        entries = translations(committed[collection], collection)
        local = ROOT / path
        payload = json.loads(local.read_text(encoding="utf-8"))
        items = payload[collection]
        snapshot[collection] = apply(items, collection, entries)
        if snapshot[collection]:
            # Keep subsequent local generation in sync without writing to shared storage.
            payload["translationUpdatedAt"] = max(payload.get("translationUpdatedAt") or "",
                                                  committed.get("translationUpdatedAt") or "")
            local.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    package(Path(sys.argv[1]))
