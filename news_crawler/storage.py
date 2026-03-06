from __future__ import annotations

import json
import sqlite3
from pathlib import Path


def ensure_data_dir(path: str = "data") -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_jsonl(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_json(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)


def write_sqlite(db_path: Path, table: str, rows: list[dict]) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(
            f"""
            CREATE TABLE {table} (
                cluster_id TEXT,
                topic TEXT,
                cluster_summary TEXT,
                cluster_score REAL,
                consecutive_days INTEGER,
                active_days INTEGER,
                confidence_score REAL,
                corroborating_sources INTEGER,
                source_name TEXT,
                source_country TEXT,
                detected_language TEXT,
                title TEXT,
                link TEXT,
                image_url TEXT,
                published_at TEXT,
                summary TEXT,
                content TEXT
            )
            """
        )
        conn.executemany(
            f"""
            INSERT INTO {table} (
                cluster_id, topic, cluster_summary, cluster_score, consecutive_days, active_days,
                confidence_score, corroborating_sources,
                source_name, source_country, detected_language, title, link,
                image_url, published_at, summary, content
            ) VALUES (
                :cluster_id, :topic, :cluster_summary, :cluster_score,
                :consecutive_days, :active_days,
                :confidence_score, :corroborating_sources,
                :source_name, :source_country, :detected_language, :title, :link,
                :image_url, :published_at, :summary, :content
            )
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()
