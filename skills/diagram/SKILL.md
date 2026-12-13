---
name: diagram
description: Draws architecture diagrams, flowcharts and data-flow diagrams as editable draw.io files from a short text spec, and checks any .drawio file for overlaps, cut-off labels and lines that run through shapes. Use when the user asks for a diagram, a flowchart or a .drawio file, or wants an existing draw.io diagram checked.
---

# Diagram

You write a text spec. The tool computes the layout, writes the `.drawio` file and checks it. Never write draw.io XML or coordinates yourself.

## Before you start

Run `diagram-skill --version`. If the command is missing, ask the user before you install it:

```
pip install git+https://github.com/NHTanvir/diagram-skill
```

## Draw a diagram

1. Read the code or docs that the diagram is about. Only draw nodes and edges that you found there or that the user named.
2. Write the spec, for example `docs/checkout.txt`:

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

3. Build it:

   ```
   diagram-skill build docs/checkout.txt --svg docs/checkout.svg
   ```

4. Act on the exit code:
   - `0`: no findings.
   - `1`: the spec has errors. Each one names its line. Fix them all and build again.
   - `2`: the layout has findings. Change the spec (see below) and build again. Stop after three rounds and tell the user what is left.
5. Give the user the `.drawio` file for editing and the `.svg` file for a quick look. Keep the spec next to them.

## Write a good spec

- At most about 15 nodes. Split a larger picture into an overview and details.
- `LR` for systems and data flow, `TB` for flowcharts.
- Declare nodes in reading order. In a cycle, the node you declare first comes first.
- Labels of one to four words. Edge labels say what flows: `HTTPS`, `new order`, `yes`.
- A group is a real boundary, like a network, a service or a team.
- Arrows: `->` solid, `-->` dashed, `--` without a head, `<->` both ways.

All shapes, colors and options: [reference/spec.md](reference/spec.md)

## Fix findings

| Finding | What to change in the spec |
| --- | --- |
| `label-collision` | Shorten the edge label, or drop it if the nodes make it clear |
| `edge-through-node`, `edge-overlap` | Try the other direction, declare nodes in another order, or remove an edge that says little |
| `label-overflow` | Shorten the label, or break it with `\n` |
| `low-contrast` | Use a named color |
| many crossings | Split the diagram, or group the nodes that talk to each other |

## Check a file that someone else made

```
diagram-skill check docs/*.drawio --json
```

Report the findings with the names of the shapes. Don't change a hand-made file unless the user asks. `edges_without_route` counts lines that draw.io routes when it opens the file. The check can't judge those, so say so.
