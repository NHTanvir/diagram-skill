# diagram-skill — draw.io diagram skill for AI agents, no desktop app needed

[![CI](https://github.com/NHTanvir/diagram-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/NHTanvir/diagram-skill/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

Your agent writes a short text spec, and you get an editable `.drawio` file with a computed layout. A geometric check finds overlaps, cut-off labels and lines that run through shapes, in these files and in any other `.drawio` file. It is for people who want draw.io diagrams from an agent, or a check for diagrams in CI. It is plain Python without dependencies.

![Checkout example: a shopper, a shop with services and data stores, and a payment provider](examples/checkout.svg)

This is [examples/checkout.txt](examples/checkout.txt), drawn by the built-in SVG preview.

## Install

The command line tool (Python 3.11 or newer):

```
pip install git+https://github.com/NHTanvir/diagram-skill
```

The agent skill, which uses that tool: `npx skills add NHTanvir/diagram-skill`, or copy `skills/diagram/` into `.claude/skills/`. The repo is also a Claude Code plugin marketplace:

```
/plugin marketplace add NHTanvir/diagram-skill
/plugin install diagram-skill@diagram-skill
```

## Use

Write a spec, `checkout.txt`:

```
title: Checkout
direction: LR
user [Shopper] shape=person
group "Shop" {
  web [Web app]
  db [Orders] shape=db
}
user -> web: HTTPS
web -> db: SQL
```

Build it. This writes `checkout.drawio` and then checks that file:

```
$ diagram-skill build checkout.txt --svg checkout.svg
checkout.drawio: Checkout: 5 shapes, 2 edges, 0 crossings
0 findings
```

Check a file that somebody drew by hand:

```
$ diagram-skill check handmade.drawio
handmade.drawio: Page-1: label-overflow: the label 'Database with a very long name' needs about 171 x 14 px, the shape has 100 x 60
handmade.drawio: Page-1: edge-through-node: edge 'SQL' runs through 'Cache'
handmade.drawio: Page-1: label-collision: the edge label 'SQL' covers 'Cache'
handmade.drawio: Page-1: 3 shapes, 1 edges, 0 crossings
3 findings
```

Errors in a spec name the file and the line, all in one run:

```
$ diagram-skill build bad.txt
bad.txt:2: an edge needs a node on both sides, like: web -> api
bad.txt:3: unknown shape 'persn', did you mean 'person'? Shapes: box, rounded, service, db, person, document, diamond, ellipse
```

### Commands

| Command | What it does |
| --- | --- |
| `build SPEC [-o FILE] [--svg FILE] [--json]` | Spec to `.drawio`, then the check. `-` reads standard input |
| `check FILE... [--json] [--max-crossings N]` | Check `.drawio` files, plain or compressed, all pages |
| `svg FILE [-o FILE] [--page N]` | Draw one page as SVG |
| `shapes` | List shapes, colors and check rules |

The spec format is in [skills/diagram/reference/spec.md](skills/diagram/reference/spec.md).

### Check rules

| Rule | Finding |
| --- | --- |
| `overlap` | Two shapes cover each other. Members of a group and shapes drawn on top of a larger one are fine |
| `label-overflow` | The label is probably larger than its shape |
| `dangling-edge` | An edge is not attached to a shape at both ends |
| `edge-through-node` | An edge runs through a shape that it does not connect |
| `edge-overlap` | Two edges without a common end share a line |
| `label-collision` | An edge label covers a shape or another edge label |
| `low-contrast` | Label and background have a contrast ratio below 4.5, or below 3 for large text |
| `crossings` | More crossing edges than `--max-crossings` allows. Without that option they are only counted |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No findings |
| 1 | Unreadable file, error in the spec, or wrong use |
| 2 | Findings |

## When to use something else

Use `diagram-skill` when you want editable draw.io diagrams and a check for CI without the draw.io desktop app. Use [drawio-skill](https://github.com/Agents365-ai/drawio-skill) when you need importers for code, infrastructure files or database schemas, official cloud icons, Mermaid conversion or an MCP server. This project has none of those.

## Questions

**How do I generate a draw.io diagram from text?**
Write the nodes and edges in a text file and run `diagram-skill build file.txt`. You don't set any coordinates. The result is normal draw.io XML that you can edit further.

**How do I check .drawio files in CI?**
Run `diagram-skill check docs/*.drawio`. It exits with 2 if there are findings, so the job fails. It needs no browser and no screenshot.

**Why do arrows cross over boxes in my AI-generated diagram?**
Many files store only the two ends of an edge and leave the route to draw.io, which doesn't always go around other shapes. `build` computes a route around all nodes and stores every bend in the file.

**How do I read a compressed .drawio file in Python?**
The text in `<diagram>` is base64, then raw deflate, then URL encoding. `diagram_skill.read.load(path)` does this and returns pages with absolute positions.

## Limits

- The files were not opened in draw.io itself, because it was not available during development. The tests read the XML back with this tool's own reader, and the pictures come from its own SVG preview.
- The reader was tested with files written in the draw.io format by the tests, not with a collection of real diagrams.
- Developed and tested on Linux with Python 3.14. CI also runs 3.11. Windows, macOS and the Claude Code plugin install were not tested.
- Text sizes are estimates from Helvetica widths, with 10% slack. Labels with their own font size, color or images are skipped.
- Edges that draw.io routes when it opens a file have no stored line. They are counted as "not checked", not guessed.
- A spec can have 100 nodes and 200 edges. A dense graph of that size took about 12 seconds to build.
- Built-in shapes only. No PNG or PDF export, use draw.io for that.
- Files with a DOCTYPE are refused, and so are pages that inflate to more than 20 MB in total.

## Contributing

```
pip install -e ".[dev]"
ruff check .
pytest
```

A change to the layout also changes the files in `examples/`. Build them again with `--svg` and look at the result.

## License

[MIT](LICENSE)
