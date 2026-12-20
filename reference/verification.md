# Verification patterns

Print numbers. A generator that ends with `residual 0.000` is trustworthy; one
that ends with "done" is not.

## Boolean residual (did the cut actually remove the cutter?)
```python
res = tool.common(plate).Volume
print("cutter residual %.3f mm^3" % res)      # expect 0.0
```

## Interference between mating parts
```python
inter = hrp85_body.common(plate).Volume       # expect 0
seat  = arbor.common(riser).Volume            # expect == intended seat volume, e.g. pi*r^2*5
```

## Symmetry residual (one SKU ×2)
```python
flipped = side.copy(); flipped.rotate(Vector(0,0,0), Vector(0,0,1), 180)
res = side.cut(flipped).Volume + flipped.cut(side).Volume
print("symmetry residual %.3f" % res)          # expect 0.0
```

## Expected-hole audit
```python
found = {(round(f.Surface.Center.x,1), round(f.Surface.Center.y,1), round(f.Surface.Radius*2,1))
         for f in shape.Faces if f.Surface.TypeId == "Part::GeomCylinder"}
for (x, y, d) in expected:
    assert (round(x,1), round(y,1), round(d,1)) in found, "hole D%.1f at (%.1f,%.1f) missing" % (d, x, y)
```
Also report holes that pass through a bend zone or fall closer than the
vendor's minimum hole-to-bend distance.

## Keep-out / fixture clash per SKU
```python
for sku in skus:
    clash = guide.common(riser_envelope(sku)).Volume + guide.common(arbor_envelope(sku)).Volume
    if clash > 0: print("FIXTURE CLASH %s: %.1f mm^3" % (sku, clash))
```
A clash the generator reports is a design decision surfaced, not a bug hidden.

## Desired contact vs. forbidden collision (and multi-SKU drift)
Zero interference passes even when a tool misses the workpiece in thin air or a
transferred carrier floats above its pallet. Pair collision checks with positive
engagement checks (tool reaches target face, payload seats cleanly at both
handoff endpoints) and verify fixed welded/machined datums stay identical across
all SKUs. For full multi-axis / electrical release checks (phantom motion,
fieldbus bootstrap deadlocks, E-stop fail-safe states), run the
[red-team review](red-team-review.md) and `tools/red_team_audit.py`.

## STEP round-trip
```python
back = Part.read(step_path)
assert back.Solids and abs(back.Volume - solid.Volume) < 1e-3
```

## Mass/volume sanity
Compare `solid.Volume` to a hand estimate (plate: L×W×T minus holes). A 10%
surprise means a cutter missed or doubled.

## Section audit
`solid.slice(Vector(0,0,1), z)` at plate mid-thickness → count wires and their
lengths; e.g. two ~308 mm wires = two silhouette cutouts present.

## Positive-control clash self-test (run before any `0.0 mm^3` sweep)
A clash sweep that swallows an OCC exception, receives an empty shape, or
compares the wrong objects prints `0.0` and looks like a pass. Feed the same
clash function one deliberate overlap first and refuse to report if it misses.
```python
def clash_mm3(a, b):
    if not a.BoundBox.intersect(b.BoundBox): return 0.0
    return a.common(b).Volume

probe = parts["punch"].copy(); probe.translate(Vector(0, 0, -0.5))  # push 0.5 mm into the die
control = clash_mm3(probe, parts["die"])
assert control > 0, "positive control reported %.3f: clash sweep is not trustworthy" % control
print("positive control %.3f mm^3 (expect > 0)" % control)
```
Use real parts from the assembly under test, not two scratch boxes, so a broken
shape lookup or a stale document fails the control too. Run it in every sweep
below.

## Multi-state lifecycle sweep matrix
A parked `0.0 mm^3` is one row of the matrix. Pose every moving or wearing part
through each state its life puts it in and clash every relevant pair:
```python
def posed(shape, dx=0, dy=0, dz=0, rz=0, axis_at=None):
    s = shape.copy()
    if rz: s.rotate(axis_at or s.BoundBox.Center, Vector(0, 0, 1), rz)
    s.translate(Vector(dx, dy, dz)); return s

def frange(a, b, step):                      # inclusive of both ends
    return [a + i * step for i in range(int(round((b - a) / step)) + 1)]

t = math.tan(math.radians(taper_deg))
states  = [("feed %.2f" % x, {"strip_formed": dict(dx=x)}) for x in frange(0, pitch, pitch / 8)]
states += [("regrind %.2f" % g, {"insert": dict(dz=+g)})                # shim raises the insert
           for g in (0.0, regrind_max / 2, regrind_max)]                # new / mid / end of life
states += [("wedge %.1f" % s, {"wedge": dict(dx=s), "slide": dict(dz=-s * t)})
           for s in frange(0, wedge_travel, wedge_travel / 4)]          # draw-down along the taper
states += [("rot %+.0f %s" % (a, n), {n: dict(rz=a)})
           for n in unkeyed_tools for a in (-1.0, +1.0)]                # every non-keyed/symmetric tool
states += [("extract %.0f" % z, {"upper": dict(dz=z)}) for z in frange(0, lift, lift / 6)]
states += [("overtravel", {"ram": dict(dz=-overtravel)})]              # sensors, collars, stops

for name, moves in states:
    p = {n: posed(s, **moves.get(n, {})) for n, s in parts.items()}
    for a, b in pairs:
        v = clash_mm3(p[a], p[b])
        if v > 1e-6 and (a, b) not in intended_contacts:
            print("CLASH %-18s %s x %s %.3f mm^3" % (name, a, b, v))
```
- Feed the **formed** strip (embossed, bent, lanced), not the flat blank, and
  over a full pitch: the formed features are what hit lifters and guides.
