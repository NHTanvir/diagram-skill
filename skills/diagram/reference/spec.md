# Spec format

One statement per line. Empty lines and lines that start with `#` are ignored.

| Line | Meaning |
| --- | --- |
| `title: Checkout` | Page name, and a heading above the diagram |
| `direction: LR` | `LR` left to right (default) or `TB` top to bottom |
| `web [Web app]` | A node with the id `web`. Without `[label]` the id is the label |
| `web [Web app] shape=service color=blue` | Options come after the label |
| `group "Shop" {` ... `}` | A box around nodes. Groups can hold groups. `color=` works here too |
| `web -> api: HTTPS` | An edge with a label |
| `a -> b -> c` | Two edges. A label goes on both |
| `api -> api: retry` | A self-loop |

Ids use letters, digits, `_`, `.` and `-`. Write `\n` in a label for a line break. A node must have its own line, so that a typo in an edge is an error and not a new node. Edges connect nodes, not groups. The limit is 100 nodes and 200 edges.

Arrows: `->` solid, `-->` dashed, `--` without a head, `<->` both ways.

Shapes: `box` (default), `rounded`, `service` (hexagon), `db` (cylinder), `person`, `document`, `diamond` (decision), `ellipse` (start or end).

Colors: `white`, `grey`, `blue`, `green`, `yellow`, `orange`, `red`, `purple`, or a fill as `#RRGGBB`. The text color is picked for contrast.

## Flowchart

```
direction: TB
start [Open a pull request] shape=ellipse
ci [Run the tests] shape=rounded
pass [Tests pass?] shape=diamond
fix [Fix the branch] shape=rounded color=red
merge [Merge] shape=ellipse color=green
start -> ci -> pass
pass -> merge: yes
pass -> fix: no
fix -> ci
```

## Nested groups

```
direction: LR
group "Cloud" {
  api [API] shape=service
  group "Private network" {
    db [Postgres] shape=db
    cache [Cache] shape=db color=orange
  }
}
api -> db: SQL
api -> cache: read
```
