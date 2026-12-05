"""Auto-detect Bab (chapter) boundaries in a CETTA-format module PDF, then upload it ONCE
and slice+ingest it in credit-sized batches via the upload-once + slice flow (doc 18 S7).

Detection trick: every chapter's first page repeats a "Bab N" marker right next to the
vendor's header ("www.cetta.id #PedeAjaDulu@cettajapanese") -- e.g. MODUL SHOKYUU 1 FULL.pdf
(N5, already ingested) has it on physical pages 4, 16, 27, 38, ... and MODUL CETTA SHO 2.pdf
(N4, Bab 26-50) has the exact same marker on pages 4, 15, 26, 37, .... We scan every page's
extracted text for that marker to get page_from for each chapter; page_to is just
page_from(next chapter) - 1, and the last chapter is capped before trailing back-matter
pages (e.g. an inside back cover / "Terima kasih" page).

Usage:
  # inspect detected chapters/pages/titles first -- no upload, no parser credit spent:
  uv run python -m scripts.ingest_module "~/Documents/Japanese/MODUL CETTA SHO 2.pdf" \\
      --level N4 --detect-only

  # ingest one batch (default 5 chapters), then stop:
  uv run python -m scripts.ingest_module "~/Documents/Japanese/MODUL CETTA SHO 2.pdf" --level N4

  # keep batching until everything is done or a parser-credit error stops it:
  uv run python -m scripts.ingest_module "<path>" --level N4 --all

  # after swapping LLAMA_CLOUD_API_KEY in backend/.env + restarting `make dev`, just rerun
  # the SAME command -- chapters already ingested are detected server-side and skipped.
"""
import argparse
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path

import httpx
from pypdf import PdfReader

from scripts.mint_dev_token import resolve_token

STATE_DIR = Path(__file__).resolve().parent.parent / ".ingest_state"
HEADER_TOKEN = "cettajapanese"
BACK_MATTER_MARKERS = ("terimakasih", "getintouch", "thankyou")
CREDIT_HINTS = ("credit", "quota", "insufficient", "exceeded", "429", "402", "rate limit")

# doc 39 S1.2: generation is an explicit per-type budget, not "let the LLM decide" (an empty
# counts_by_type reads as "a balanced set" to the prompt, which in practice means ~1 of each type
# -- nowhere near a usable chapter). This mirrors doc 39's own worked example (plus fill_blank).
DEFAULT_COUNTS_BY_TYPE = {
    "mcq": 8, "match_pairs": 4, "build_sentence": 4,
    "listen_choose": 3, "speak_repeat": 3, "translate_word": 4, "fill_blank": 3,
}


def _fix_spacing(line: str) -> str:
    """Undo this vendor's per-glyph letter-spacing (`B a b  2 6` -> `Bab 26`) where present
    (some modules extract with a space after every glyph, real word gaps rendered as a double
    space); left alone otherwise, since not every module has this artifact (plain single
    spaces between words, e.g. MODUL SHOKYUU 1) and blindly stripping those would concatenate
    real words."""
    if not line:
        return line
    space_ratio = line.count(" ") / len(line)
    if space_ratio < 0.35:  # normal text -- spaces are word gaps, not per-glyph noise
        return line.strip()
    fixed = re.sub(r" {2,}", "\x01", line)
    return fixed.replace(" ", "").replace("\x01", " ").strip()


def _has_cjk(s: str) -> bool:
    return bool(re.search(r"[぀-ヿ一-鿿]", s))


def _title_for_page(text: str) -> str | None:
    """The Indonesian chapter title on a marker page -- everything that isn't the vendor
    header, the `Bab N` marker itself, or the Japanese phrase (title sometimes wraps 2 lines)."""
    parts = []
    for raw_line in text.split("\n"):
        line = _fix_spacing(raw_line)
        low = line.lower()
        if not line or "cetta" in low or "pedeajadulu" in low or low.startswith("www"):
            continue
        if re.fullmatch(r"bab ?\d+(bab ?\d+)?", low.replace(" ", "")):
            continue
        if _has_cjk(line):
            continue
        parts.append(line)
    return " ".join(parts) if parts else None


