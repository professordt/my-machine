# My Machine

Your photos and your writing, read by your own machine — and only yours.

Drop your data in. Ask questions. It answers from your files, with the
file named, the way a person who read your notebook would answer. Nothing
is uploaded, nothing is shared, and there is no account.

## The three rules this machine keeps

1. **No RAGs.** There is no embedding pipeline and no vector store. The
   machine reads your actual files, one at a time, and answers from the
   sentences in them. What it says, it can point to.
2. **No everyone's data.** The vault holds only what you put in it. No
   other person's files, no web corpus, no training set. If a file is not
   in your vault, the machine's honest answer is "I found nothing."
3. **No overload.** One file at a time, intake capped per file, unchanged
   files skipped by hash, and only the strongest few sentences kept in
   hand while scanning. It sets its questions down lightly and reads slow.

All scores are exact fractions of a named whole — a sentence matches a
question by the share of the question's terms it carries, a color holds
its share of the photo whole. No floating point anywhere in the thinking.

## Quick start

Double-click **`START.bat`**. A page opens on this computer only
(`127.0.0.1:8765`): drop files in, then ask.

Or from a terminal in this folder:

```
python -m personal_machine add C:\Users\you\Documents\notes
python -m personal_machine ask what color is the bicycle
python -m personal_machine photos
python -m personal_machine chat
```

## What it reads

**Language** — plain text, Markdown, logs, CSV/TSV, JSON (all its string
values), HTML, Word `.docx`, PowerPoint `.pptx`, Excel `.xlsx`, PDF text
layers, RTF, and subtitle files (`.srt`, `.vtt`). It tokenizes, stems
lightly, and can summarize any text file it holds.

**Photos** — JPG, PNG, GIF, BMP, WebP, TIFF. For each photo it reads the
dimensions and format, the dominant colors (each named, each with its
share of the photo whole), the average color and brightness as fractions,
a perceptual fingerprint for recognizing near-duplicates, and EXIF facts
when present (date taken, camera). If the free `tesseract` program is
installed, it also reads text printed inside photos.

Photos without Pillow installed still yield dimensions and format from
their headers; `pip install pillow` unlocks colors and EXIF.

**Video** — MP4, MOV, MKV, WebM, AVI, M4V, read through `ffprobe`/`ffmpeg`
when present: duration as an exact fraction of seconds, resolution,
codec, frame rate, the sound streams inside, and frames sampled at 1/10,
1/2, and 9/10 of the duration whole — each frame then read exactly like a
photo (dominant colors with their shares, brightness).

**Sound** — MP3, WAV, FLAC, OGG, M4A, AAC, Opus: duration, codec, sample
rate, channels, bit rate, and for WAV files the waveform itself (peak and
mean square as fractions of full scale).

Spoken words are never invented. The machine reads speech only from a
subtitle file with the same name sitting beside the media (`clip.srt`
next to `clip.mp4`), or from a subtitle file added on its own — those
words then answer questions and show up in search like any other text
you gave it. Without `ffmpeg` on the box, video and sound still enter
the vault by name and size, honestly labeled unread.

## Commands

- `add <path>...` — read files or whole folders into `vault/`. Re-adding
  the same folder costs nothing; unchanged files are skipped.
- `ask <question...>` — answer from your files, citations included.
- `search <words...>` — find the files that mention them.
- `photos` — list every photo with what the machine reads in it.
- `media` — list every video and sound: duration, streams, sampled frames.
- `describe <filename>` — one photo, in full.
- `summary <filename>` — the strongest sentences of one text file.
- `status` — counts of the vault whole: files, texts, photos, words.
- `chat` — ask back and forth until `:quit`.
- `serve [--port 8765] [--open]` — the web page. Date can also be asked
  over JSON: `POST /ask` with `{"question": "..."}`.

## Running it on a stronger box (the 230)

The whole machine is this one folder — no install step, no database
server, no model downloads. Copy the folder to the 230 and run
`sh START.sh` there (Python 3 standard library only; Pillow and ffmpeg
are optional readers). Point `--vault` at wherever your files live.

On a slow machine it still behaves: photos are measured from a thumbnail
(at most 1024x1024 of the frame whole), video yields three sampled
frames rather than a transcode, intake is capped per file, and unchanged
files are skipped by hash. It will be slow on an old Dell — it is built
so slow is survivable: one file at a time, nothing in the background,
nothing re-read twice.

## Where things live

- `vault/files/` — your originals, copied once and hash-named.
- `vault/text/` — the extracted language of each text file.
- `vault/manifest.jsonl` — one line per file: hash, name, kind, photo facts.

Delete the `vault` folder and the machine forgets everything. It is yours.

## Run the checks

```
python -m unittest discover -s tests -v
```
