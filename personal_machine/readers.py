"""Readers: turn your files into text and photo facts.

Light by design: one file at a time, plain standard library, Pillow only
when present (photo colors/EXIF), and never anything over the network.
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import json
import re
import shutil
import struct
import subprocess
import zipfile
import zlib
from fractions import Fraction
from pathlib import Path

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".log", ".csv", ".tsv", ".json", ".html",
    ".htm", ".srt", ".vtt", ".xml", ".docx", ".pptx", ".xlsx", ".pdf", ".rtf",
}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus"}

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are",
    "was", "were", "be", "been", "it", "its", "this", "that", "these", "those",
    "i", "you", "he", "she", "we", "they", "my", "your", "his", "her", "our",
    "their", "me", "him", "them", "us", "what", "when", "where", "who", "why",
    "how", "do", "does", "did", "can", "could", "should", "would", "will",
    "shall", "may", "might", "with", "at", "by", "from", "as", "but", "if",
    "then", "than", "so", "too", "very", "just", "about", "into", "over",
}
_WORD = re.compile(r"[a-z0-9][a-z0-9'\-]*")


def stem(word: str) -> str:
    w = word.lower().strip("'-")
    for suf in ("ingly", "edly", "ing", "edly", "ed", "es", "ies", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            w = w[: -len(suf)] + ("y" if suf == "ies" else "")
            break
    return w


def tokenize(text: str) -> list[str]:
    return [w for w in (stem(m) for m in _WORD.findall(text.lower()))
            if len(w) >= 2 and w not in STOPWORDS]


def frac_str(fr: Fraction) -> str:
    return f"{fr.numerator}/{fr.denominator}"


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _strip_xml(xml: str) -> str:
    text = re.sub(r"</w:p>|</a:p>|</row>", "\n", xml)
    text = re.sub(r"<[^>]+>", " ", text)
    return html_lib.unescape(re.sub(r"[ \t]+", " ", text)).strip()


def _zip_xml_text(path: Path, names: list[str]) -> str:
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path) as z:
            wanted = [n for n in z.namelist()
                      if any(n == w or re.fullmatch(w, n) for w in names)]
            for name in sorted(wanted):
                parts.append(_strip_xml(_decode(z.read(name))))
    except (zipfile.BadZipFile, KeyError, OSError):
        return ""
    return "\n".join(p for p in parts if p)


def _pdf_text(path: Path) -> str:
    data = path.read_bytes()
    texts: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        blob = m.group(1)
        try:
            blob = zlib.decompress(blob)
        except zlib.error:
            continue
        for s in re.findall(rb"\((?:[^()\\]|\\.)*\)\s*Tj", blob):
            texts.append(s[1:-1].decode("latin-1", errors="replace"))
        for arr in re.findall(rb"\[(.*?)\]\s*TJ", blob, re.S):
            bits = re.findall(rb"\((?:[^()\\]|\\.)*\)", arr)
            texts.append("".join(b[1:-1].decode("latin-1", errors="replace") for b in bits))
    return "\n".join(t.replace("\\(", "(").replace("\\)", ")").replace("\\n", "\n")
                     for t in texts if t.strip())


def read_text(path: Path) -> str:
    """Extract the language from one file. Empty string if unreadable."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return _pdf_text(path)
        if ext in {".docx", ".pptx"}:
            return _zip_xml_text(path, [r"word/document\.xml", r"ppt/slides/slide\d+\.xml",
                                        r"ppt/notesSlides/notesSlide\d+\.xml"])
        if ext == ".xlsx":
            return _zip_xml_text(path, [r"xl/sharedStrings\.xml", r"xl/worksheets/sheet\d+\.xml"])
        if ext in {".csv", ".tsv"}:
            raw = _decode(path.read_bytes())
            delim = "\t" if ext == ".tsv" else ","
            rows = csv.reader(io.StringIO(raw), delimiter=delim)
            return "\n".join(" | ".join(c.strip() for c in r) for r in rows if any(c.strip() for c in r))
        data = path.read_bytes()
        if ext == ".json":
            try:
                obj = json.loads(_decode(data))
                collected: list[str] = []

                def walk(o):
                    if isinstance(o, str):
                        collected.append(o)
                    elif isinstance(o, dict):
                        for v in o.values():
                            walk(v)
                    elif isinstance(o, list):
                        for v in o:
                            walk(v)

                walk(obj)
                return "\n".join(collected)
            except (ValueError, RecursionError):
                return _decode(data)
        text = _decode(data)
        if ext in {".html", ".htm"}:
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
            text = _strip_xml(text)
        if ext == ".rtf":
            text = re.sub(r"\\[a-z]+-?\d*\s?", " ", text)
            text = re.sub(r"[{}]", " ", text)
        return text
    except OSError:
        return ""


