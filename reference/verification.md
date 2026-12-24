# Verification patterns

Print numbers. A generator that ends with `residual 0.000` is trustworthy; one
that ends with "done" is not.

## Stop the job when a check fails
`freecadcmd` exits `0` after an uncaught exception or a failed `assert`
(measured on 1.1.3), so `freecadcmd prep.FCMacro && slice` goes on to slice a
part that just failed. End every macro with `run()`, so that any failed check
below prints its reason and exits `1`:
```python
def refuse(name, reason):
    print("RESULT FAIL %s: %s" % (name, reason)); sys.stdout.flush()
    if App.GuiUp: raise RuntimeError(reason)       # in the GUI, sys.exit would close FreeCAD
    sys.exit(1)

def run(main, name):                               # last line of the macro: run(main, "bracket")
    try: main()
    except Exception as e: traceback.print_exc(); refuse(name, repr(e))
```
Call `refuse()` directly where a check guards a print, an export or an order, so
the log says in words why it stopped.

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

## One fabricated part is exactly one solid
`if shape.Solids:` and `len(shape.Solids) >= 1` both pass a bracket whose boss
missed it by 0.01 mm. The slicer then prints a loose piece, and the vendor
quotes two parts.
```python
def one_solid(name, shape):
    vols = [round(s.Volume, 1) for s in shape.Solids]
    print("%-20s solids %d  valid %s" % (name, len(vols), shape.isValid()))
    if len(vols) != 1 or not shape.isValid():
        refuse(name, "expected 1 valid solid, got volumes %s mm^3" % vols)
    return shape.Solids[0]
```
Call it on the raw boolean result, **before** `cleaned_solid()`
([occ-workarounds.md](occ-workarounds.md) #5). That helper keeps the largest
solid and drops the loose one without saying so.

## STEP round-trip
```python
back = one_solid(name, Part.read(step_path))
assert abs(back.Volume - solid.Volume) < 1e-3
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

## Overhang audit and print-support gate
Every print-prep script runs this on the shape **as posed for the printer**, and
refuses `enable_support=0` over a flat ceiling:
```python
def overhang_audit(shape, limit_deg=45.0, flat_deg=10.0, bed_tol=0.05):
    """Downward areas in the print pose, mm^2. Flat ceiling = within flat_deg of horizontal."""
    mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.03, AngularDeflection=0.15, Relative=False)
    over, flat = (-math.cos(math.radians(a)) for a in (limit_deg, flat_deg))
    bed_z = mesh.BoundBox.ZMin + bed_tol
    out = dict(bed_contact_mm2=0.0, overhang_off_bed_mm2=0.0, flat_ceiling_off_bed_mm2=0.0)
    for f in mesh.Facets:
        if f.Normal.z > over: continue                           # faces up, or steep enough to print
        if max(p[2] for p in f.Points) <= bed_z: out["bed_contact_mm2"] += f.Area; continue
        out["overhang_off_bed_mm2"] += f.Area
        if f.Normal.z < flat: out["flat_ceiling_off_bed_mm2"] += f.Area
    out["annular_ledges"] = sum(1 for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane"
        and len(f.Wires) > 1 and f.normalAt(0, 0).z < flat and f.BoundBox.ZMin > bed_z)
    return out

def support_gate(name, shape, enable_support, max_flat_mm2=20.0):
    audit = overhang_audit(shape)
    supports = str(enable_support) in ("1", "True")              # slicers store "0", and bool("0") is True
    limit = 0.0 if audit["annular_ledges"] else max_flat_mm2     # a ring has no two ends to bridge between
    flat = audit["flat_ceiling_off_bed_mm2"]
    print("%-20s flat ceiling %.1f mm^2 (limit %.1f)  supports %s" % (name, flat, limit, supports))
    if not supports and flat > limit:
        refuse(name, "enable_support=0 with %.1f mm^2 of flat ceiling off the bed" % flat)
    return dict(audit, name=name, supports_enabled=supports, max_unsupported_flat_mm2=limit)
