# OCC / FreeCAD workarounds we paid for

All of these came out of production generators (machine plates, wire guides,
coating jigs). Copy, don't rediscover.

## 1. Silhouette from a vendor STEP: slice, flatten, fuse
Slices at different Z produce disjoint stacked faces that won't fuse. Translate
every slice onto one plane first, fuse, keep outer wires only.
```python
def band_silhouette(shape, z0, z1, n=5):
    faces = []
    for i in range(n):
        z = z0 + (z1 - z0) * (i + 0.5) / n
        for sol in shape.Solids:
            for w in sol.slice(Vector(0, 0, 1), z):
                try:
                    f = Part.Face(w); f.translate(Vector(0, 0, z0 - z)); faces.append(f)
                except Exception: pass
    fused = faces[0]
    for f in faces[1:]: fused = fused.fuse(f)
    fused = fused.removeSplitter()
    outer = [Part.Face(f.OuterWire) for f in fused.Faces]     # fill holes
    fused = outer[0]
    for f in outer[1:]: fused = fused.fuse(f)
    return [Part.Face(f.OuterWire) for f in fused.removeSplitter().Faces]
```

## 2. `makeOffset2D` returns null / wrong / lazy OffsetCurve edges
Try join styles (2 then 0), validate `Area` grew, else fall back to a 3D
`makeOffsetShape` on an extrusion and re-slice; then rebuild edges as true
arcs/lines so STEP export doesn't mangle `OffsetCurve` wrappers.
```python
def to_analytic(face):
    edges = []
    for e in face.Edges:
        if type(e.Curve).__name__ in ("Line", "Circle"): edges.append(e); continue
        p0, pm, p1 = e.valueAt(e.FirstParameter), e.valueAt((e.FirstParameter+e.LastParameter)/2), e.valueAt(e.LastParameter)
        try: edges.append(Part.Arc(p0, pm, p1).toShape())
        except Exception: edges.append(Part.makeLine(p0, p1))
    return Part.Face(Part.Wire(Part.__sortEdges__(edges)))
```
For hairline steps left by fused slices: `smooth_face` — discretise the outer
wire (`Deflection=0.05`) and rebuild as one closed B-spline.

## 3. Slots: build the stadium as one wire
Fusing two cylinders + a box leaves a degenerate seam. Two lines + two arcs:
```python
def slot_cutter(p1, p2, dia, z0, h):
    r = dia/2; d = (p2 - p1); d.normalize(); n = Vector(-d.y, d.x, 0)
    a1, a2, a3, a4 = p1 + n*r, p2 + n*r, p2 - n*r, p1 - n*r
    face = Part.Face(Part.Wire([Part.makeLine(a1, a2), Part.Arc(a2, p2 + d*r, a3).toShape(),
                                Part.makeLine(a3, a4), Part.Arc(a4, p1 - d*r, a1).toShape()]))
    face.translate(Vector(0, 0, z0 - face.BoundBox.ZMin)); return face.extrude(Vector(0, 0, h))
```

## 4. Fuse all cutters, then cut once
Holes that graze a cutout leave razor slivers if cut one by one. Fuse the
cutters (`tool = tool.fuse(c)`), `removeSplitter()`, single `plate.cut(tool)`.
Detect grazing with `wire.distToShape(Part.Vertex(p))[0] < r + 0.3` and slot
the hole into the cutout instead (or change the hole size — tapped Ø5 instead
of Ø6.6 clearance solved it for us).

## 5. `removeSplitter` demotes to a shell
```python
def cleaned_solid(shape):
    c = shape.removeSplitter()
    if c.Solids: return max(c.Solids, key=lambda s: s.Volume)   # bare solid, not compound
    if not c.Shells: return shape
    try:
        s = Part.makeSolid(c.Shells[0]); return s if s.isValid() else shape
    except Exception: return shape
```

## 6. Multi-solid vendor STEP scrambled after placement
Each solid carries its own Placement. Compose:
`feat.Placement = pose.multiply(feat.Placement)` — never assign `pose` directly.

## 7. Fillets failing on cast/organic parts
Chain fillets fail on tangent/short edges. Fall back to a 45° chamfer wedge
(`chamfer_top_edge`) or soften with `soften_edges(az_max)` selecting by edge
direction; never let a failed fillet abort the whole build — try/except and
warn.

## 8. Threads
Model helical threads only behind a switch (`model_threads`); default off for
speed and validity. Plain pilot holes + a note ("tap M5") are what vendors want.

## 9. Left/right parts
Don't mirror (creates a second SKU). Design flip-symmetric about a midplane and
**rotate 180°** (`shape.rotate(Vector(0,0,0), Vector(0,0,1), 180)`); prove it
with a symmetry residual (see verification.md).

## 10. Group visibility in FreeCAD 1.x
Hiding a `DocumentObjectGroup` hides children. When isolating parts for a
render, set visibility on the leaves after the groups.

