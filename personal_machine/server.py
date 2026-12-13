"""Kitchen-table web page: drop files in, ask questions. Localhost only."""
from __future__ import annotations

import html
import json
import tempfile
import webbrowser
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import core

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>My Machine</title>
<style>
body{{font-family:Georgia,serif;max-width:44em;margin:2em auto;padding:0 1em;line-height:1.5}}
h1{{font-size:1.4em}} .box{{border:1px solid #999;border-radius:8px;padding:1em;margin:1em 0}}
.answer{{white-space:pre-wrap;background:#f4f1e8;padding:1em;border-radius:8px}}
input,button{{font-size:1em;padding:.4em .6em}} li{{margin:.3em 0}}
</style></head><body>
<h1>My Machine</h1>
<p>Your photos and your writing, read by your own machine. Everything stays
on this computer. Drop files in, then ask.</p>
{msg}
<form class="box" method="post" action="/upload" enctype="multipart/form-data">
<b>1. Drop your files here</b><br>
<input type="file" name="files" multiple required>
<button type="submit">Add to my machine</button>
<p><small>Photos, text, PDFs, Word docs, spreadsheets, subtitles — read one
file at a time. Files already held are skipped.</small></p></form>
<form class="box" method="post" action="/ask">
<b>2. Ask</b><br>
<input type="text" name="question" size="52" placeholder="What did I write about...?" required>
<button type="submit">Ask my machine</button></form>
{answer}
<div class="box"><b>Your photos</b><ul>{photos}</ul></div>
<div class="box"><b>Status</b><p>{status}</p></div>
</body></html>"""


def _page(vault: Path, msg: str = "", answer: str = "") -> bytes:
    photos = core.list_photos(vault)[:50]
    plist = "\n".join(f"<li>{html.escape(core.describe_photo(r))}</li>" for r in photos) \
        or "<li>No photos yet.</li>"
    st = core.stats(vault)
    status = (f"{st['files']} file(s) held of the vault whole — {st['texts']} text, "
              f"{st['photos']} photo, {st['media']} video/sound, {st['words']} words read.")
    body = PAGE.format(
        msg=f'<p class="answer">{html.escape(msg)}</p>' if msg else "",
        answer=f'<div class="box"><b>Answer</b><div class="answer">{html.escape(answer)}</div></div>' if answer else "",
        photos=plist, status=html.escape(status))
    return body.encode("utf-8")


def _multipart_files(body: bytes, content_type: str) -> list[tuple[str, bytes]]:
    raw = (f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n").encode() + body
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    out: list[tuple[str, bytes]] = []
    if msg.is_multipart():
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            fname = part.get_param("filename", header="content-disposition")
            if name == "files" and fname:
                out.append((Path(fname).name, part.get_payload(decode=True) or b""))
    return out


def make_handler(vault: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, body: bytes, ctype="text/html; charset=utf-8", code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send(_page(vault))

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            if self.path == "/upload":
                files = _multipart_files(body, self.headers.get("Content-Type", ""))
                added = unchanged = 0
                with tempfile.TemporaryDirectory() as td:
                    for name, data in files:
                        p = Path(td) / name
                        p.write_bytes(data)
                        st = core.add_path(vault, p)
                    # recount from vault state for the message
                    st_all = core.stats(vault)
                self._send(_page(vault, msg=f"Read {len(files)} dropped file(s). "
                                            f"Your machine now holds {st_all['files']} "
                                            f"file(s) of the vault whole."))
                return
            if self.path == "/ask":
                ctype = self.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    try:
                        question = json.loads(body or b"{}").get("question", "")
                    except ValueError:
                        question = ""
                    res = core.ask(vault, question)
                    self._send(json.dumps(res, ensure_ascii=False).encode(),
                               "application/json; charset=utf-8")
                    return
                form = parse_qs(body.decode("utf-8", "replace"))
                question = (form.get("question") or [""])[0]
                res = core.ask(vault, question)
                self._send(_page(vault, answer=res["answer"]))
                return
            self._send(b"not found", "text/plain", 404)

    return Handler


def serve(vault: Path, port: int = 8765, open_browser: bool = False) -> None:
    vault = Path(vault)
    vault.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(vault))
    url = f"http://127.0.0.1:{port}/"
    print(f"My Machine is open at {url}  (Ctrl+C to close)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nClosed. Your files stay in the vault.")