- Regrind is shimmed back to shut height, so the insert shoulder rises into
  fixed clamps and gibs at the first tier. Check `0 / mid / end-of-life`.
- Print the whole matrix (state × pair) in the build log, not just failures,
  so a reviewer can see which states were actually run.

## Per-feature local support audit
A whole-plate bearing ratio averages a cantilevered aperture edge away. For
every functional aperture, including separately modeled buttons and bushings,
probe a narrow band under its bearing face against **each** supporting layer
(shim and backing), and report the worst angular sector:
```python
def local_support(aperture_wire, layer, z_top, band=1.5, depth=0.2, sectors=12):
    hole = Part.Face(aperture_wire)                  # outline at the bearing face
    ring = hole.makeOffset2D(band, join=0).cut(hole)
    ring.translate(Vector(0, 0, z_top - depth - ring.BoundBox.ZMin))
    probe = ring.extrude(Vector(0, 0, depth))        # thin band just under the face
    c, R = probe.BoundBox.Center, probe.BoundBox.DiagonalLength
    worst = 1.0
    for k in range(sectors):
        w = Part.makeCylinder(R, depth, Vector(c.x, c.y, probe.BoundBox.ZMin),
                              Vector(0, 0, 1), 360.0 / sectors)
        w.rotate(Vector(c.x, c.y, 0), Vector(0, 0, 1), k * 360.0 / sectors)
        seg = probe.common(w)
        if seg.Volume > 1e-9: worst = min(worst, seg.common(layer).Volume / seg.Volume)
    return probe.common(layer).Volume / probe.Volume, worst

layers = {"shim": (shim_solid, shim_top_z), "backing": (backing_solid, backing_top_z)}
for name, wire in apertures.items():
    for layer_name, (layer, z) in layers.items():
        mean, worst = local_support(wire, layer, z)
        print("%-14s %-8s mean %.2f worst-sector %.2f" % (name, layer_name, mean, worst))
```
Flag any worst sector below the project's floor (for example `0.9`). Also look
at transitions between layers: a backing cutout larger than the shim cutout
leaves a radial step that faces upstream into the load.

## Geometry-coupled sizing and CAD-derived BOM reconciliation
Size from the model, not from the catalog page you meant to use. Measure the
installed length from the posed solids, then compute forces from it:
```python
seat_open   = pocket_floor.distToShape(pad_face_open)[0]     # installed length, mm
seat_closed = pocket_floor.distToShape(pad_face_closed)[0]
free, rate  = spring["free_length_mm"], spring["rate_N_per_mm"]
preload     = rate * (free - seat_open)
exit_force  = rate * (free - seat_closed)
defl_pct    = 100.0 * (free - seat_closed) / free
assert seat_open < free, "spring is loose in its seat"
assert defl_pct <= spring["max_deflection_pct"], "over-deflected %.1f%%" % defl_pct
print("preload %.0f N  exit %.0f N  deflection %.1f%%" % (preload, exit_force, defl_pct))
```
Diff what was modeled against what will be bought, counting split parts by
their halves:
```python
from collections import Counter
modeled = Counter(o.BomKey for o in doc.Objects if hasattr(o, "BomKey") and o.Shape.Solids)
for key, qty in bom.items():
    want = qty * halves_per_unit.get(key, 1)                 # e.g. two-piece mounts
    if modeled[key] != want:
        print("BOM DRIFT %s: modeled %d, BOM %d x %d" % (key, modeled[key], qty, halves_per_unit.get(key, 1)))
```
Keep mass and cost breakdowns in two explicit columns: **modeled** (summed from
solids × density) and **residual allowance** (named items not in CAD). Assert
the residual keys and modeled keys are disjoint so nothing is counted twice.

## Modeled fastener reality checks
For every modeled screw (an axis, a nominal diameter `d`, a tip and a head seat):
```python
axis = Part.makeLine(tip, head_seat)
axis_dir = (head_seat - tip).normalize()
axis_solid = Part.makeCylinder(d / 2, axis.Length, tip, axis_dir)
engaged = axis.common(tapped_part).Length                  # length inside the tapped part
assert engaged >= 1.5 * d, "thread engagement %.1f < 1.5D" % engaged
gap = tip.distanceToPoint(hole_floor_center)               # blind holes only
assert gap >= blind_clearance, "screw bottoms out (%.1f mm)" % gap
others = [f for f in tapped_part.Faces if not any(f.isSame(h) for h in hole_faces)]
wall = Part.makeCylinder(d / 2, engaged, tip, axis_dir).distToShape(Part.Compound(others))[0]
socket = Part.makeCylinder(socket_od / 2, reach, head_top, axis_dir)   # out past the head
blocked = [n for n, s in parts.items() if clash_mm3(socket, s) > 0]
brittle = [n for n, s in parts.items() if materials[n] in BRITTLE and clash_mm3(axis_solid, s) > 0]
```
Print the engagement, bottom clearance, tap-wall thickness, any part the
straight socket cylinder hits, and any hole that lands in a brittle material
(tungsten carbide, ceramic, through-hardened inserts). A tapped hole in carbide
is a redesign, not a note.

## Where checks live
At the end of `main()` in the generator (always run) plus optional
`tools/verify_*.py` for slower checks (STEP round-trip on every part). Fail
loudly (`App.Console.PrintWarning`/`PrintError`), never silently.
