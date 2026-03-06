from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from news_crawler.models import Headline, ProcessedHeadline

TOPIC_KEYWORDS = {
    "Politics": {"election", "parliament", "president", "government", "policy", "minister"},
    "Economy": {"economy", "inflation", "rates", "gdp", "market", "bank", "stocks", "jobs"},
    "Technology": {"ai", "technology", "tech", "chip", "software", "cyber", "startup"},
    "Health": {"health", "disease", "hospital", "vaccine", "medical", "covid"},
    "Climate": {"climate", "weather", "wildfire", "emissions", "flood", "storm"},
    "Conflict": {"war", "attack", "military", "missile", "ceasefire", "troops"},
    "Business": {"company", "earnings", "acquisition", "merger", "ceo", "revenue"},
    "Science": {"research", "science", "study", "space", "nasa", "discovery"},
}

TRACKING_QUERY_PREFIXES = ("utm_", "fbclid", "gclid", "mc_", "ref")

CLUSTER_TIME_WINDOW_HOURS = 48
CLUSTER_MATCH_THRESHOLD = 0.34
EVENT_CLUSTER_TIME_WINDOW_HOURS = 5 * 24
EVENT_CLUSTER_MATCH_THRESHOLD = 0.24

TOPIC_NEIGHBORS = {
    frozenset({"Economy", "Business"}),
    frozenset({"Politics", "Conflict"}),
    frozenset({"Technology", "Science"}),
}

STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "with",
    "this",
    "from",
    "your",
    "have",
    "will",
    "into",
    "about",
    "after",
    "before",
    "over",
    "under",
    "amid",
    "live",
    "update",
    "updates",
    "breaking",
    "video",
    "videos",
    "photo",
    "photos",
    "says",
    "said",
    "say",
    "news",
    "nachrichten",
    "der",
    "die",
    "das",
    "den",
    "dem",
    "des",
    "ein",
    "eine",
    "einer",
    "einem",
    "und",
    "oder",
    "nicht",
    "mit",
    "aus",
    "bei",
    "auf",
    "von",
    "ist",
    "sind",
    "war",
    "waren",
    "wird",
    "werden",
    "mehr",
    "weniger",
}

SENTENCE_SPLIT_REGEX = re.compile(r"(?<=[.!?])\s+")
EVENT_TOKEN_MIN_LENGTH = 5
EVENT_BUCKET_MIN_TOKENS = 3
EVENT_BUCKET_MAX_TOKENS = 4
TITLE_ANCHOR_MIN_LENGTH = 5


def normalize_url(url: str) -> str:
    parsed = urlparse(url)
    filtered_query = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        if any(k.lower().startswith(prefix) for prefix in TRACKING_QUERY_PREFIXES):
            continue
        filtered_query.append((k, v))
    clean = parsed._replace(query=urlencode(filtered_query), fragment="")
    return urlunparse(clean)


