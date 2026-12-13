"""The personal machine core.

Direct reading, no RAG: your files are read one at a time, in your own
vault, and questions are answered from those very files with citations.
Only your data is ever touched. Nothing is embedded into a shared corpus,
nothing leaves this machine, and files are capped so intake stays light.
Scores are exact fractions (share of the question's terms, share of a
photo's pixels) — never floating point.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .readers import (AUDIO_EXTS, IMAGE_EXTS, TEXT_EXTS, VIDEO_EXTS,
                      caption_for, frac_str, media_info, photo_info,
                      read_text, tokenize)

MAX_FILE_BYTES = 25 * 1024 * 1024          # intake cap per file (no overload)
MAX_TEXT_CHARS = 500_000                    # stored text cap per file
TOP_SENTENCES_CAP = 12                      # candidates kept while scanning


def default_vault() -> Path:
    env = os.environ.get("PERSONAL_MACHINE_VAULT")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / "vault"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_records(vault: Path) -> list[dict]:
    manifest = vault / "manifest.jsonl"
    records: list[dict] = []
    if manifest.exists():
        with manifest.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    return records


def _append_record(vault: Path, record: dict) -> None:
    with (vault / "manifest.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def add_path(vault: Path, target: Path) -> dict:
    """Read files into the vault. Skips unchanged files by hash."""
    vault = Path(vault)
    (vault / "files").mkdir(parents=True, exist_ok=True)
    (vault / "text").mkdir(parents=True, exist_ok=True)
    known = {r["sha256"] for r in load_records(vault)}
    stats = {"added": 0, "unchanged": 0, "texts": 0, "photos": 0, "media": 0, "skipped": 0}
    source = Path(target)
    if source.is_dir():
        candidates = sorted(p for p in source.rglob("*") if p.is_file()
                            and vault.resolve() not in p.resolve().parents)
    elif source.is_file():
        candidates = [source]
    else:
        raise FileNotFoundError(f"No such file or folder: {source}")
    for path in candidates:
        ext = path.suffix.lower()
        if ext not in TEXT_EXTS and ext not in IMAGE_EXTS \
                and ext not in VIDEO_EXTS and ext not in AUDIO_EXTS:
            stats["skipped"] += 1
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                stats["skipped"] += 1
                continue
            digest = _sha256(path)
        except OSError:
            stats["skipped"] += 1
            continue
        if digest in known:
            stats["unchanged"] += 1
            continue
        dest_dir = vault / "files" / digest[:2]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / (digest + ext)
        shutil.copyfile(path, dest)
        record: dict = {
            "sha256": digest, "name": path.name, "ext": ext,
            "bytes": path.stat().st_size, "stored": str(dest.relative_to(vault)),
            "kind": ("photo" if ext in IMAGE_EXTS else
                     "media" if ext in VIDEO_EXTS or ext in AUDIO_EXTS else "text"),
        }
        if record["kind"] == "photo":
            record["photo"] = photo_info(dest)
            stats["photos"] += 1
        elif record["kind"] == "media":
            frames_dir = (vault / "frames" / digest) if ext in VIDEO_EXTS else None
            record["media"] = media_info(dest, frames_dir)
            caption = caption_for(path)          # same-name .srt/.vtt beside the original
            if caption:
                record["caption"] = caption[:20000]
            stats["media"] += 1
        else:
            text = read_text(dest)[:MAX_TEXT_CHARS]
            (vault / "text" / (digest + ".txt")).write_text(text, encoding="utf-8")
            words = tokenize(text)
            record["words"] = len(words)
            record["terms"] = len(set(words))
            stats["texts"] += 1
        _append_record(vault, record)
        known.add(digest)
        stats["added"] += 1
    return stats


def record_text(vault: Path, record: dict) -> str:
    if record["kind"] != "text":
        return ""
    p = Path(vault) / "text" / (record["sha256"] + ".txt")
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


_SENT = re.compile(r"[^.!?\n]+[.!?]?")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.findall(text) if len(s.strip()) >= 12]


def _score(qterms: set[str], sentence: str) -> Fraction:
    sterms = set(tokenize(sentence))
    if not qterms or not sterms:
        return Fraction(0)
    hit = Fraction(len(qterms & sterms), len(qterms))
    density = Fraction(len(qterms & sterms), len(sterms))
    return hit + density * Fraction(1, 8)


def ask(vault: Path, question: str, top: int = 5) -> dict:
    """Direct reading: scan your own files, answer with citations."""
    vault = Path(vault)
    records = load_records(vault)
    qterms = set(tokenize(question))
    best: list[tuple[Fraction, str, str]] = []          # (score, name, sentence)
    photo_hits: list[tuple[Fraction, dict]] = []
    media_hits: list[tuple[Fraction, dict]] = []
    for rec in records:                                  # one file at a time
        if rec["kind"] == "text":
            for sent in sentences(record_text(vault, rec)):
                sc = _score(qterms, sent)
                if sc > 0:
                    best.append((sc, rec["name"], sent))
                    best.sort(key=lambda t: t[0], reverse=True)
                    del best[TOP_SENTENCES_CAP:]
        elif rec["kind"] == "media":
            for sent in sentences(rec.get("caption", "")):
                sc = _score(qterms, sent)
                if sc > 0:
                    best.append((sc, rec["name"], sent))
                    best.sort(key=lambda t: t[0], reverse=True)
                    del best[TOP_SENTENCES_CAP:]
            md = rec.get("media", {})
            hay = " ".join([rec["name"], md.get("type", ""),
                            str((md.get("video") or {}).get("codec", "")),
                            str((md.get("audio") or {}).get("codec", "")),
                            rec.get("caption", "")]).lower()
            hterms = set(tokenize(hay))
            if qterms and qterms & hterms:
                media_hits.append((Fraction(len(qterms & hterms), len(qterms)), rec))
        elif rec["kind"] == "photo":
            ph = rec.get("photo", {})
            hay = " ".join([rec["name"],
                            " ".join(c["name"] for c in ph.get("dominant_colors", [])),
                            " ".join(ph.get("exif", {}).values()),
                            ph.get("ocr", "")]).lower()
            hterms = set(tokenize(hay))
            if qterms and qterms & hterms:
                sc = Fraction(len(qterms & hterms), len(qterms))
                photo_hits.append((sc, rec))
    total = len(records)
    if not best and not photo_hits and not media_hits:
        return {
            "answer": (f"I read through {total}/{total} of your files and found nothing "
                     f"that answers that yet. Drop the file in with `add` and ask again — "
                     f"I only speak from what you give me."),
            "sources": [], "read": total,
        }
    lines: list[str] = []
    for _sc, name, sent in best[:top]:
        lines.append(f"{sent}  [{name}]")
    for _sc, rec in photo_hits[:2]:
        lines.append(f"And in your photos: {describe_photo(rec)}")
    for _sc, rec in media_hits[:2]:
        if not any(rec["name"] == n for _s, n, _t in best[:top]):
            lines.append(f"And in your media: {describe_media(rec)}")
    return {"answer": "\n".join(lines),
            "sources": sorted({n for _s, n, _t in best[:top]}), "read": total}


def search(vault: Path, query: str, top: int = 10) -> list[dict]:
    vault = Path(vault)
    records = load_records(vault)
    qterms = set(tokenize(query))
    out: list[dict] = []
    for rec in records:
        name_hit = bool(qterms & set(tokenize(rec["name"])))
        hits: list[tuple[Fraction, str]] = []
        if rec["kind"] == "text":
            for sent in sentences(record_text(vault, rec)):
                sc = _score(qterms, sent)
                if sc > 0:
                    hits.append((sc, sent))
        elif rec["kind"] == "media":
            for sent in sentences(rec.get("caption", "")):
                sc = _score(qterms, sent)
                if sc > 0:
                    hits.append((sc, sent))
        if hits or name_hit:
            hits.sort(key=lambda t: t[0], reverse=True)
            out.append({"name": rec["name"], "kind": rec["kind"],
                        "snippet": hits[0][1] if hits else "(filename match)"})
        if len(out) >= top:
            break
    return out


def summarize_text(text: str, top: int = 4) -> list[str]:
    sents = sentences(text)
    if not sents:
        return []
    counts = Counter(tokenize(text))
    total = sum(counts.values()) or 1
    scored: list[tuple[Fraction, int, str]] = []
    for i, sent in enumerate(sents):
        terms = set(tokenize(sent))
        if not terms:
            continue
        sc = sum(Fraction(counts[t], total) for t in terms) / len(terms)
        scored.append((sc, i, sent))
    scored.sort(key=lambda t: t[0], reverse=True)
    chosen = sorted(scored[:top], key=lambda t: t[1])
    return [s for _sc, _i, s in chosen]


def describe_photo(record: dict) -> str:
    ph = record.get("photo", {})
    bits = [f"{record['name']}"]
    if ph.get("width"):
        bits.append(f"{ph['width']}x{ph['height']} {ph.get('format', '')}".strip())
    colors = ph.get("dominant_colors") or []
    if colors:
        bits.append("dominant colors: " + ", ".join(
            f"{c['name']} {c['share']} of the photo whole" for c in colors))
    if ph.get("brightness") not in (None, "0/1"):
        bits.append(f"brightness {ph['brightness']} of the full-scale whole")
    exif = ph.get("exif") or {}
    if exif.get("datetime_original") or exif.get("datetime"):
        bits.append(f"taken {exif.get('datetime_original') or exif.get('datetime')}")
    cam = " ".join(x for x in [exif.get("make", ""), exif.get("model", "")] if x).strip()
    if cam:
        bits.append(f"camera: {cam}")
    if ph.get("ocr"):
        bits.append("text in photo: " + ph["ocr"][:200].replace("\n", " "))
    return "; ".join(bits)


def describe_media(record: dict) -> str:
    md = record.get("media", {})
    kind = md.get("type", "media")
    bits = [f"{record['name']} ({kind})"]
    if md.get("duration") not in (None, "0/1"):
        bits.append(f"duration {md['duration']} seconds of the 1-second whole")
    vid = md.get("video") or {}
    if vid.get("width"):
        bits.append(f"{vid['width']}x{vid['height']} {vid.get('codec', '')}".strip())
    if vid.get("fps"):
        bits.append(f"frame rate {vid['fps']} of the per-second whole")
    aud = md.get("audio") or {}
    if aud.get("codec"):
        bits.append(f"sound: {aud['codec']}, {aud.get('channels', 0)} channel(s) "
                    f"at {aud.get('sample_rate', 0)} samples per second")
    for fr in md.get("frames") or []:
        colors = fr.get("dominant_colors") or []
        if colors:
            bits.append(f"frame at {fr['at']} of the duration whole: " + ", ".join(
                f"{c['name']} {c['share']} of the frame whole" for c in colors))
    wav = md.get("wave") or {}
    if wav.get("peak"):
        bits.append(f"waveform peak {wav['peak']} of full scale")
    if wav.get("mean_square"):
        bits.append(f"mean square {wav['mean_square']} of full scale")
    if record.get("caption"):
        bits.append("caption begins: " + " ".join(record["caption"].split())[:160])
    return "; ".join(bits)


def list_photos(vault: Path) -> list[dict]:
    return [r for r in load_records(Path(vault)) if r["kind"] == "photo"]


def list_media(vault: Path) -> list[dict]:
    return [r for r in load_records(Path(vault)) if r["kind"] == "media"]


def stats(vault: Path) -> dict:
    records = load_records(Path(vault))
    texts = sum(1 for r in records if r["kind"] == "text")
    photos = sum(1 for r in records if r["kind"] == "photo")
    media = sum(1 for r in records if r["kind"] == "media")
    words = sum(r.get("words", 0) for r in records)
    return {"files": len(records), "texts": texts, "photos": photos,
            "media": media, "words": words}