def detect_chapters(pdf_path: Path) -> list[dict]:
    """Scan every page for the vendor's `Bab N` chapter marker; return
    [{chapter_no, page_from, page_to, title_id}], sorted by chapter_no (1-indexed pages)."""
    reader = PdfReader(str(pdf_path))
    n = len(reader.pages)
    page_texts = [reader.pages[i].extract_text() or "" for i in range(n)]

    markers: list[tuple[int, int, str | None]] = []  # (page_no, chapter_no, title)
    for i, raw in enumerate(page_texts):
        squashed = raw.replace(" ", "")
        if HEADER_TOKEN not in squashed.lower():
            continue
        nums = re.findall(r"[Bb]ab(\d{1,3})", squashed)
        if not nums:
            continue
        chapter_no = int(Counter(nums).most_common(1)[0][0])
        markers.append((i + 1, chapter_no, _title_for_page(raw)))

    if not markers:
        return []

    # trim trailing back-matter pages (e.g. a "Terima kasih" back cover) from the tail
    content_end = n
    while content_end > markers[-1][0]:
        squashed = page_texts[content_end - 1].replace(" ", "").replace("\n", "").lower()
        if len(squashed) > 40 and not any(m in squashed for m in BACK_MATTER_MARKERS):
            break
        content_end -= 1

    chapters = []
    for idx, (page_from, chapter_no, title) in enumerate(markers):
        page_to = (markers[idx + 1][0] - 1) if idx + 1 < len(markers) else content_end
        chapters.append({
            "chapter_no": chapter_no, "page_from": page_from, "page_to": page_to,
            "title_id": title,
        })
    return chapters


def _state_path(pdf_path: Path) -> Path:
    h = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:16]
    STATE_DIR.mkdir(exist_ok=True)
    return STATE_DIR / f"{pdf_path.stem.replace(' ', '_')}-{h}.json"


