from __future__ import annotations

import json
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import feedparser
import requests
from dateutil import parser as date_parser

from news_crawler.models import Headline
from news_crawler.sources import load_sources, save_sources
from news_crawler.translation import Translator

COMMON_TZINFOS = {
    "UTC": 0,
    "GMT": 0,
    "EST": -5 * 3600,
    "EDT": -4 * 3600,
    "CST": -6 * 3600,
    "CDT": -5 * 3600,
    "MST": -7 * 3600,
    "MDT": -6 * 3600,
    "PST": -8 * 3600,
    "PDT": -7 * 3600,
}

REQUEST_TIMEOUT = 15
MAX_CONSECUTIVE_FAILURE_DAYS = 5
SOURCE_HEALTH_FILE = Path("data/source_health.json")
REMOVED_SOURCES_FILE = Path("data/removed_sources.json")
MAX_FETCH_WORKERS = 8
MAX_TRANSLATION_WORKERS = 8
USER_AGENT = "weekly-news-crawler/0.1 (+public-rss-collector; contact: local)"
LANGUAGE_BY_COUNTRY = {
    "DE": "de",
    "FR": "fr",
    "ES": "es",
}


def _load_source_health(path: Path = SOURCE_HEALTH_FILE) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _save_source_health(health: dict[str, dict], path: Path = SOURCE_HEALTH_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(health, f, indent=2, ensure_ascii=False)


def _load_removed_sources(path: Path = REMOVED_SOURCES_FILE) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(raw, list):
        return {}

    by_url: dict[str, dict] = {}
    for row in raw:
        if not isinstance(row, dict):
            continue
        feed_url = str(row.get("feed_url", "")).strip()
        if not feed_url:
            continue
        by_url[feed_url] = row
    return by_url


def _save_removed_sources(registry: dict[str, dict], path: Path = REMOVED_SOURCES_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(
        registry.values(),
        key=lambda x: (str(x.get("name", "")), str(x.get("feed_url", ""))),
    )
    with path.open("w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            dt = date_parser.parse(value, tzinfos=COMMON_TZINFOS)
        except (TypeError, ValueError, OverflowError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _extract_content(entry: object) -> str:
    content_parts: list[str] = []

    summary = (getattr(entry, "summary", "") or "").strip()
    if summary:
        content_parts.append(summary)

    description = (getattr(entry, "description", "") or "").strip()
    if description and description not in content_parts:
        content_parts.append(description)

    raw_content = getattr(entry, "content", None)
    if isinstance(raw_content, list):
        for part in raw_content:
            if not isinstance(part, dict):
                continue
            value = str(part.get("value", "")).strip()
            if value and value not in content_parts:
                content_parts.append(value)

    text = " ".join(content_parts)
    return text[:6000]


def _extract_image_url(entry: object) -> str:
    media_content = getattr(entry, "media_content", None)
    if isinstance(media_content, list):
        for item in media_content:
            if isinstance(item, dict):
                url = str(item.get("url", "")).strip()
                if url:
                    return url

    media_thumbnail = getattr(entry, "media_thumbnail", None)
    if isinstance(media_thumbnail, list):
        for item in media_thumbnail:
            if isinstance(item, dict):
                url = str(item.get("url", "")).strip()
                if url:
                    return url

    enclosures = getattr(entry, "enclosures", None)
    if isinstance(enclosures, list):
        for item in enclosures:
            if isinstance(item, dict):
                url = str(item.get("href", "")).strip()
                mime_type = str(item.get("type", "")).lower()
                is_image_url = bool(re.search(r"\.(jpg|jpeg|png|webp)$", url, re.I))
                if url and ("image" in mime_type or is_image_url):
                    return url

    return ""


def _fetch_feed(feed_url: str) -> bytes:
    response = requests.get(feed_url, timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    return response.content


def collect_headlines(days: int = 7) -> list[Headline]:
    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(days=days)
    now_iso = now_utc.isoformat()
    today_iso = now_utc.date().isoformat()
    sources = load_sources()
    health = _load_source_health()
    removed_registry = _load_removed_sources()
    translator = Translator()
    raw_rows: list[dict] = []
    reachable_count = 0
    skipped_count = 0
    daily_failure_increments = 0

    print(
        f"[collect] start | window_days={days} | configured_sources={len(sources)} | "
        f"timeout={REQUEST_TIMEOUT}s"
    )

    fetch_results: dict[str, tuple[str, bytes | Exception]] = {}
    max_workers = min(MAX_FETCH_WORKERS, max(1, len(sources)))
    print(f"[collect] fetching feeds with {max_workers} worker(s)")
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_fetch_feed, source.feed_url): source for source in sources}
        for future in as_completed(futures):
            source = futures[future]
            try:
                fetch_results[source.name] = ("ok", future.result())
            except Exception as exc:  # noqa: BLE001 - resilient crawler behavior
                fetch_results[source.name] = ("error", exc)

    for source in sources:
        state = health.get(source.name, {})
        updated_today = state.get("last_health_update_date") == today_iso
        status, payload = fetch_results.get(
            source.name, ("error", RuntimeError("source fetch did not return a result"))
        )
        if status == "error":
            exc = payload
            fail_count = int(state.get("consecutive_failures", 0))
            total_failures = int(state.get("total_failures", 0))
            if not updated_today:
                fail_count += 1
                total_failures += 1
                daily_failure_increments += 1
            health[source.name] = {
                "country": source.country,
                "feed_url": source.feed_url,
                "consecutive_failures": fail_count,
                "total_failures": total_failures,
                "last_error": str(exc),
                "last_failed_at": now_iso,
                "last_success_at": state.get("last_success_at"),
                "last_health_update_date": (
                    today_iso if not updated_today else state.get("last_health_update_date")
                ),
                "last_health_outcome": "failure",
                "active": True,
            }
            skipped_count += 1
            print(f"[warn] skipped {source.name} ({fail_count}/{MAX_CONSECUTIVE_FAILURE_DAYS})")
            continue

        total_failures = int(state.get("total_failures", 0))
        # Reset the consecutive failure streak as soon as the source is reachable.
        # If the source already failed earlier today, we allow this same-day success
        # to clear the streak but still keep "once-daily" failure increments.
        reset_streak = (not updated_today) or state.get("last_health_outcome") == "failure"
        health[source.name] = {
            "country": source.country,
            "feed_url": source.feed_url,
            "consecutive_failures": (
                0 if reset_streak else int(state.get("consecutive_failures", 0))
            ),
            "total_failures": total_failures,
            "last_error": None,
            "last_failed_at": state.get("last_failed_at"),
            "last_success_at": now_iso,
            "last_health_update_date": (
                today_iso if not updated_today else state.get("last_health_update_date")
            ),
            "last_health_outcome": "success",
            "active": True,
        }
        reachable_count += 1

        feed = feedparser.parse(payload)
        for entry in feed.entries:
            published = _parse_date(
                getattr(entry, "published", None)
                or getattr(entry, "updated", None)
                or getattr(entry, "created", None)
            )
            if not published or published < cutoff:
                continue
            title = (getattr(entry, "title", "") or "").strip()
            link = (getattr(entry, "link", "") or "").strip()
            summary = (getattr(entry, "summary", "") or "").strip()
            content = _extract_content(entry)
            image_url = _extract_image_url(entry)
            if not title or not link:
                continue
            raw_rows.append(
                {
                    "source_name": source.name,
                    "source_country": source.country,
                    "source_weight": source.reliability_weight,
                    "title": title,
                    "link": link,
                    "image_url": image_url,
                    "published_at": published,
                    "summary": summary,
                    "content": content,
                }
            )
    print(
        f"[collect] fetch summary | reachable={reachable_count} | skipped={skipped_count} | "
        f"daily_failure_increments={daily_failure_increments} | collected_rows={len(raw_rows)}"
    )

    def _translate_row(row: dict) -> Headline:
        fallback_language = LANGUAGE_BY_COUNTRY.get(str(row["source_country"]).upper())
        detected_language, title, summary, content = translator.translate_record(
            row["title"],
            row["summary"],
            row["content"],
            fallback_language=fallback_language,
        )
        return Headline(
            source_name=row["source_name"],
            source_country=row["source_country"],
            detected_language=detected_language,
            source_weight=row["source_weight"],
            title=title,
            link=row["link"],
            image_url=row["image_url"],
            published_at=row["published_at"],
            summary=summary,
            content=content,
        )

    headlines: list[Headline] = []
    translation_workers = min(MAX_TRANSLATION_WORKERS, max(1, len(raw_rows)))
    print(
        f"[collect] translating records with {translation_workers} worker(s) | "
        f"input_rows={len(raw_rows)}"
    )
    with ThreadPoolExecutor(max_workers=translation_workers) as executor:
        for translated in executor.map(_translate_row, raw_rows):
            headlines.append(translated)
    translated_count = sum(1 for h in headlines if str(h.detected_language).lower() != "en")
    print(
        f"[collect] translation summary | translated_non_english={translated_count} | "
        f"final_headlines={len(headlines)}"
    )

    to_remove: set[str] = set()
    for source in sources:
        state = health.get(source.name, {})
        if int(state.get("consecutive_failures", 0)) >= MAX_CONSECUTIVE_FAILURE_DAYS:
            to_remove.add(source.name)

    if to_remove:
        remaining_sources = [source for source in sources if source.name not in to_remove]
        save_sources(remaining_sources)
        removed_names: list[str] = []
        for source in sources:
            if source.name not in to_remove:
                continue
            state = health.get(source.name, {})
            health[source.name] = {
                **state,
                "active": False,
                "removed_from_sources_at": now_iso,
            }
            removed_names.append(source.name)
            removed_registry[source.feed_url] = {
                "name": source.name,
                "country": source.country,
                "feed_url": source.feed_url,
                "removed_at": now_iso,
                "reason": (
                    f"{MAX_CONSECUTIVE_FAILURE_DAYS}/{MAX_CONSECUTIVE_FAILURE_DAYS} "
                    "consecutive daily failures"
                ),
                "consecutive_failures_at_removal": int(state.get("consecutive_failures", 0)),
                "total_failures_at_removal": int(state.get("total_failures", 0)),
                "last_error": state.get("last_error"),
            }
            print(
                "[info] removed source after repeated failures: "
                f"{source.name} (>= {MAX_CONSECUTIVE_FAILURE_DAYS} failed days)"
            )
        print(
            f"[collect] removed_sources={len(removed_names)} | "
            f"registry_file={REMOVED_SOURCES_FILE}"
        )

    _save_source_health(health)
    _save_removed_sources(removed_registry)
    print(f"[collect] done | source_health_file={SOURCE_HEALTH_FILE}")
    return headlines


def to_dict_rows(headlines: Iterable[Headline]) -> list[dict]:
    rows: list[dict] = []
    for h in headlines:
        rows.append(
            {
                "source_name": h.source_name,
                "source_country": h.source_country,
                "detected_language": h.detected_language,
                "source_weight": h.source_weight,
                "title": h.title,
                "link": h.link,
                "image_url": h.image_url,
                "published_at": h.published_at.isoformat(),
                "summary": h.summary,
                "content": h.content,
            }
        )
    return rows
