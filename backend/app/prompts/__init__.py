"""Prompt templates live in `app/prompts/*.md` — never hardcode prompts in code (doc 23 §3).

`render(name, **kw)` loads the template and fills `{placeholders}`; `version(name)` returns a
short content hash so generated artifacts can be traced to the exact prompt that produced them.
Escape any literal braces in a template as `{{` / `}}`.

A template may open with front matter (`---` … `---`, `key: value` lines: `id`, `version`,
`model`, `output_schema`). It is metadata for people and tests (`meta(name)`), and is stripped
before rendering so it never reaches the model (docs/06 §3).
"""
import hashlib
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).parent


def _split_front_matter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        return {}, text
    fields = (line.split(":", 1) for line in head.splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in fields}, body.lstrip("\n")


@lru_cache(maxsize=64)
def _load(name: str, mtime_ns: int) -> tuple[str, str, dict[str, str]]:
    raw = (_DIR / f"{name}.md").read_text(encoding="utf-8")
    front, text = _split_front_matter(raw)
    return text, hashlib.sha256(text.encode()).hexdigest()[:12], front


def _read(name: str) -> tuple[str, str, dict[str, str]]:
    path = _DIR / f"{name}.md"
    return _load(name, path.stat().st_mtime_ns)


def render(name: str, /, **kw) -> str:
    text = _read(name)[0]
    return text.format(**kw) if kw else text


def version(name: str) -> str:
    return _read(name)[1]


def meta(name: str) -> dict[str, str]:
    """The template's front matter (empty when it has none)."""
    return dict(_read(name)[2])
