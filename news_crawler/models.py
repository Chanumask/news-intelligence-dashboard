from dataclasses import dataclass
from datetime import datetime


@dataclass
class Headline:
    source_name: str
    source_country: str
    detected_language: str
    source_weight: float
    title: str
    link: str
    image_url: str
    published_at: datetime
    summary: str
    content: str


@dataclass
class ProcessedHeadline:
    cluster_id: str
    topic: str
    cluster_summary: str
    cluster_score: float
    consecutive_days: int
    active_days: int
    confidence_score: float
    corroborating_sources: int
    source_name: str
    source_country: str
    detected_language: str
    title: str
    link: str
    image_url: str
    published_at_iso: str
    summary: str
    content: str
