from __future__ import annotations

import argparse
from pathlib import Path

from news_crawler.onboarding import (
    ONBOARDING_REPORT_FILE,
    apply_accepted,
    evaluate_candidates,
    load_candidate_sources,
    write_onboarding_report,
)
from news_crawler.sources import DEFAULT_SOURCES_FILE, load_sources


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate candidate RSS sources against removed-history, "
            "reachability, and sample quality."
        )
    )
    parser.add_argument(
        "--candidates",
        type=Path,
        default=Path("candidate_sources.json"),
        help="Path to candidate sources JSON array (default: candidate_sources.json)",
    )
    parser.add_argument(
        "--sources-file",
        type=Path,
        default=DEFAULT_SOURCES_FILE,
        help="Path to active sources file (default: sources.json)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ONBOARDING_REPORT_FILE,
        help="Output path for onboarding report JSON",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Append accepted candidates to sources.json",
    )
    args = parser.parse_args()

    existing = load_sources(args.sources_file)
    candidates = load_candidate_sources(args.candidates)
    print(
        f"[onboarding] start | configured={len(existing)} | candidates={len(candidates)} | "
        f"candidates_file={args.candidates}"
    )

    results = evaluate_candidates(candidates, existing)
    write_onboarding_report(results, args.report)

    accepted = [result for result in results if result.status == "accepted"]
    rejected = [result for result in results if result.status != "accepted"]
    print(f"[onboarding] accepted={len(accepted)} | rejected={len(rejected)}")
    print(f"[onboarding] report={args.report}")

    for result in rejected:
        print(f"[reject] {result.name}: {result.reason}")
    for result in accepted:
        print(
            f"[accept] {result.name}: status={result.http_status} "
            f"valid={result.valid_items}/{result.sample_items}"
        )

    if args.apply:
        added = apply_accepted(results, args.sources_file)
        print(f"[onboarding] applied={added} | sources_file={args.sources_file}")
    else:
        print("[onboarding] dry-run only (use --apply to write accepted sources)")


if __name__ == "__main__":
    main()