## 11. transformGeometry SHEARS booleaned shapes
`shape.transformGeometry(matrix)` on a fused/cut solid can shear it — the
tell is a bounding box √3× wider than expected. Use `Shape.translate()` /
`rotate()` instead, and bake nothing.

## 12. Feature placement after `obj.Shape = shape`
Assigning a shape whose internal Placement is set (e.g. after `translate()`)
MIRRORS that placement into `obj.Placement`. Overwriting it (`.Base = …`)
un-poses the part; composing (`pl.multiply(obj.Placement)`) doubles it.
Leave it untouched; apply layout offsets relatively: `obj.Placement.move(v)`.

## 13. Real timing-gear teeth (FCGear) you can drill
Create the feature, copy the Shape, delete the feature; all machining as Part
booleans on the copy — PartDesign pockets on gear features misbehave:
```python
from freecad.gears.commands import CreateTimingGear
gf = CreateTimingGear.create(); gf.type = "htd5"; gf.num_teeth = 44; gf.height = 16.5
doc.recompute(); gear = gf.Shape.copy(); doc.removeObject(gf.Name)
gear = gear.cut(bore).cut(holes)     # safe
```
Types: gt2 gt3 gt5 gt8 htd3 htd5 htd8.

## 14. `makeOffset2D` mitred corners (`join=2`) protrude past the offset
With `join=2` (intersection/mitre) a convex corner of interior angle `theta`
moves out by `offset / sin(theta/2)`, not `offset`: `1.414×` at 90°, `2×` at
60°, more at acute corners. An offset cutter for a pocket or relief can then
eat a narrow web the analytical `offset` said was safe. `join=0` (arc) keeps
every point exactly `offset` away. Say which one you mean, and measure the
ligament on the real section wires at every Z depth the cutter spans:
```python
off = face.makeOffset2D(d, join=0)            # 0 = arc: corners grow by exactly d
# off = face.makeOffset2D(d, join=2)          # 2 = mitre: 90 deg corner grows by 1.414*d
off = to_analytic(off)                        # (#2) before cutting and STEP export
for z in z_levels:                            # every depth the cutter reaches
    for w in cutter.slice(Vector(0, 0, 1), z):            # the offset cutter, as built
        for n in neighbour.slice(Vector(0, 0, 1), z):     # adjacent cutter or part outline
            web = w.distToShape(n)[0]
            assert web >= min_ligament, "web %.2f < %.2f at z=%.2f" % (web, min_ligament, z)
```
When #2's fallback switches join styles to get a valid result, rerun the
ligament check: the fallback can change the corner geometry.

## 15. `Shape.BoundBox` is padded; use `optimalBoundingBox(False)` for extremes
`Shape.BoundBox` is a fast enclosing box. It can use display tessellation, add
shape tolerance, and enclose the control points of curved or rotated surfaces,
so a rotated cylinder or B-spline can report extremes a few tenths of a mm (or
more) beyond the real surface. When you report a true physical extreme (ride
height, overall length, keep-out margin), use the exact box:
```python
bb = shape.optimalBoundingBox(False)          # useTriangulation=False: exact geometry
print("ZMax %.3f (BoundBox %.3f)" % (bb.ZMax, shape.BoundBox.ZMax))
```
Keep the fast `BoundBox` for pre-filters (#16), where overstating is safe. Keep
a deliberately conservative envelope (not the exact box) wherever hardware is
still unselected and its real extremes are unknown.

## 16. Fast exact pairwise clash sweep: `BoundBox` pre-filter + positive control
`N*(N-1)/2` B-Rep `common()` calls are slow on a real assembly. Reject pairs
whose axis-aligned boxes do not touch, then run the exact boolean on the rest.
Validate the inputs and the method, because a failed or empty shape reports `0`:
```python
def clash_sweep(solids, tol=1e-6):
    for n, s in solids.items():
        assert s.Solids and s.isValid() and s.Volume > 0, "bad solid %s" % n
    names, boxes = list(solids), {n: s.BoundBox for n, s in solids.items()}
    hits, exact = [], 0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if not boxes[a].intersect(boxes[b]): continue      # cannot overlap
            exact += 1
            v = solids[a].common(solids[b]).Volume             # let exceptions raise
            if v > tol: hits.append((a, b, v))
    return hits, exact

a = next(iter(solids))                                     # any real part
probe = dict(solids); probe["_control"] = solids[a].copy()
probe["_control"].translate(Vector(0.1, 0.1, 0.1))         # avoid coincident faces
assert any("_control" in (x, y) for x, y, _ in clash_sweep(probe)[0]), "positive control missed"
```
Never wrap `common()` in a `try/except` that returns `0.0`. Print how many
pairs went to the exact check, so a filter that rejects everything is visible.