# ---------------------------------------------------------------- photos

_BASIC_COLORS = [
    ("black", (0, 0, 0)), ("white", (255, 255, 255)), ("red", (200, 30, 30)),
    ("orange", (230, 130, 30)), ("yellow", (230, 200, 40)), ("green", (50, 160, 60)),
    ("blue", (40, 80, 200)), ("purple", (130, 60, 180)), ("pink", (235, 150, 180)),
    ("brown", (130, 85, 50)), ("gray", (128, 128, 128)), ("cyan", (40, 180, 200)),
]


def color_name(rgb) -> str:
    r, g, b = (int(v) for v in rgb[:3])
    best, best_d = "gray", None
    for name, (cr, cg, cb) in _BASIC_COLORS:
        d = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
        if best_d is None or d < best_d:
            best, best_d = name, d
    return best


def _fallback_dims(path: Path) -> tuple[int, int, str]:
    data = path.read_bytes()[:65536]
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return w, h, "PNG"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return w, h, "GIF"
    if data[:2] == b"\xff\xd8":
        i = 2
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
               0xCD, 0xCE, 0xCF}
        while i + 9 < len(data):
            if data[i] != 0xFF:
                break
            marker = data[i + 1]
            if marker in sof:
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h, "JPEG"
            if marker == 0xD9:
                break
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            i += 2 + seg
    return 0, 0, path.suffix.lstrip(".").upper()


def _ocr(path: Path) -> str:
    exe = shutil.which("tesseract")
    if not exe:
        return ""
    try:
        out = subprocess.run([exe, str(path), "stdout"], capture_output=True,
                             timeout=60)
        return out.stdout.decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def photo_info(path: Path) -> dict:
    """Read a photo: dimensions, colors, brightness, fingerprint, EXIF."""
    info: dict = {
        "width": 0, "height": 0, "format": "", "dominant_colors": [],
        "average_color": [], "brightness": "0/1", "ahash": "", "exif": {},
    }
    try:
        from PIL import Image
    except ImportError:
        w, h, fmt = _fallback_dims(path)
        info.update(width=w, height=h, format=fmt)
        return info
    try:
        with Image.open(path) as img:
            info["width"], info["height"] = img.size
            info["format"] = img.format or ""
            rgb = img.convert("RGB")
            # Light reading: color/brightness shares are measured on a
            # thumbnail (at most 1024x1024 of the frame whole), so a huge
            # photo on a slow machine costs a thumbnail's work, not a
            # full-frame load. Dimensions above stay the true size.
            rgb.thumbnail((1024, 1024))
            px = list(rgb.get_flattened_data()) if hasattr(rgb, "get_flattened_data") else list(rgb.getdata())
            n = len(px) or 1
            if px:
                avg = [Fraction(sum(p[i] for p in px), n * 255) for i in range(3)]
                info["average_color"] = [frac_str(a) for a in avg]
                lum = sum(Fraction(p[0] * 299 + p[1] * 587 + p[2] * 114, 255000)
                          for p in px) / n
                info["brightness"] = frac_str(min(max(lum, Fraction(0)), Fraction(1)))
                small = rgb.quantize(colors=4)
                palette = small.getpalette() or []
                counts = sorted(small.getcolors() or [], reverse=True)
                total = sum(c for c, _ in counts) or 1
                for count, idx in counts[:4]:
                    r, g, b = palette[idx * 3: idx * 3 + 3]
                    info["dominant_colors"].append({
                        "name": color_name((r, g, b)), "rgb": [r, g, b],
                        "share": frac_str(Fraction(count, total)),
                    })
                gray = rgb.convert("L").resize((8, 8))
                vals = list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data") else list(gray.getdata())
                mean = sum(vals) / max(len(vals), 1)
                bits = "".join("1" if v >= mean else "0" for v in vals)
                info["ahash"] = f"{int(bits, 2):016x}" if bits else ""
            try:
                exif = img.getexif()
                tags = {274: "orientation", 271: "make", 272: "model",
                        306: "datetime", 315: "artist", 36867: "datetime_original"}
                for tag, key in tags.items():
                    if exif and tag in exif:
                        v = exif[tag]
                        info["exif"][key] = v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)
            except Exception:
                pass
    except Exception:
        w, h, fmt = _fallback_dims(path)
        info.update(width=w, height=h, format=fmt)
    info["ocr"] = _ocr(path)
    return info


# ---------------------------------------------------------------- video / sound
# Read through ffprobe/ffmpeg when the box carries them (measured facts,
# sampled frames, waveform numbers) — never invented narration. Spoken
# words are read only from a caption file sitting beside the media, or
# from a subtitle file added on its own. Durations and rates are stored
# as exact fractions of their wholes (parsed from the tool's decimal
# text, never via float arithmetic in here).

