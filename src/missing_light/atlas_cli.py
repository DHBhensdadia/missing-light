"""Package a local tool index with the installed command reference and report readers."""

import argparse
import base64
import hashlib
import json
import re
import sys
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

from .evidence import Document, Observation, encode
from .inspection import evidence, render_view
from .measurement import Window
from .storage import write_private


def configure(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("output", type=Path, help="new standalone .html file")


def asset(name: str) -> str:
    return files("missing_light").joinpath("atlas", name).read_text(encoding="utf-8")


def commands(parser: argparse.ArgumentParser) -> Document:
    """Resolve nested usage with the same parser used to run the command."""
    result: Document = {}

    def visit(p: argparse.ArgumentParser, path: tuple[str, ...]) -> None:
        for action in p._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    visit(child, (*path, name))
                return
        # The case path is positional and precedes its verb, even when asking for help.
        tokens = ["case", "case.sqlite", path[1]] if path[0] == "case" else list(path)
        result[".".join(path)] = dict(
            help=p.format_help().strip(), command=" ".join(["missing-light", *tokens, "--help"])
        )

    visit(parser, ())
    return result


def signature(code: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(code.encode()).digest()).decode() + "'"


def workspace(parser: argparse.ArgumentParser, *, local: bool = False) -> str:
    """Keep the original renderer bytes separate from the replaceable JSON payload."""
    topics = json.loads(asset("topics.json"))
    tools = json.loads(asset("tools.json"))
    inputs = json.loads(asset("inputs.json"))
    catalog = commands(parser)
    shells: Document = {}
    script = "\n".join(
        asset(name) for name in ("workspace.js", "optics.js", "library.js", "series.js")
    )
    if local:
        script += "\n" + "\n".join(
            asset(name)
            for name in (
                "workbench.js",
                "acquisition.js",
                "analysis.js",
                "signal_plots.js",
                "signal_search.js",
                "signal_fit.js",
                "signals.js",
                "diagnostics.js",
                "detector.js",
                "hypotheses.js",
                "validation.js",
                "sensitivity.js",
                "review.js",
                "learning.js",
                "campaign.js",
                "handoff.js",
                "observing.js",
                "night.js",
                "follow.js",
                "observations.js",
                "work.js",
            )
        )
    bridge = asset("reader.js")
    template = asset("workspace.html").replace("@SCRIPT@", script)
    if local:
        template = template.replace(
            "default-src 'none';", "default-src 'none'; connect-src 'self';", 1
        )
        template = template.replace("@BENCH@", asset("workbench.html"))
    else:
        template = template.replace("@BENCH@", "")
    inline = template.split("<script>", 1)[1].split("</script>", 1)[0]
    allowed = [signature(inline), signature(bridge)]
    marker = {"slot": "atlas-report-data"}
    for view in sorted({tool["view"] for tool in tools.values() if "view" in tool}):
        report = render_view(marker, view)
        head, tail = report.split(encode(marker))
        title = report.split("<title>")[1].split("</title>")[0].split(" · ")[-1]
        allowed.append(signature(tail.split("<script>")[1].split("</script>")[0]))
        shells[view] = dict(head=head, tail=tail, title=title)
    example = evidence(
        Observation.parse(asset("example.json").encode()),
        Window("1", "1.2", 17, minimum=2),
        simulated=True,
    )
    payload = dict(
        local=local,
        version=version("missing-light"),
        guide=json.loads(asset("guide.json")),
        topics=topics,
        tools=tools,
        inputs=inputs,
        commands=catalog,
        shells=shells,
        example=example,
        bridge=bridge,
        bridgeHash=signature(bridge),
    )
    parts = {
        "CSS": asset("workspace.css")
        + "\n"
        + asset("library.css")
        + (
            "\n"
            + asset("workbench.css")
            + "\n"
            + asset("signals.css")
            + "\n"
            + asset("diagnostics.css")
            + "\n"
            + asset("validation.css")
            + "\n"
            + asset("review.css")
            + "\n"
            + asset("observing.css")
            if local
            else ""
        ),
        "ALLOW": " ".join(allowed),
        "PAYLOAD": encode(payload).replace("<", r"\u003c"),
    }
    return re.sub(r"@(CSS|ALLOW|PAYLOAD)@", lambda m: parts[m[1]], template)


def run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    path: Path = args.output
    if path.suffix.lower() != ".html":
        print("Choose a new .html file for the tool atlas.", file=sys.stderr)
        return 1
    try:
        page = workspace(parser)
        write_private(path, page)
    except FileExistsError:
        print("Output already exists. Choose a new file.", file=sys.stderr)
        return 1
    except OSError as error:
        print(
            f"Atlas unavailable ({type(error).__name__}). Check the installation and folder.",
            file=sys.stderr,
        )
        return 1
    print("Open the tool atlas in your browser. No server or network is needed.")
    return 0
