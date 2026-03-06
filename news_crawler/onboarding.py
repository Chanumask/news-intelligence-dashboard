from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import feedparser
import requests

from news_crawler.collector import USER_AGENT
from news_crawler.sources import DEFAULT_SOURCES_FILE, Source, load_sources, save_sources

REMOVED_SOURCES_FILE = Path("data/removed_sources.json")
ONBOARDING_REPORT_FILE = Path("data/source_onboarding_report.json")
REQUEST_TIMEOUT = 12
MAX_SAMPLE_ITEMS = 12
MIN_VALID_ITEMS = 3
MIN_VALID_RATIO = 0.6


@dataclass
class OnboardingResult:
    name: str
    country: str
    feed_url: str
    reliability_weight: float
    status: str
    reason: str
    http_status: int | None
    sample_items: int
    valid_items: int
    valid_ratio: float


def load_removed_registry(path: Path = REMOVED_SOURCES_FILE) -> list[dict]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(raw, list):
        return []
    return [row for row in raw if isinstance(row, dict)]


def _is_removed_candidate(
    candidate: Source, by_name: dict[str, dict], by_url: dict[str, dict]
) -> tuple[bool, str]:
    removed_name = by_name.get(candidate.name.casefold())
    removed_url = by_url.get(candidate.feed_url.strip().casefold())
    if removed_url is None and removed_name is None:
        return False, ""
    match = removed_url or removed_name
    removed_at = str(match.get("removed_at", "")).strip()
    reason = str(match.get("reason", "")).strip()
    if removed_at and reason:
        return True, f"listed in removed_sources ({removed_at}, {reason})"
    if removed_at:
        return True, f"listed in removed_sources ({removed_at})"
    return True, "listed in removed_sources"


def _candidate_quality(feed_bytes: bytes) -> tuple[int, int, float]:
    parsed = feedparser.parse(feed_bytes)
    items = list(parsed.entries)[:MAX_SAMPLE_ITEMS]
    sample_items = len(items)
    if sample_items == 0:
        return 0, 0, 0.0

    valid_items = 0
    for entry in items:
        title = str(getattr(entry, "title", "") or "").strip()
        link = str(getattr(entry, "link", "") or "").strip()
        if title and link:
            valid_items += 1

    valid_ratio = valid_items / sample_items if sample_items else 0.0
    return sample_items, valid_items, valid_ratio


def _fetch_feed_bytes(feed_url: str) -> tuple[bytes | None, int | None, str | None]:
    try:
        response = requests.get(
            feed_url,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
        )
    except Exception as exc:  # noqa: BLE001
        return None, None, f"unreachable: {exc}"

    if response.status_code >= 400:
        return None, int(response.status_code), f"http_status={response.status_code}"

    return response.content, int(response.status_code), None


def load_candidate_sources(path: Path) -> list[Source]:
    if not path.exists():
        raise FileNotFoundError(f"Candidate source file not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Candidate source file must be a JSON array: {path}")

    out: list[Source] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name", "")).strip()
        country = str(row.get("country", "")).strip().upper()
        feed_url = str(row.get("feed_url", "")).strip()
        reliability_weight = float(row.get("reliability_weight", 0.8))
        if not name or not country or not feed_url:
            continue
        out.append(
            Source(
                name=name,
                country=country,
                feed_url=feed_url,
                reliability_weight=reliability_weight,
            )
        )
    return out