def _fraction_of(text) -> Fraction:
    try:
        return Fraction(str(text))
    except (ValueError, ZeroDivisionError):
        return Fraction(0)


def _probe(path: Path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    try:
        out = subprocess.run(
            [exe, "-v", "error", "-show_format", "-show_streams",
             "-of", "json", str(path)],
            capture_output=True, timeout=60)
        return json.loads(out.stdout.decode("utf-8", errors="replace") or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def _stream_summary(probe: dict) -> dict:
    summary: dict = {"duration": "0/1"}
    fmt = probe.get("format", {})
    if fmt.get("duration"):
        summary["duration"] = frac_str(_fraction_of(fmt["duration"]))
    if fmt.get("bit_rate"):
        summary["bit_rate"] = int(_fraction_of(fmt["bit_rate"]))
    for st in probe.get("streams", []):
        kind = st.get("codec_type")
        if kind == "video" and "video" not in summary:
            entry = {"codec": st.get("codec_name", ""),
                     "width": int(st.get("width") or 0),
                     "height": int(st.get("height") or 0)}
            if st.get("avg_frame_rate") not in (None, "0/0"):
                entry["fps"] = frac_str(_fraction_of(st["avg_frame_rate"]))
            summary["video"] = entry
        elif kind == "audio" and "audio" not in summary:
            summary["audio"] = {
                "codec": st.get("codec_name", ""),
                "sample_rate": int(st.get("sample_rate") or 0),
                "channels": int(st.get("channels") or 0),
            }
    return summary


def video_frames(path: Path, frames_dir: Path) -> list[dict]:
    """Sample frames at 1/10, 1/2 and 9/10 of the duration whole."""
    exe = shutil.which("ffmpeg")
    probe = _probe(path)
    dur = _fraction_of(probe.get("format", {}).get("duration", "0"))
    if not exe or dur <= 0:
        return []
    frames_dir.mkdir(parents=True, exist_ok=True)
    out: list[dict] = []
    for i, at in enumerate((Fraction(1, 10), Fraction(1, 2), Fraction(9, 10))):
        stamp = float(dur * at)  # tool-boundary seconds for ffmpeg only
        frame = frames_dir / f"frame{i}.png"
        try:
            subprocess.run([exe, "-v", "error", "-ss", f"{stamp:.3f}",
                            "-i", str(path), "-frames:v", "1", "-y", str(frame)],
                           capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if frame.exists():
            info = photo_info(frame)
            out.append({
                "at": frac_str(at), "width": info["width"], "height": info["height"],
                "dominant_colors": info["dominant_colors"],
                "brightness": info["brightness"],
            })
    return out


def _wav_stats(path: Path) -> dict:
    import wave
    stats: dict = {}
    try:
        with wave.open(str(path), "rb") as w:
            params = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes())
            ch, width, rate, n = params
            stats = {"channels": ch, "sample_rate": rate, "frames": n,
                     "sample_width": width}
            if width == 2 and n > 0:
                import array
                peak = 0
                total_sq = 0
                count = 0
                remaining = n * ch
                while remaining > 0:
                    raw = w.readframes(min(65536, remaining // max(ch, 1) or 1))
                    if not raw:
                        break
                    samples = array.array("h")
                    samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
                    for s in samples:
                        peak = max(peak, abs(int(s)))
                        total_sq += int(s) * int(s)
                        count += 1
                    remaining -= len(samples) // max(ch, 1)
                full = 32768
                if count:
                    stats["peak"] = frac_str(Fraction(peak, full))
                    stats["mean_square"] = frac_str(Fraction(total_sq, count * full * full))
    except (wave.Error, EOFError, OSError):
        pass
    return stats


def media_info(path: Path, frames_dir: Path | None = None) -> dict:
    """Read a video or a sound: measured streams, frames, waveform facts."""
    ext = path.suffix.lower()
    info = _stream_summary(_probe(path))
    info["type"] = "video" if ext in VIDEO_EXTS else "audio"
    if info["type"] == "video":
        info["frames"] = video_frames(path, frames_dir) if frames_dir else []
    else:
        wav = _wav_stats(path) if ext == ".wav" else {}
        info["wave"] = wav
        if wav.get("sample_rate") and "audio" not in info:
            info["audio"] = {"codec": "pcm", "sample_rate": wav["sample_rate"],
                             "channels": wav["channels"]}
        if wav.get("frames") and wav.get("sample_rate") and info["duration"] == "0/1":
            info["duration"] = frac_str(Fraction(wav["frames"], wav["sample_rate"]))
    return info


def caption_for(path: Path) -> str:
    """Spoken words, honestly: only from a same-name subtitle file."""
    for ext in (".srt", ".vtt"):
        sibling = path.with_suffix(ext)
        if sibling.exists():
            return read_text(sibling)
    return ""
