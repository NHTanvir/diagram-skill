"""Command line. Exit codes: 0 no findings, 2 findings, 1 for unreadable input, a spec error or wrong use."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .check import RULES, as_dict, check_page
from .layout import arrange
from .read import DrawioError, load, short
from .route import route
from .spec import SpecError, parse
from .styles import COLORS, SHAPES
from .svg import to_svg
from .write import to_drawio


class Failure(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse would exit with 2, which means "findings" here
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build(text: str) -> str:
    """Spec text to .drawio XML."""
    graph = parse(text)
    layout = arrange(graph)
    return to_drawio(graph, layout, route(graph, layout))


def _write(path: Path, text: str) -> None:
    try:
        path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as error:
        raise Failure(f"can't write {path}: {error.strerror}") from None


def _pages(path: str):
    try:
        return load(path)
    except DrawioError as error:
        raise Failure(f"{path}: {error}") from None


def _report(paths: list[str], as_json: bool, limit: int | None) -> int:
    files, total, failed = [], 0, []
    for path in paths:
        try:
            checked = [check_page(page, limit) for page in _pages(path)]
        except (Failure, ValueError) as error:
            failed.append(str(error) if str(error).startswith(path) else f"{path}: {error}")
            continue
        findings = [f for _, found in checked for f in found]
        total += len(findings)
        files.append(
            {"file": path, "pages": [s for s, _ in checked], "findings": [as_dict(f) for f in findings]}
        )
    if as_json:
        print(json.dumps({"files": files, "errors": failed, "total": total}, indent=2, ensure_ascii=False))
    else:
        for file in files:
            for found in file["findings"]:
                print(f"{file['file']}: {short(found['page'])}: {found['rule']}: {found['message']}")
            for page in file["pages"]:
                line = (
                    f"{file['file']}: {short(page['name'])}: {page['nodes']} shapes, {page['edges']} edges, "
                )
                line += f"{page['crossings']} crossings"
                if page["edges_without_route"]:
                    line += (
                        f", {page['edges_without_route']} edges not checked (draw.io routes them on opening)"
                    )
                print(line)
        if files:
            print(f"{total} finding{'' if total == 1 else 's'}")
    for message in failed:
        print(f"error: {message}", file=sys.stderr)
    return 1 if failed else 2 if total else 0


def _build(args) -> int:
    if args.spec == "-" and not args.output:
        raise Failure("reading from standard input needs --output FILE.drawio")
    try:
        text = sys.stdin.read() if args.spec == "-" else Path(args.spec).read_text("utf-8-sig")
    except OSError as error:
        raise Failure(f"can't read {args.spec}: {error.strerror}") from None
    except UnicodeDecodeError:
        raise Failure(f"{args.spec} is not UTF-8 text") from None
    output = Path(args.output or Path(args.spec).with_suffix(".drawio"))
    if args.spec != "-" and output.resolve() == Path(args.spec).resolve():
        raise Failure("the output would replace the spec, use --output")
    try:
        result = build(text)
    except SpecError as error:
        raise Failure("\n".join(f"{args.spec}:{line}: {message}" for line, message in error.errors)) from None
    _write(output, result)
    if args.svg:
        _write(Path(args.svg), to_svg(_pages(str(output))[0]))
    return _report([str(output)], args.json, None)


def _svg(args) -> int:
    pages = _pages(args.file)
    if not 1 <= args.page <= len(pages):
        raise Failure(f"{args.file} has {len(pages)} page(s), there is no page {args.page}")
    svg = to_svg(pages[args.page - 1])
    if args.output:
        _write(Path(args.output), svg)
    else:
        sys.stdout.write(svg)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="diagram-skill", description="Text spec to draw.io diagram, with a layout check.")
    parser.add_argument("--version", action="version", version=f"diagram-skill {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    cmd = commands.add_parser("build", help="write a .drawio file from a text spec, then check it")
    cmd.add_argument("spec", help="spec file, or - for standard input")
    cmd.add_argument("-o", "--output", help="default: the spec file name with .drawio")
    cmd.add_argument("--svg", help="also write an SVG preview to this file")
    cmd.add_argument("--json", action="store_true")
    cmd = commands.add_parser("check", help="find layout problems in .drawio files")
    cmd.add_argument("files", nargs="+")
    cmd.add_argument(
        "--max-crossings", type=int, metavar="N", help="report a page with more crossings than this"
    )
    cmd.add_argument("--json", action="store_true")
    cmd = commands.add_parser("svg", help="draw one page as SVG")
    cmd.add_argument("file")
    cmd.add_argument("-o", "--output", help="default: standard output")
    cmd.add_argument("--page", type=int, default=1)
    commands.add_parser("shapes", help="list shapes, colors and check rules")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            return _build(args)
        if args.command == "check":
            return _report(args.files, args.json, args.max_crossings)
        if args.command == "svg":
            return _svg(args)
        print("Shapes:", *(f"  {name:<10}{shape.about}" for name, shape in SHAPES.items()), sep="\n")
        print("Colors:", "  " + " ".join(COLORS) + " or #RRGGBB", sep="\n")
        print("Rules:", *(f"  {name:<19}{about}" for name, about in RULES.items()), sep="\n")
        return 0
    except Failure as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
