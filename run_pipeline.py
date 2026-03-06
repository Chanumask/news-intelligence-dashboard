from __future__ import annotations

from collections import Counter, defaultdict
from time import perf_counter

from news_crawler.collector import collect_headlines, to_dict_rows
from news_crawler.processor import process_headlines, processed_to_rows
from news_crawler.storage import ensure_data_dir, write_json, write_jsonl, write_sqlite


def main() -> None:
    pipeline_start = perf_counter()
    data_dir = ensure_data_dir()
    print(f"[pipeline] start | output_dir={data_dir}")

    collect_start = perf_counter()
    raw = collect_headlines(days=7)
    collect_secs = perf_counter() - collect_start
    raw_rows = to_dict_rows(raw)
    write_jsonl(raw_rows, data_dir / "raw_headlines.jsonl")
    print(
        f"[pipeline] stage=collect | rows={len(raw_rows)} | "
        f"duration={collect_secs:.2f}s | output={data_dir / 'raw_headlines.jsonl'}"
    )

    process_start = perf_counter()
    processed = process_headlines(raw)
    process_secs = perf_counter() - process_start
    processed_rows = processed_to_rows(processed)
    write_json(processed_rows, data_dir / "processed_headlines.json")
    write_sqlite(data_dir / "news.db", "headlines", processed_rows)
    print(
        f"[pipeline] stage=process | rows={len(processed_rows)} | "
        f"duration={process_secs:.2f}s | "
        f"outputs={data_dir / 'processed_headlines.json'}, {data_dir / 'news.db'}"
    )

    clusters = defaultdict(set)
    for row in processed_rows:
        clusters[row["cluster_id"]].add(row["source_name"])
    bin_counts = Counter(len(sources) for sources in clusters.values())
    multisource_clusters = sum(
        count for source_count, count in bin_counts.items() if source_count > 1
    )

    print(f"Collected raw headlines: {len(raw_rows)}")
    print(f"Processed headlines: {len(processed_rows)}")
    print(f"Total clusters: {len(clusters)}")
    print(f"Multi-source clusters: {multisource_clusters}")
    print("Saved files in ./data")
    print(f"[pipeline] done | total_duration={perf_counter() - pipeline_start:.2f}s")


if __name__ == "__main__":
    main()
