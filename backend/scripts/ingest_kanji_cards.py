"""Ingest the CETTA kanji image cards through the running API.

Walks `~/Documents/Japanese/Kanji/**` (nested `bab8`..`bab30` chapter folders), and POSTs every
image to the SAME endpoint real materials use — `POST /ingest/upload`. The server runs the normal
parse -> chunk -> embed -> vector flow AND (for images) the multimodal kanji-card extraction that
fills `kanji` readings/meaning/mnemonic + `vocab` compounds (doc 21 §1.4). Lesson is inferred from
the `babN` folder name.

Usage:
  python -m scripts.ingest_kanji_cards                 # ingest the whole Kanji tree
  python -m scripts.ingest_kanji_cards --limit 3       # try a few first
  python -m scripts.ingest_kanji_cards --dry-run       # list what would be uploaded
"""
import argparse
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from scripts.mint_dev_token import resolve_token

ROOT = Path.home() / "Documents" / "Japanese" / "Kanji"
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
_LESSON_RE = re.compile(r"bab(\d+)", re.IGNORECASE)


def lesson_of(p: Path) -> int | None:
    for part in p.parts:
        m = _LESSON_RE.fullmatch(part)
        if m:
            return int(m.group(1))
    return None


def discover(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.suffix.lower() in MIME and not p.name.startswith(".")
    )


def ingest_one(client: httpx.Client, api: str, path: Path, source_lang: str) -> dict:
    lesson = lesson_of(path)
    with path.open("rb") as fh:
        data = {"source_lang": source_lang}
        if lesson is not None:
            data["lesson"] = lesson
        r = client.post(f"{api}/ingest/upload",
                        files={"file": (path.name, fh, MIME[path.suffix.lower()])}, data=data)
    r.raise_for_status()
    resp = r.json()
    source_id = resp["source_id"]
    if resp.get("status") == "duplicate":  # identical file already ingested -> nothing ran
        return {"path": path, "lesson": lesson, "status": "duplicate", "chunk_count": 0,
                "cache_hit": True}
    deadline = time.time() + 600
    while time.time() < deadline:
        s = client.get(f"{api}/ingest/sources/{source_id}").json()
        if s["status"] in ("ready", "failed"):
            return {"path": path, "lesson": lesson, **s}
        time.sleep(3)
    return {"path": path, "lesson": lesson, "status": "timeout"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--api", default="http://localhost:8080/api/v1")
    ap.add_argument("--source-lang", default="id")
    ap.add_argument("--concurrency", type=int, default=3, help="parallel uploads (keep low)")
    ap.add_argument("--limit", type=int, default=None, help="only the first N images")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--token", default=None, help="bearer token (default: $API_TOKEN or local mint)")
    args = ap.parse_args()

    images = discover(Path(args.root))
    if args.limit:
        images = images[: args.limit]
    print(f"→ {len(images)} image(s) under {args.root}")
    if args.dry_run:
        for p in images:
            print(f"  lesson={lesson_of(p)!s:>4}  {p.relative_to(args.root)}")
        return

    ok = failed = skipped = 0
    headers = {"Authorization": f"Bearer {resolve_token(args.token)}"}
    with httpx.Client(timeout=120, headers=headers) as client:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = {pool.submit(ingest_one, client, args.api, p, args.source_lang): p
                       for p in images}
            for fut in as_completed(futures):
                p = futures[fut]
                try:
                    res = fut.result()
                except Exception as e:  # noqa: BLE001 — report and keep going
                    failed += 1
                    print(f"  ✗ {p.name}: {e}")
                    continue
                status = res["status"]
                if status == "ready":
                    ok += 1
                    print(f"  ✓ [{res['lesson']}] {p.name}  chunks={res['chunk_count']} "
                          f"cache_hit={res['cache_hit']}")
                elif status == "duplicate":
                    skipped += 1
                    print(f"  • [{res['lesson']}] {p.name}  already ingested (skipped)")
                else:
                    failed += 1
                    print(f"  ✗ [{res['lesson']}] {p.name}  status={status} "
                          f"err={res.get('error')}")
    print(f"\ndone: {ok} ready, {skipped} skipped (duplicate), {failed} failed")


if __name__ == "__main__":
    main()