def normalize_title(title: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", title.casefold(), flags=re.UNICODE)
    cleaned = cleaned.replace("_", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _strip_html(text: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", no_tags).strip()


def _truncate_text(text: str, max_chars: int = 1600) -> str:
    normalized = _strip_html(text)
    if len(normalized) <= max_chars:
        return normalized
    return normalized[:max_chars].rsplit(" ", 1)[0].strip()


def _tokenize(text: str) -> set[str]:
    lowered = _strip_html(text).casefold()
    lowered = re.sub(r"[^\w\s]", " ", lowered, flags=re.UNICODE)
    lowered = lowered.replace("_", " ")
    tokens = []
    for token in lowered.split():
        if len(token) < 3 or token.isdigit() or token in STOPWORDS:
            continue
        tokens.append(token)
    return set(tokens)


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    return len(left & right) / max(1, len(left | right))


def _topic_compatibility(topic_a: str, topic_b: str) -> float:
    if topic_a == topic_b:
        return 1.0
    if topic_a == "General" or topic_b == "General":
        return 0.85
    if frozenset({topic_a, topic_b}) in TOPIC_NEIGHBORS:
        return 0.75
    return 0.35


def classify_topic(title: str, summary: str) -> str:
    text = f"{title} {_strip_html(summary)}".lower()
    scores = defaultdict(int)
    for topic, keywords in TOPIC_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                scores[topic] += 1
    if not scores:
        return "General"
    return max(scores.items(), key=lambda x: x[1])[0]


def _cluster_key(topic: str, title: str) -> str:
    normalized = normalize_title(title)
    key_material = normalized if normalized else title.casefold().strip()
    base = f"{topic}:{key_material}".encode("utf-8", errors="ignore")
    return hashlib.sha1(base).hexdigest()[:16]


def _recency_factor(published_at: datetime) -> float:
    now = datetime.now(timezone.utc)
    age_hours = max((now - published_at).total_seconds() / 3600.0, 0.0)
    return math.exp(-age_hours / 96.0)


def _build_cluster(
    headline: Headline, topic: str, title_tokens: set[str], all_tokens: set[str]
) -> dict:
    event_bucket = _event_bucket(topic, title_tokens, all_tokens)
    return {
        "topic_counts": Counter([topic]),
        "representative_title": headline.title,
        "latest": headline.published_at,
        "title_tokens": set(title_tokens),
        "all_tokens": set(all_tokens),
        "event_bucket": event_bucket,
        "items": [(headline, topic, title_tokens, all_tokens)],
    }


def _event_bucket(topic: str, title_tokens: set[str], all_tokens: set[str]) -> str | None:
    # Use title-heavy bucket keys so broad article-body vocabulary does not
    # collapse unrelated stories into one long-running event cluster.
    token_space = {
        token
        for token in title_tokens
        if len(token) >= EVENT_TOKEN_MIN_LENGTH and not token.isdigit()
    }
    if len(token_space) < EVENT_BUCKET_MIN_TOKENS:
        return None

    ordered = sorted(title_tokens, key=lambda token: (-len(token), token))
    for token in sorted(all_tokens, key=lambda token: (-len(token), token)):
        if len(token) < EVENT_TOKEN_MIN_LENGTH or token.isdigit():
            continue
        if token not in ordered:
            ordered.append(token)

    bucket_tokens = ordered[:EVENT_BUCKET_MAX_TOKENS]
    if len(bucket_tokens) < EVENT_BUCKET_MIN_TOKENS:
        return None
    canonical_tokens = "-".join(sorted(bucket_tokens))
    return f"{topic.lower()}::{canonical_tokens}"


def _cluster_sources(items: list[tuple]) -> list[str]:
    return sorted({item[0].source_name for item in items})


def _cluster_summary(items: list[tuple], topic: str) -> str:
    sources = _cluster_sources(items)
    source_preview = ", ".join(sources[:4])
    if len(sources) > 4:
        source_preview = f"{source_preview}, +{len(sources) - 4} more"

    sentence_candidates: list[str] = []
    seen: set[str] = set()
    for item in items:
        headline = item[0]
        merged_text = f"{headline.summary} {headline.content}".strip()
        for sentence in SENTENCE_SPLIT_REGEX.split(_strip_html(merged_text)):
            cleaned = sentence.strip()
            if len(cleaned) < 50 or len(cleaned) > 220:
                continue
            lowered = cleaned.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            sentence_candidates.append(cleaned)
            if len(sentence_candidates) >= 2:
                break
        if len(sentence_candidates) >= 2:
            break

    details = " ".join(sentence_candidates).strip()
    if not details:
        details = "Multiple outlets report related developments on this story."

    return f"{topic} story covered by {len(sources)} sources ({source_preview}). {details}"


def _consecutive_day_streak(dates: set[date]) -> int:
    if not dates:
        return 0
    ordered = sorted(dates, reverse=True)
    streak = 1
    for idx in range(1, len(ordered)):
        if ordered[idx - 1] - ordered[idx] == timedelta(days=1):
            streak += 1
        else:
            break
    return streak


def _cluster_similarity(
    cluster: dict,
    topic: str,
    title_tokens: set[str],
    all_tokens: set[str],
    published_at: datetime,
) -> float:
    cluster_topic = cluster["topic_counts"].most_common(1)[0][0]
    topic_score = _topic_compatibility(cluster_topic, topic)
    title_jaccard = _jaccard(title_tokens, cluster["title_tokens"])
    all_jaccard = _jaccard(all_tokens, cluster["all_tokens"])

    normalized_incoming = " ".join(sorted(title_tokens))
    normalized_cluster = normalize_title(cluster["representative_title"])
    seq_score = SequenceMatcher(None, normalized_incoming, normalized_cluster).ratio()

    age_hours = abs((cluster["latest"] - published_at).total_seconds()) / 3600.0
    time_score = max(0.0, 1.0 - min(age_hours / CLUSTER_TIME_WINDOW_HOURS, 1.0))

    score = (
        0.45 * title_jaccard
        + 0.25 * all_jaccard
        + 0.15 * seq_score
        + 0.10 * topic_score
        + 0.05 * time_score
    )
    incoming_bucket = _event_bucket(topic, title_tokens, all_tokens)
    cluster_bucket = cluster.get("event_bucket")
    if incoming_bucket and incoming_bucket == cluster_bucket:
        score += 0.06
    return min(score, 1.0)


def _title_anchor_match(cluster_title_tokens: set[str], incoming_title_tokens: set[str]) -> bool:
    shared = cluster_title_tokens & incoming_title_tokens
    if not shared:
        return False

    min_len = min(len(cluster_title_tokens), len(incoming_title_tokens))
    required_shared = 1 if min_len <= 3 else 2
    if len(shared) < required_shared:
        return False

    long_shared = {token for token in shared if len(token) >= TITLE_ANCHOR_MIN_LENGTH}
    required_long_shared = 1 if required_shared == 1 else 2
    if len(long_shared) >= required_long_shared:
        return True

    # Allow close paraphrases with high headline token overlap.
    return _jaccard(cluster_title_tokens, incoming_title_tokens) >= 0.45


def process_headlines(headlines: list[Headline]) -> list[ProcessedHeadline]:
    # Stage 1: dedupe by normalized URL, keep the newest
    by_url: dict[str, Headline] = {}
    for h in headlines:
        clean_url = normalize_url(h.link)
        if clean_url not in by_url or h.published_at > by_url[clean_url].published_at:
            by_url[clean_url] = Headline(
                source_name=h.source_name,
                source_country=h.source_country,
                detected_language=h.detected_language,
                source_weight=h.source_weight,
                title=h.title,
                link=clean_url,
                image_url=h.image_url,
                published_at=h.published_at,
                summary=h.summary,
                content=h.content,
            )

    # Stage 2: cluster by token overlap + topic compatibility + time window
    clusters: list[dict] = []
    ordered_items = sorted(by_url.values(), key=lambda x: x.published_at, reverse=True)
    for h in ordered_items:
        topic = classify_topic(h.title, h.summary)
        title_tokens = _tokenize(h.title)
        all_tokens = _tokenize(
            f"{h.title} {_truncate_text(h.summary, 800)} {_truncate_text(h.content, 1200)}"
        )
        incoming_bucket = _event_bucket(topic, title_tokens, all_tokens)

        best_cluster = None
        best_score = 0.0
        for cluster in clusters:
            same_bucket = incoming_bucket and cluster.get("event_bucket") == incoming_bucket
            time_window_hours = (
                EVENT_CLUSTER_TIME_WINDOW_HOURS if same_bucket else CLUSTER_TIME_WINDOW_HOURS
            )
            if abs((cluster["latest"] - h.published_at).total_seconds()) > time_window_hours * 3600:
                continue
            if not _title_anchor_match(cluster["title_tokens"], title_tokens):
                continue
            score = _cluster_similarity(cluster, topic, title_tokens, all_tokens, h.published_at)
            if score > best_score:
                best_cluster = cluster
                best_score = score

        match_threshold = (
            EVENT_CLUSTER_MATCH_THRESHOLD if incoming_bucket else CLUSTER_MATCH_THRESHOLD
        )
        if best_cluster is not None and best_score >= match_threshold:
            best_cluster["items"].append((h, topic, title_tokens, all_tokens))
            best_cluster["title_tokens"] |= title_tokens
            best_cluster["all_tokens"] |= all_tokens
            best_cluster["topic_counts"][topic] += 1
            if not best_cluster.get("event_bucket"):
                best_cluster["event_bucket"] = incoming_bucket
            if h.published_at > best_cluster["latest"]:
                best_cluster["latest"] = h.published_at
        else:
            clusters.append(_build_cluster(h, topic, title_tokens, all_tokens))

    # Stage 3: score
    out: list[ProcessedHeadline] = []
    for cluster in clusters:
        items = cluster["items"]
        cluster_topic = cluster["topic_counts"].most_common(1)[0][0]
        source_names = {item[0].source_name for item in items}
        avg_weight = sum(item[0].source_weight for item in items) / len(items)
        # Log curve: additional sources keep helping, but marginal gain decreases.
        # 12+ sources approaches full corroboration without a hard gate at 5.
        corroboration = min(math.log1p(len(source_names)) / math.log1p(12), 1.0)
        unique_days = {item[0].published_at.date() for item in items}
        consecutive_days = _consecutive_day_streak(unique_days)
        active_days = len(unique_days)
        streak_bonus = min(max(consecutive_days - 1, 0), 6) * 2.5
        coverage_bonus = min(max(active_days - 1, 0), 7) * 1.0
        cluster_id = _cluster_key(cluster_topic, cluster["representative_title"])
        cluster_summary = _cluster_summary(items, cluster_topic)

        for item in items:
            headline = item[0]
            recency = _recency_factor(headline.published_at)
            base_score = 100.0 * (0.5 * avg_weight + 0.3 * corroboration + 0.2 * recency)
            score = min(base_score + streak_bonus + coverage_bonus, 100.0)
            out.append(
                ProcessedHeadline(
                    cluster_id=cluster_id,
                    topic=cluster_topic,
                    cluster_summary=cluster_summary,
                    cluster_score=round(score, 2),
                    consecutive_days=consecutive_days,
                    active_days=active_days,
                    confidence_score=round(score, 2),
                    corroborating_sources=len(source_names),
                    source_name=headline.source_name,
                    source_country=headline.source_country,
                    detected_language=headline.detected_language,
                    title=headline.title,
                    link=headline.link,
                    image_url=headline.image_url,
                    published_at_iso=headline.published_at.isoformat(),
                    summary=headline.summary,
                    content=headline.content,
                )
            )
    return out


def processed_to_rows(processed: list[ProcessedHeadline]) -> list[dict]:
    return [
        {
            "cluster_id": p.cluster_id,
            "topic": p.topic,
            "cluster_summary": p.cluster_summary,
            "cluster_score": p.cluster_score,
            "consecutive_days": p.consecutive_days,
            "active_days": p.active_days,
            "confidence_score": p.confidence_score,
            "corroborating_sources": p.corroborating_sources,
            "source_name": p.source_name,
            "source_country": p.source_country,
            "detected_language": p.detected_language,
            "title": p.title,
            "link": p.link,
            "image_url": p.image_url,
            "published_at": p.published_at_iso,
            "summary": p.summary,
            "content": p.content,
        }
        for p in processed
    ]