def _load_state(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def _save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, indent=2, default=str))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--level", default="N4")
    ap.add_argument("--batch-size", type=int, default=5)
    ap.add_argument("--all", action="store_true",
                     help="keep batching until everything is done or a credit error stops it")
    ap.add_argument("--detect-only", action="store_true")
    ap.add_argument("--no-generate", action="store_true",
                     help="skip auto-generating exercises per chapter after ingest")
    ap.add_argument("--source-lang", default="id")
    ap.add_argument("--translate-to", default="en")
    ap.add_argument("--api", default="http://localhost:8080/api/v1")
    ap.add_argument("--token", default=None)
    ap.add_argument("--poll-timeout", type=int, default=1200)
    args = ap.parse_args()

    pdf_path = Path(args.path).expanduser()
    chapters = detect_chapters(pdf_path)
    if not chapters:
        raise SystemExit(f"no `Bab N` chapter markers detected in {pdf_path}")

    print(f"detected {len(chapters)} chapters in {pdf_path.name} "
          f"(Bab {chapters[0]['chapter_no']}-{chapters[-1]['chapter_no']}):")
    for c in chapters:
        print(f"  Bab {c['chapter_no']:>3}  p{c['page_from']:>4}-{c['page_to']:<4}  {c['title_id']}")

    if args.detect_only:
        return

    translate_to = [x for x in args.translate_to.split(",") if x]
    headers = {"Authorization": f"Bearer {resolve_token(args.token)}"}
    state_path = _state_path(pdf_path)
    state = _load_state(state_path)

    with httpx.Client(timeout=120, headers=headers) as c:
        upload_id = state.get("upload_id")
        if not upload_id:
            print(f"\n-> staging {pdf_path.name} ({pdf_path.stat().st_size / 1e6:.0f} MB)...")
            data = pdf_path.read_bytes()
            r = c.post(f"{args.api}/admin/uploads",
                       files={"file": (pdf_path.name, data, "application/pdf")}, timeout=300)
            r.raise_for_status()
            upload_id = r.json()["upload_id"]
            state["upload_id"] = upload_id
            _save_state(state_path, state)
            print(f"   upload_id = {upload_id}")
        else:
            print(f"\n-> reusing staged upload_id = {upload_id} (no re-upload needed)")

        # server-side truth for what's already ingested, so reruns after a key swap resume cleanly
        done_nos: set[int] = set()
        chs = c.get(f"{args.api}/admin/chapters").json()
        for ch in chs:
            if ch["level"] == args.level and ch["material_source_count"] > 0:
                done_nos.add(ch["chapter_no"])
        done_nos |= {
            int(k) for k, v in state.get("chapters", {}).items()
            if v.get("status") in ("ready", "duplicate")
        }

        remaining = [ch for ch in chapters if ch["chapter_no"] not in done_nos]
        if not remaining:
            print("\n(check) all detected chapters are already ingested.")
            return
        print(f"\n-> {len(remaining)} chapters remaining: {[c['chapter_no'] for c in remaining]}")

        batches = [remaining[i:i + args.batch_size] for i in range(0, len(remaining), args.batch_size)]
        for bi, batch in enumerate(batches):
            nos = [c["chapter_no"] for c in batch]
            print(f"\n=== batch {bi + 1}/{len(batches)}: Bab {nos} ===")
            body = {
                "slices": [
                    {"page_from": c["page_from"], "page_to": c["page_to"],
                     "chapter_no": c["chapter_no"], "title_id": c["title_id"]}
                    for c in batch
                ],
                "level": args.level, "source_lang": args.source_lang, "translate_to": translate_to,
            }
            r = c.post(f"{args.api}/admin/uploads/{upload_id}/process", json=body)
            r.raise_for_status()
            items = r.json()["items"]

            # NB: process() already fired ALL of these slices' background ingestion tasks
            # (INGEST_MAX_CONCURRENT=1 queues them server-side), so one item failing must not
            # stop us from watching + generating the rest of this same batch -- only from
            # starting the NEXT batch.
            stop = False
            for item in items:
                sid, chapter_no, chapter_id = item["source_id"], item["chapter_no"], item["chapter_id"]
                if item["status"] == "duplicate":
                    print(f"  Bab {chapter_no}: already ingested (duplicate) -- skipping")
                    state.setdefault("chapters", {})[str(chapter_no)] = {"status": "duplicate"}
                    _save_state(state_path, state)
                    continue

                print(f"  Bab {chapter_no}: ingesting (source {sid})...", end="", flush=True)
                deadline = time.time() + args.poll_timeout
                s: dict = {}
                while time.time() < deadline:
                    s = c.get(f"{args.api}/admin/sources/{sid}").json()
                    if s["status"] in ("ready", "failed"):
                        break
                    time.sleep(5)
                status, chunk_count = s.get("status", "timeout"), s.get("chunk_count", 0)
                print(f" {status} ({chunk_count} chunks)")

                if status != "ready":
                    # SourceAdminOut has no `error` field -- pull the real message from /ingest/sources
                    error = "poll timed out"
                    if status == "failed":
                        iv = c.get(f"{args.api}/ingest/sources/{sid}").json()
                        error = iv.get("error") or ""
                    print(f"    ERROR: {error[:300]}")
                    state.setdefault("chapters", {})[str(chapter_no)] = {"status": status, "error": error}
                    _save_state(state_path, state)
                    if any(h in error.lower() for h in CREDIT_HINTS):
                        print("    [!] looks like the parser/model API key ran out of credit. To resume:")
                        print("        1) swap the exhausted key in backend/.env for a backup")
                        print("        2) restart `make dev`")
                        print(f"        3) rerun: uv run python -m scripts.reprocess_failed_sources --id {sid}")
                    else:
                        print("    [!] non-credit failure; inspect + rerun "
                              "scripts.reprocess_failed_sources to retry.")
                    stop = True  # don't start a NEW batch this run, but keep watching this one
                    continue

                state.setdefault("chapters", {})[str(chapter_no)] = {
                    "status": "ready", "chunk_count": chunk_count,
                }
                _save_state(state_path, state)

                if not args.no_generate:
                    print(f"    generating exercises for chapter {chapter_id}...", end="", flush=True)
                    gr = c.post(f"{args.api}/admin/chapters/{chapter_id}/generate",
                                json={"level": args.level, "mode": "topup",
                                      "counts_by_type": DEFAULT_COUNTS_BY_TYPE}, timeout=300)
                    if gr.status_code >= 300:
                        print(f" FAILED ({gr.status_code}): {gr.text[:200]}")
                    else:
                        run = gr.json()
                        print(f" {run['status']} totals={run.get('totals')}")

            if stop:
                break
            if not args.all:
                print(f"\n(check) batch {bi + 1} done. Rerun the same command for the next batch, "
                      "or pass --all to keep going automatically.")
                break
        else:
            print("\n(check) all batches processed.")

    print(f"\nstate saved at {state_path}")


if __name__ == "__main__":
    main()