```
- The returned dict is a `print_parts` row for the
  [audit manifest](red-team-review.md#automated-pre-check-tool). Add
  `solids_count`, `fiber_filled`, `layer_height_mm` and
  `z_layer_tension_or_bending`.
- A facet is bed contact only when all three corners touch the bed. Testing one
  corner hides a shallow ramp that starts on the bed.
- The crown of a horizontal bore counts as ceiling. Support it, give it a
  teardrop, or raise the limit for that part once a print has proved it.
- A staging script without FreeCAD reads the row from the print manifest, and
  refuses to stage a part that has none.

## Insertion path (can it be assembled?)
Zero interference in the finished pose does not mean the part can get there.
Test each bearing, spring, cylinder and insert against what is already
permanent when it goes in: welded shelves count, bolted caps do not.
```python
def passage_id(fixed, seat, out_dir, reach, hi):
    """Largest straight pin that travels between the seat and the outside, mm."""
    lo = 0.0
    while hi - lo > 0.002:
        mid = (lo + hi) / 2
        pin = Part.makeCylinder(mid / 2, reach, seat, out_dir)
        lo, hi = (lo, mid) if clash_mm3(pin, fixed) > 1e-6 else (mid, hi)
    return lo

def blocked_at(part, fixed, out_dir, travel, step):
    """Back the installed part out. First blocked distance in mm, or None if it comes free."""
    for s in frange(0, travel, step):
        p = part.copy(); p.translate(Vector(out_dir) * s)
        if clash_mm3(p, fixed) > 1e-3: return s
    return None

entry = passage_id(housing, seat, out_dir, reach, hi=2 * inserted_od) - inserted_od
trapped = all(blocked_at(cylinder, welded, d, travel, step) is not None for d in open_dirs)
print("entry clearance %.2f mm  trapped between welds %s" % (entry, trapped))
if entry <= 0 or trapped: refuse(name, "cannot be assembled")
```
- Keep `step` below the thinnest flange on the part plus the thinnest lip it
  passes, or the sweep steps over the clash.
- For a press fit, start the pin just above the seat. The seat is meant to
  interfere; the way in is not.
- Blocked in every direction means one welded end has to become a bolted one.
- Record both values as an `assembly_paths` row.

## Secondary-op holes, countersink walls and elastomer stretch
A laser blank leaves out what the laser cannot cut. Each missing hole has to
come back as a listed operation, and a countersink must keep metal around it:
```python
def holes(shape):                                                # same key as the expected-hole audit
    return {(round(f.Surface.Center.x, 1), round(f.Surface.Center.y, 1), round(2 * f.Surface.Radius, 1))
            for f in shape.Faces if f.Surface.TypeId == "Part::GeomCylinder"}

missing = holes(finished) - holes(blank) - {(op["x"], op["y"], op["drill_dia"]) for op in secondary_ops}
if missing: refuse(name, "no laser hole and no listed op for %s" % sorted(missing))

face = max((f for f in blank.Faces if f.Surface.TypeId == "Part::GeomPlane"), key=lambda f: f.Area)
for op in (o for o in secondary_ops if o.get("csk_dia")):        # blank lies flat in XY
    p = Vector(op["x"], op["y"], face.CenterOfMass.z)
    cuts = [w for w in face.Wires if w.isSame(face.OuterWire) or (w.CenterOfMass - p).Length > 0.1]
    wall = Part.Vertex(p).distToShape(Part.Compound(cuts))[0] - op["csk_dia"] / 2
    print("csk D%.1f at (%.1f,%.1f) edge wall %.2f mm" % (op["csk_dia"], op["x"], op["y"], wall))
    if wall < 1.0: refuse(name, "countersink wall %.2f mm < 1.0" % wall)
```
An O-ring or band returns a mechanism only while it is stretched. Check it at
the smallest groove diameter in the stroke, where the pull is weakest, and at
the largest against the compound's stretch limit:
```python
rest, full = (100.0 * (d - free_id) / free_id for d in (groove_od_rest, groove_od_full))
print("O-ring stretch %.1f%% at rest, %.1f%% at full travel" % (rest, full))
if rest <= 0: refuse(name, "free ID %.1f is loose on the %.1f groove: no return force" % (free_id, groove_od_rest))
if full > max_stretch_pct: refuse(name, "over-stretched at %.1f%%" % full)
```

## Where checks live
At the end of `main()` in the generator (always run) plus optional
`tools/verify_*.py` for slower checks (STEP round-trip on every part). Print-prep
and staging scripts run the support gate before they write a slicer project.
Fail loudly (`App.Console.PrintWarning`/`PrintError`), never silently.
