"""Explicit single-user loopback workspace for trusted local studies."""

import argparse
import secrets
import sqlite3
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import atlas_cli, desk_archive, desk_jobs, desk_science
from .evidence import CaseError, Document, decode, encode, fields
from .storage import check_directory

LIMIT = 48 * 1024**2
VERSION = "study-workspace/1"


def dispatch(root: Path, value: object) -> Document:
    envelope = fields(value, {"format", "action", "input"})
    name = envelope["action"]
    data = envelope["input"]
    if envelope["format"] != VERSION or not isinstance(data, dict) or not isinstance(name, str):
        raise CaseError("Use the matching study workspace version.")
    if name == "columns":
        return desk_archive.columns(desk_archive.binary(data["file"]))
    if name == "match":
        return desk_science.match(data)
    if name in {"profile", "validation", "integrity", "flux"}:
        return desk_science.product(name, data)
    if name == "inventory":
        return desk_science.inventory(data)
    if name == "review":
        from .desk_review import dispatch as review

        return review(root, data)
    if name == "diagnostic":
        from .desk_cases import dispatch as diagnostic

        return diagnostic(root, data)
    with desk_archive.journal(root) as db:
        if name == "run_file":
            saved = desk_science.record(db, data["id"])
            return dict(file=desk_archive.pack(encode(saved).encode()))
        if name == "bands":
            from .desk_transits import bands

            return bands(db, data)
        if name == "transit_example":
            from .desk_transits import example

            return example(db, data.get("partial") is True)
        if name == "register":
            return dict(**desk_archive.register(db), jobs=desk_jobs.listing(root))
        if name == "import":
            return desk_archive.import_data(db, data)
        if name in ("source", "original", "table", "lag"):
            row = desk_archive.source(db, data["parent"])
            audit = decode(row["audit"])
            if name == "source":
                return dict(id=row["id"], report=audit)
            if name == "original":
                return dict(file=desk_archive.pack(row["original"]), name=audit["source_file"])
            obs = desk_archive.observation(db, row["id"])
            if name == "lag":
                if "cadence" not in audit["mapping"]["columns"]:
                    raise CaseError("A slot lag needs recorded cadence numbers.")
                return desk_science.lag(obs, data["count"], audit["mapping"]["cadence_s"])
            return dict(file=desk_archive.pack(row["prepared"]), name="table.json")
        if name in ("draft", "attach"):
            return desk_archive.note(db, data, attach=name == "attach")
        if name == "analyse":
            return desk_science.analyse(db, data["parent"], data["kind"], data["params"])
        if name in ("record", "replay"):
            return desk_science.record(db, data["id"], replay=name == "replay")
        if name in (
            "prepare",
            "pilot",
            "status",
            "step",
            "outbound",
            "receive",
            "return",
            "accept",
        ):
            return desk_jobs.action(root, db, name, data)
    raise CaseError("Unknown workspace operation.")


class Desk(ThreadingHTTPServer):
    # Independent connections allow browser preconnect. Serialize work and storage.
    daemon_threads = False
    block_on_close = True
    allow_reuse_address = False

    def __init__(self, root: Path, page: str):
        root.mkdir(mode=0o700, exist_ok=True)
        check_directory(root)
        with desk_archive.journal(root):
            pass
        self.root = root
        self.lock = threading.Lock()
        self.capability = secrets.token_urlsafe(32)
        self.page = page.encode()
        super().__init__(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    timeout = 12
    server: Desk

    def log_message(self, format: str, *args: object) -> None:
        # No filenames, credentials or user content in the terminal.
        pass

    def reply(self, status: int, payload: bytes = b"", kind: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def local(self) -> bool:
        return self.headers.get_all("Host") == [self.server.origin.removeprefix("http://")]

    def do_GET(self) -> None:
        if self.local() and self.path == "/":
            self.reply(200, self.server.page, "text/html")
        else:
            self.reply(404)

    def do_POST(self) -> None:
        if (
            not self.local()
            or self.path != "/work"
            or self.headers.get_all("Origin") != [self.server.origin]
            or self.headers.get_all("Content-Type") != ["application/json"]
            or self.headers.get("Transfer-Encoding") is not None
            or not secrets.compare_digest(
                self.headers.get("X-Study", "").encode(), self.server.capability.encode()
            )
        ):
            self.reply(403)
            return
        sizes = self.headers.get_all("Content-Length") or []
        if (
            len(sizes) != 1
            or not sizes[0].isascii()
            or not sizes[0].isdigit()
            or len(sizes[0]) > 9
            or not 0 < int(sizes[0]) <= LIMIT
        ):
            self.reply(413)
            return
        raw = self.rfile.read(int(sizes[0]))
        if len(raw) != int(sizes[0]):
            self.reply(400)
            return
        try:
            with self.server.lock:
                result = dispatch(self.server.root, decode(raw))
                output = encode(result).encode()
        except CaseError as exc:
            self.reply(422, encode(dict(error=str(exc)[:500])).encode())
        except (OSError, sqlite3.Error):
            self.reply(
                409, encode(dict(error="Check the private workspace and available disk.")).encode()
            )
        except (
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
            ValueError,
            ArithmeticError,
            RecursionError,
        ):
            self.reply(
                400, encode(dict(error="Check input fields, units and file format.")).encode()
            )
        else:
            self.reply(200, output)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    try:
        with Desk(args.directory, atlas_cli.workspace(parser, local=True)) as server:
            print("Local study workspace. Keep this terminal open. Press Ctrl+C to stop.")
            url = server.origin + "/#" + server.capability
            if args.no_browser or not webbrowser.open(url):
                print("Private link for this session only. Do not share.", flush=True)
                print(url, flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        print("Workspace stopped.")
    except (OSError, sqlite3.Error, CaseError) as exc:
        print(
            f"Workspace unavailable ({type(exc).__name__}). Check the local folder.",
            file=sys.stderr,
        )
        return 1
    return 0