def evaluate_candidates(candidates: list[Source], existing: list[Source]) -> list[OnboardingResult]:
    removed_rows = load_removed_registry()
    removed_by_name = {
        str(row.get("name", "")).strip().casefold(): row
        for row in removed_rows
        if str(row.get("name", "")).strip()
    }
    removed_by_url = {
        str(row.get("feed_url", "")).strip().casefold(): row
        for row in removed_rows
        if str(row.get("feed_url", "")).strip()
    }

    existing_names = {s.name.casefold() for s in existing}
    existing_urls = {s.feed_url.strip().casefold() for s in existing}

    results: list[OnboardingResult] = []
    for candidate in candidates:
        candidate_url_key = candidate.feed_url.strip().casefold()
        candidate_name_key = candidate.name.casefold()
        if candidate_name_key in existing_names or candidate_url_key in existing_urls:
            results.append(
                OnboardingResult(
                    name=candidate.name,
                    country=candidate.country,
                    feed_url=candidate.feed_url,
                    reliability_weight=candidate.reliability_weight,
                    status="rejected",
                    reason="already configured",
                    http_status=None,
                    sample_items=0,
                    valid_items=0,
                    valid_ratio=0.0,
                )
            )
            continue

        removed, removed_reason = _is_removed_candidate(
            candidate,
            by_name=removed_by_name,
            by_url=removed_by_url,
        )
        if removed:
            results.append(
                OnboardingResult(
                    name=candidate.name,
                    country=candidate.country,
                    feed_url=candidate.feed_url,
                    reliability_weight=candidate.reliability_weight,
                    status="rejected",
                    reason=removed_reason,
                    http_status=None,
                    sample_items=0,
                    valid_items=0,
                    valid_ratio=0.0,
                )
            )
            continue

        payload, status_code, fetch_error = _fetch_feed_bytes(candidate.feed_url)
        if payload is None:
            results.append(
                OnboardingResult(
                    name=candidate.name,
                    country=candidate.country,
                    feed_url=candidate.feed_url,
                    reliability_weight=candidate.reliability_weight,
                    status="rejected",
                    reason=fetch_error or "unreachable",
                    http_status=status_code,
                    sample_items=0,
                    valid_items=0,
                    valid_ratio=0.0,
                )
            )
            continue

        sample_items, valid_items, valid_ratio = _candidate_quality(payload)
        if sample_items < MIN_VALID_ITEMS:
            reason = f"insufficient sample size ({sample_items} < {MIN_VALID_ITEMS})"
            status = "rejected"
        elif valid_items < MIN_VALID_ITEMS:
            reason = f"insufficient valid entries ({valid_items} < {MIN_VALID_ITEMS})"
            status = "rejected"
        elif valid_ratio < MIN_VALID_RATIO:
            reason = f"low valid ratio ({valid_ratio:.2f} < {MIN_VALID_RATIO:.2f})"
            status = "rejected"
        else:
            reason = "passed removed-list, reachability, and sample quality checks"
            status = "accepted"

        results.append(
            OnboardingResult(
                name=candidate.name,
                country=candidate.country,
                feed_url=candidate.feed_url,
                reliability_weight=candidate.reliability_weight,
                status=status,
                reason=reason,
                http_status=status_code,
                sample_items=sample_items,
                valid_items=valid_items,
                valid_ratio=round(valid_ratio, 3),
            )
        )

    return results


def write_onboarding_report(
    results: list[OnboardingResult], path: Path = ONBOARDING_REPORT_FILE
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serializable = [asdict(result) for result in results]
    path.write_text(json.dumps(serializable, indent=2, ensure_ascii=False), encoding="utf-8")


def apply_accepted(
    results: list[OnboardingResult], sources_file: Path = DEFAULT_SOURCES_FILE
) -> int:
    existing = load_sources(sources_file)
    existing_names = {s.name.casefold() for s in existing}
    existing_urls = {s.feed_url.strip().casefold() for s in existing}
    accepted_new: list[Source] = []

    for result in results:
        if result.status != "accepted":
            continue
        name_key = result.name.casefold()
        url_key = result.feed_url.strip().casefold()
        if name_key in existing_names or url_key in existing_urls:
            continue
        accepted_new.append(
            Source(
                name=result.name,
                country=result.country,
                feed_url=result.feed_url,
                reliability_weight=result.reliability_weight,
            )
        )
        existing_names.add(name_key)
        existing_urls.add(url_key)

    if accepted_new:
        save_sources([*existing, *accepted_new], sources_file)
    return len(accepted_new)
