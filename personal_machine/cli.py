"""Command line: add your data, ask, search, describe. All local."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import core
from .core import default_vault


def _vault(args) -> Path:
    return Path(args.vault) if args.vault else default_vault()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="my-machine",
                                description="Your own machine: drop in your photos and "
                                            "writing, ask it questions. Nothing leaves.")
    p.add_argument("--vault", default=None, help="vault folder (default: ./vault)")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="read files/folders into your vault")
    a.add_argument("paths", nargs="+")

    q = sub.add_parser("ask", help="ask a question answered from your files")
    q.add_argument("question", nargs="+")

    s = sub.add_parser("search", help="find files mentioning words")
    s.add_argument("query", nargs="+")

    sub.add_parser("photos", help="list your photos and what the machine reads in them")
    sub.add_parser("media", help="list your video and sound with measured facts")
    sub.add_parser("status", help="counts of what the machine holds")

    d = sub.add_parser("describe", help="describe one photo by file name")
    d.add_argument("name")

    m = sub.add_parser("summary", help="summarize one text file by name")
    m.add_argument("name")

    sub.add_parser("chat", help="interactive ask loop (:quit to leave)")

    sv = sub.add_parser("serve", help="open the kitchen-table web page")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--open", action="store_true")

    args = p.parse_args(argv)
    vault = _vault(args)

    if args.cmd == "add":
        for raw in args.paths:
            st = core.add_path(vault, Path(raw))
            print(f"{raw}: added {st['added']} file(s) of the batch whole "
                  f"({st['texts']} text, {st['photos']} photo, {st['media']} video/sound), "
                  f"{st['unchanged']} already held, {st['skipped']} skipped")
        return 0
    if args.cmd == "ask":
        res = core.ask(vault, " ".join(args.question))
        print(res["answer"])
        return 0
    if args.cmd == "search":
        hits = core.search(vault, " ".join(args.query))
        if not hits:
            print("Nothing in your files matches that yet.")
        for h in hits:
            print(f"- {h['name']} ({h['kind']}): {h['snippet']}")
        return 0
    if args.cmd == "photos":
        photos = core.list_photos(vault)
        if not photos:
            print("No photos in your vault yet. Add a folder of pictures.")
        for rec in photos:
            print("- " + core.describe_photo(rec))
        return 0
    if args.cmd == "status":
        st = core.stats(vault)
        print(f"Your machine holds {st['files']} file(s) of the vault whole: "
              f"{st['texts']} text, {st['photos']} photo, {st['media']} video/sound, "
              f"{st['words']} words read.")
        return 0
    if args.cmd == "media":
        media = core.list_media(vault)
        if not media:
            print("No video or sound in your vault yet.")
        for rec in media:
            print("- " + core.describe_media(rec))
        return 0
    if args.cmd == "describe":
        for rec in core.list_photos(vault):
            if rec["name"] == args.name:
                print(core.describe_photo(rec))
                return 0
        for rec in core.list_media(vault):
            if rec["name"] == args.name:
                print(core.describe_media(rec))
                return 0
        print(f"No photo or media named {args.name} in your vault.")
        return 1
    if args.cmd == "summary":
        for rec in core.load_records(vault):
            if rec["name"] == args.name and rec["kind"] == "text":
                for sent in core.summarize_text(core.record_text(vault, rec)):
                    print(sent)
                return 0
        print(f"No text file named {args.name} in your vault.")
        return 1
    if args.cmd == "chat":
        print("Ask me anything from your files. :quit leaves.")
        while True:
            try:
                line = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if line.lower() in {":quit", ":q", "quit", "exit", ""}:
                if line:
                    return 0
                continue
            print(core.ask(vault, line)["answer"])
            print()
    if args.cmd == "serve":
        from .server import serve
        serve(vault, args.port, args.open)
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
