# Wire harnesses and enclosure reflow

Start with the [fictional three-axis CNC config](../examples/wire-harness/cnc.json).
From the skill checkout with the [instruction environment](work-instructions.md)
active and Playwright Chromium installed, build either layout.

```sh
python tools/work_instructions.py examples/wire-harness/cnc.json --harness \
  --root examples/wire-harness --layout prototype --out output/cnc
python tools/work_instructions.py examples/wire-harness/cnc.json --harness \
  --root examples/wire-harness --layout production --out output/cnc
python tools/verify_instruction_package.py output/cnc/prototype/r001 \
  --report output/cnc/prototype-review.json
```

## Author the connections once

Keep the harness config, engineering references, images and measurements in the
consuming project. Paths are relative to its `--root`. The
[input schema](../schemas/wire-harness-v1.json) defines the fields.

- Give each conductor a permanent wire ID and two terminal IDs. Include the
  enclosure, device or strip, and marked terminal in each ID. Use the same
  convention for machine, field and building interfaces. Take terminations and
  material specifications from the project's wiring schedule.
- Define physical stock in `stock` and cut instances in `cuts`. A single wire
  carries its own spec. A cable carries a spec per named core. All cores of the
  same physical cable reference one cut. Unused cores may be omitted from the
  operations. Name any required shield/drain termination explicitly.
- A hardware jumper has a stock ID and an ordered list of every bridged
  terminal. The first and last markers bound the span. Intermediate dots show
  the included positions. A cut-wire jumper uses the ordinary wire form.
- Arrange passes in bench order. For example, begin with protective bonding
  when the project calls for it, then local runs, inter-box runs and machine
  interfaces. Keep adjacent runs of the same gauge, color and insulation
  together for a combined overlay. Each run also gets its own install and QC
  page, with the same marker number and wire ID on the drawing and photo.
  Author the actual inspection criterion in `qc`, and any unresolved requirement
  in `hold`. The compiler gives both ends the same label.

## Change the enclosure

Define reusable panel rows in `panels`. Each component has a tag, rectangular
footprint and terminal offsets in mm from its upper-left corner. Supply usable
width, height, edge margin and component gap for each enclosure in each
`layout`. Within an authored row the generator places components left to right
and wraps at the usable width. The next authored row starts below the deepest
component on the previous row. Overflow identifies the component and enclosure.
The drawing stacks the selected panels side by side and repositions terminal
markers from their component offsets.

This is a two-dimensional fit estimate. Verify available rails and ducts,
clearances, door depth, bend radii and wire lengths on the physical build.
Assign each cut its own measured length in each layout. A null length creates
a mandatory hold on every conductor using that cut. Source and destination IDs
stay fixed when the layout changes.

## Pair a drawing and a bench photo

A view can use a generated drawing (`{"panels":["Cabinet","Junction"]}`) or a
project-authored front elevation (`{"path":"drawings/front.svg","terminals":{...}}`).
Add a sibling `photo` for a straight-on JPEG or PNG of that specific layout.
Each image uses its own terminal anchors. Coordinates are fractions of image
width and height, measured from the top left. For example:

```json
"photo": {
  "path": "photos/prototype-front.jpg",
  "terminals": {"CAB/X:IN":[0.22,0.31], "JCT/X:NO":[0.79,0.65]},
  "routes": {"X-IN":[[0.22,0.45],[0.79,0.45]]}
}
```

Provide anchors for every terminal used in the pass, including named off-panel
interface callouts when appropriate. Each drawing or photo may carry its own
optional intermediate route points. Without those points the line simply joins
the endpoints. Derive cut lengths independently. Review the paired views after
changing camera angle, revision or enclosure size.

## Build and inspect

Each layout and revision gets an immutable directory with an offline HTML
guide, printable PDF, picks CSV (one row per cable, individual wire or bridge),
label CSV (one row per wire end), BOM, source snapshots and a hashed manifest.
Pass `--previous` with a prior package of the same product and layout for review
impact. The shared process validator and [build records](work-instructions.md)
accept the generated operation IDs (`install.X-IN`) and individual check IDs
(`qc.X-IN`). Record the machine serial/build ID and evidence against that
instruction revision. A printed checkbox is a place to capture the check.
Release requires a named reviewer and resolution of mandatory holds.
