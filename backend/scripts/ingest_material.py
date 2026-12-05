"""Ingest a real document via the running API and wait for completion.

Usage:
  python -m scripts.ingest_material "/path/file.pdf" --page-start 3 --page-end 15
Default target = MODUL SHOKYUU 1 FULL.pdf pages 3-15.
"""
import argparse
import time
from pathlib import Path

import httpx

from scripts.mint_dev_token import resolve_token

DEFAULT_PDF = str(Path.home() / "Documents" / "Japanese" / "MODUL SHOKYUU 1 FULL.pdf")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default=DEFAULT_PDF)
    ap.add_argument("--page-start", type=int, default=3)
    ap.add_argument("--page-end", type=int, default=15)
    ap.add_argument("--api", default="http://localhost:8080/api/v1")
    ap.add_argument("--lesson", type=int, default=None)
    ap.add_argument("--source-lang", default="id")
    ap.add_argument("--translate-to", default="en", help="comma-separated, e.g. 'en'")
    ap.add_argument("--token", default=None, help="bearer token (default: $API_TOKEN or local mint)")
    args = ap.parse_args()

    headers = {"Authorization": f"Bearer {resolve_token(args.token)}"}
    p = Path(args.path)
    print(f"→ uploading {p.name} (pages {args.page_start}-{args.page_end}, "
          f"lang {args.source_lang}->[{args.translate_to}]) to {args.api}")
    with httpx.Client(timeout=120, headers=headers) as c:
        with p.open("rb") as fh:
            data = {"page_start": args.page_start, "page_end": args.page_end,
                    "source_lang": args.source_lang, "translate_to": args.translate_to}
            if args.lesson:
                data["lesson"] = args.lesson
            r = c.post(
                f"{args.api}/ingest/upload",
                files={"file": (p.name, fh, "application/pdf")},
                data=data,
            )
        r.raise_for_status()
        source_id = r.json()["source_id"]
        print(f"  source_id = {source_id} (status pending)")

        # poll until ready/failed (ingestion is non-blocking on the server)
        deadline = time.time() + 600
        while time.time() < deadline:
            s = c.get(f"{args.api}/ingest/sources/{source_id}").json()
            print(f"  status={s['status']} chunks={s['chunk_count']} cache_hit={s['cache_hit']}")
            if s["status"] in ("ready", "failed"):
                if s["status"] == "failed":
                    print("  ERROR:", s.get("error"))
                else:
                    print(f"✓ ingested {s['chunk_count']} chunks from {s['page_count']} pages")
                break
            time.sleep(4)

        # retrieval sanity check in each language (EN query -> en records, ID query -> id)
        if s["status"] == "ready":
            for lang, query in (("en", "How to say age in Japanese"),
                                ("id", "Penyebutan usia dalam bahasa Jepang")):
                q = c.post(f"{args.api}/retrieve",
                           json={"query": query, "limit": 2, "lang": lang}).json()
                print(f"\n→ retrieval [{lang}] '{query}' ({q['count']} hits):")
                for h in q["results"]:
                    print(f"  [{h['score']:.3f}] {h['lang']} p{h['page']} {h['content_type']} "
                          f"{h['section_path']} :: {h['text'][:60]!r}")


if __name__ == "__main__":
    main()
