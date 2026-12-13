"""Export scored matches for one resume profile, plus a labeling sheet.

Writes two CSVs:

* ``matches.csv`` — input for ``evals.retrieval_eval``.
* ``labels_template.csv`` — the same jobs with title, company and URL and an empty
  ``label`` column. Fill it with ``apply`` or ``skip`` as you review the digest, then
  save it as ``labels.csv``. Keep labels honest: label what you would actually do,
  not what the model scored.

Usage::

    python -m evals.export_matches --profile SDE --out-dir evals/data
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from utils.supabase_client import get_supabase_client  # noqa: E402

PAGE_SIZE = 1000


def fetch_matches(resume_id: int):
    client = get_supabase_client().client
    rows, start = [], 0
    while True:
        page = (
            client.table("job_matches")
            .select("job_id,cosine_similarity,llama_score,jobs(title,job_url,companies(employer_name))")
            .eq("resume_id", resume_id)
            .range(start, start + PAGE_SIZE - 1)
            .execute()
            .data
            or []
        )
        rows.extend(page)
        if len(page) < PAGE_SIZE:
            return rows
        start += PAGE_SIZE


def main() -> None:
    parser = argparse.ArgumentParser(description="Export matches and a labeling sheet")
    parser.add_argument("--profile", default="SDE", help="user_resume.profile_name")
    parser.add_argument("--out-dir", type=Path, default=Path("evals/data"))
    args = parser.parse_args()

    client = get_supabase_client().client
    profile = client.table("user_resume").select("id").ilike("profile_name", args.profile).execute().data
    if not profile:
        raise SystemExit(f"No resume profile named {args.profile!r}")
    rows = fetch_matches(profile[0]["id"])

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / "matches.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["job_id", "cosine_similarity", "llama_score"])
        for row in rows:
            writer.writerow([row["job_id"], row["cosine_similarity"], row.get("llama_score") or ""])

    with (args.out_dir / "labels_template.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["job_id", "label", "title", "company", "job_url"])
        for row in rows:
            job = row.get("jobs") or {}
            company = (job.get("companies") or {}).get("employer_name", "")
            writer.writerow([row["job_id"], "", job.get("title", ""), company, job.get("job_url", "")])

    print(f"Exported {len(rows)} matches to {args.out_dir}")


if __name__ == "__main__":
    main()
