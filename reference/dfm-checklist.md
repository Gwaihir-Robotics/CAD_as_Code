# DFM checklist — encode these as parameters/rules in the generator

This is a release gate. Each rule is a number or a yes/no that the generator,
print-prep script or order script can check, so a violation stops the job
before a printer or a vendor sees it. Read the sections for the processes a
part uses, plus [Mechanisms](#mechanisms-and-fastening) for anything that gets
assembled. Where a vendor's table or the project's own defaults are stricter,
they win.

| Stop the release when | Evidence |
|---|---|
| Supports are off over a flat ceiling or an annular ledge | `overhang_audit()` in the print pose |
| A fiber-filled print has layers under 0.16 mm | the sliced profile, with per-object overrides |
| A fabricated part is not exactly one solid | `len(shape.Solids) == 1`, before cleanup and on the STEP |
| A part cannot reach its seat, or is welded in at both ends | `passage_id()` and `blocked_at()` |
| A plain bent fold must hold a tolerance tighter than its stack | `required_tol_mm` against `bend_stack_mm` |
| An elastomer return is slack at rest | `free_id` against `groove_od` |
| A moving axis was swept without its fittings, switches or cables | the envelope list in the sweep log |

The check code is in [verification.md](verification.md). Record the results
under `dfm_manufacturing` in the audit manifest, and `tools/red_team_audit.py`
returns `HOLD` on any of these
([fields](red-team-review.md#automated-pre-check-tool)).

## 3D printing (FDM, fiber-filled, SLS/MJF, resin, metal)

### Supports and flat ceilings
- **Run the overhang audit in every print-prep and staging script**, in the
  print pose, and store `flat_ceiling_off_bed_mm2` with the print. The script
  refuses `enable_support = 0` above the limit (20 mm² by default). This covers
  FDM, resin and SLM; powder holds SLS and MJF parts up.
- Look first at mounting-tab undersides, bearing ledges, counterbore ceilings
  and spring floors. An annular ledge has a limit of 0: a ring has no two ends
  to bridge between, so the slicer lays chords across the bore and they pull in.
- Raise the limit for one part at a time, and only after that bridge has
  printed and measured well at the same settings.
- **Block supports only where removing them damages or traps material:** small
  threaded pilots, DIN 471/472 circlip grooves, vertical key pockets, and
  internal wire tunnels or windows. List each blocker by feature. A blocker
  anywhere else is a finding.

### Orientation, layers and load
- Print a precision bearing stop **face up** near the bed, so the bearing lands
  on solid layers. Never print it as the ceiling of an upside-down bore.
- Put bearing stops and both faces of a circlip groove on whole layers:
  `(z - first_layer) / layer_height` is an integer. At 0.20 mm layers a 1.1 mm
  groove comes out 1.0 or 1.2 mm.
- **Layers are the weak direction.** Keep static clamp preload, set-screw
  prying and cyclic bending from pulling them apart. Print brackets and lugs
  that carry bending or shear on their side, so the load runs in XY.
- Plastic threads and printed drive keys do not carry load. Clamp with
  through-bolts and a metal backing strip, or with heat-set inserts. Transmit
  torque and shear through steel dowels in reamed holes.

### Fiber-filled filament (PETG-CF, PA-CF, PA-GF)
- Hardened nozzle, 0.4 mm or larger. Dry filament.
- Layers of **0.16–0.20 mm, never 0.10 mm**. Fibers clog a thin layer, the wall
  under-extrudes, and internal chamfers and bores pull chords. Check per-object
  and variable-layer overrides, not only the profile.

### Support interfaces and multi-extruder printers

| Interface material | `top_z_distance` | `bottom_z_distance` | Top interface layers | `top_interface_spacing` |
|---|---|---|---|---|
| Non-bonding, from its own spool | 0 | slicer default | slicer default | 0 |
| Same or bonding material, breakaway | 0.24 mm | 0.24 mm | 3 | 0.5 mm |

- Each extruder reaches a different part of the bed. Store an X/Y keep-out per
  extruder, and refuse a plate that uses an extruder inside its keep-out.
- Never prescribe a support filament the target printer cannot load. Check what
  is loaded, then pick the row.

### Fit coupons
- Cut the coupon from the final parametric solid (`solid.common(box)`), never
  from a redrawn stand-in. Print it in the part's orientation with the same
  filament, nozzle, layer height, wall loops and infill. Change one and the
  coupon no longer describes the part.
- Never send a finish-machined clearance to FDM. A 0.005 mm slip-fit key is a
  ground-metal number. Printed parts get their own clearance parameter, set
  from the coupon.

### SLS, MJF and resin
- Give every enclosed cavity at least two opposite drain holes, Ø4 mm or
  larger. Powder and uncured resin stay inside otherwise.
- A part prototyped in MJF or resin that will later be cast follows the
  [casting](#casting-investment-sand-die-and-machining-afterwards) rules from
  the start.

### Metal (binder jet, SLM)
- **Binder jet:** the vendor scales for sinter shrinkage. Budget what is left
  on every locating datum: ±1.3 % of length, and never under ±0.3 mm. Two
  datums 60 mm apart can move ±0.8 mm. Locate on machined features, or make the
  mating part adjustable.
- **Leave reaming stock on precision bores**, then check the thinnest wall
  again at the reamed diameter.
- **Pin each order to a revision and the STEP's SHA-256.** Compare it with the
  current export before paying and again at receiving. If the model was
  regenerated after ordering, the vendor is making the old one.

## Casting (investment, sand, die) and machining afterwards
- **Draft** every face that runs along the pull direction. Start at 1° for
  investment, 2° for die and 3° for sand, with more on inside faces.
- **Root fillets R2–3 mm or larger.** A 90° inside corner is a stress riser and
  can tear as the metal cools. Where a fillet fails in CAD, use a 45° wedge.
- **Walls 2.5–3 mm or thicker, and uniform.** Blend thickness changes; avoid
  thin crescents from off-centre flats.
- **Smallest cast through-hole Ø5 mm.** Cast anything smaller solid, Ø4.5
  included, and drill it.
- **Keep cast and machined surfaces apart.** Rail seats, bores and datums are
  machined afterwards and listed separately. Export both solids, and name the
  cast faces the first setup locates on.
- **Machining stock +0.5–1.5 mm** on every machined face, still positive at the
  worst casting tolerance plus distortion. The casting has to enclose the part:
  `finished.cut(casting).Volume == 0`.
- **Cores:** hold each core at both ends, and leave an opening wide enough to
  clean it out.
- **Distortion:** long, thin and U-shaped sections move as they cool.
  Stress-relieve before machining, and check flatness on the first article
  before cutting a datum.

## Sheet metal (laser or waterjet, press brake, weldments)

### Flat pattern
- Use a stocked gauge (there is no 4.0 mm; 4.7 mm / .187" 5052 is).
- **Min hole Ø / slot width ≥ T** (laser cannot form a feature narrower than
  the plate is thick); the generator should report violations.
- Kerf taper 0.5–2° on thick plate — a cut edge is not square. Never use one
  as a bearing, flank, or press-fit surface.
- One part gets **round holes**, the mating part gets **slots** (adjustment
  lives in exactly one part).
- Quantity in the export filename (`Part_4.7mm-5052_x2.step`).

### Bends
- Inside radius `r >= T` (r = T works for ≤5 mm 5052; 6061-T6 cracks there and
  needs several times more); bend relief at ends.
- Hole-to-bend distance ≥ 2.5T + r; the generator should report violations.
- Material-outside bends: flange appended beyond the original edge; keep the
  flat pattern in mind (no round-into-corner features).
- **A plain bent fold is not a precision stop.** Plan for ±0.38 mm per bend and
  ±1° of angle: `bend_stack_mm = 0.38 * bends + height * tan(1°)`. A face 40 mm
  up one flange can sit 1.1 mm out. For anything tighter, add an adjustable
  stop, or machine the face after bending and welding.

### Weldments and tab-and-slot
- **Prove the assembly order, not only the finished weldment.** Never weld both
  ends of a pocket that holds a cylinder or actuator whose body plus rod is
  longer than the opening. Bolt one shelf or cap on.
- Tabs and slots set fit-up, not precision. Machine, shim or adjust locating
  faces after welding.

### Laser blanks and secondary operations
- A `LaserBlank` export leaves out what the laser cannot cut, such as small tap
  drills and countersinks. List each one as an operation with X, Y and
  diameter. Finished holes, minus blank holes, minus that list, must be empty.
- A countersink keeps ≥ 1.0 mm of metal between its major diameter and any
  edge or neighbouring cutout.

### Electronics enclosures
- **No self-tapping screws.** They drop metal swarf onto terminals and boards
  and short them. Use rivnuts set before the electronics go in, or machine
  screws with washers and nuts.

## CNC milling (3-axis, 5-axis)
- **Inside vertical corners `R >= tool_r`**, ideally 1.2× so the cutter keeps
  moving. Dogbone a corner that takes a square part.
- **Reach `L/D <= 4–5`.** A deeper pocket needs a step, a larger corner radius
  or an open side. Tilting on a 5-axis helps only if the holder clears.
- **Walls and ligaments ≥ 1.0 mm in aluminium, ≥ 0.8 mm in steel**, measured on
  the finished solid at the thinnest point: hole to edge, hole to pocket.
- **Fixture datums:** name the faces each setup locates and clamps on. Cut
  features that locate each other in one setup.
- **Thread engagement** ≥ 1.5D in steel, ≥ 2D in aluminium, and a brass insert
  ≥ 2D long in polymer.
- **Blind taps:** drill depth ≥ full thread + the tap's chamfer + 1 pitch, and
  the screw tip stays off the floor.
- **Thin necks and webs:** an offset load bends them. A load `e` off the centre
  of a rectangular section `t` thick raises the stress to `F/A * (1 + 6e/t)`,
  which is seven times the direct stress at `e = t`.

## CNC turning (lathe, Swiss)
- Design to bar stock: lip Ø just under the as-bar diameter (allow undersize
  tolerance), body one clean skim.
- Prefer one part number ×N over N part numbers ×1 (coupler shared across rod
  sizes; arms identical both ends).
- Aspect ratio: long thin rods are expensive; consider rails/carriages instead.
- **Turn concentric features in one setup.** Journals, bores and shoulders that
  must run true share one chucking, and one datum axis on the drawing.
- **A shaft needs a positive stop in both directions.** Plain bar stock does
  not replace a shouldered or grooved shaft unless spacer sleeves carry the
  thrust each way. A slip fit holds nothing axially.
- **DIN 471/472 grooves:** take groove diameter `d2`, width `m` and edge margin
  `n` from the table for that exact size. Model the ring with its lugs, and
  leave room for the pliers. Chamfer every edge a bearing or ring slides over.
- **Solid cross-pins in plastic and thin hubs.** A slotted spring pin keeps
  pushing outward until it wedges and splits the hub. Use a solid dowel in a
  reamed hole, and retain it.

## Gears / reduction stages
- **Never laser- or waterjet-cut involute teeth.** Tooth space at our modules
  (m≈0.7 → ~1.1 mm) is far below plate thickness — min-feature blocker, not a
  tolerance trade-off. Kerf taper also makes the flank conical: line contact
  becomes edge contact, and a profile tolerance never shows it.
- **No quench-and-tempered abrasion plate (AR400/AR500) on a load-bearing
  flank.** The laser HAZ leaves untempered martensite exactly where the
  Hertzian contact is. Use 4140 PHT or 4130-then-nitride for flat gear stock.
- **Buy the precision, make the flat parts.** Purchased: bearings, dowel and
  needle pins, and the gearset itself (a 9:1 in 81 mm is a commodity).
  Fabricated flat: carriers, output flanges, spacers, housing rings.
- **Locate on reamed/bored holes, never on a cut contour.** One drill-ream or
  bore op per flat part, datumed off a generously-toleranced cut edge.
- Budget ±0.005" contour honestly: ≈±11% of a m=0.7 tooth, ≈ 26 arcmin
  output backlash, and planet load-sharing lost unless the sun or ring floats.
- **Cycloidal is the flat-stock-friendly architecture** — multi-mm lobes, load
  shared across many pins, ratio in one stage. Tune the mesh with ground dowel
  diameter (0.0002" steps), not by re-cutting; stack 2–3 thin discs and phase
  them rather than cutting one thick one.
- **Design flat parts fineblank-ready** (uniform thickness, no post-machining):
  that is the volume path, ±0.0005–0.002" for $8–40k of tooling.
- A vendor tolerance with no Cpk, FAI, or material cert means *we* own incoming
  inspection — a cost that scales linearly with volume.

Full worked analysis (numbers, process-vs-volume ladder, material table):
`actuators/motor-pipeline/docs/gearbox-manufacturing-scalability.md`.

## Mechanisms and fastening
- **One fabricated part is one solid:** `len(shape.Solids) == 1`, never `>= 1`.
- **Prove each part goes in and comes out:** `passage_id > inserted_od` along
  the real path, against everything fitted before it.
- **A floating coupler has to float.** Flat-head screws centre themselves in a
  plain bored bar and lock it. Use shoulder screws, or cap screws and washers,
  with more radial clearance than the misalignment and some end play.
- **Every return stroke has a named force:** a spring, a stretched elastomer or
  a second air port. Check it against friction at both ends of the stroke. An
  O-ring pulls only while `free_id < groove_od`, checked at the smallest groove
  diameter in the stroke.
- **Never drop envelopes from a clash sweep.** Fittings, flow controls,
  switches, connectors, circlip lugs and cables at their bend radius stay in.
  If the part is not chosen yet, sweep a conservative box.

## Pneumatics, wiring and safe states
- **Write down where each actuator goes** on E-stop, power loss, air loss, and
  when the air comes back. A spring-return valve throws a blade or clamp to its
  rest end at full force when power drops. A double-solenoid valve holds its
  last position only while there is air. A vertical load drops unless a rod
  lock, a pilot-operated check valve or, on an electric axis, a holding brake
  holds it.
- **Flex-rated cable on every moving axis** (10-million-cycle class), at its
  rated bend radius and clamped at both ends. Fixed-installation cable breaks
  inside its jacket.
- **Distrust drive outputs until they are set.** Servo drives ship with digital
  outputs mapped to Ready or Fault, so a valve wired to one can fire at
  power-up. Remap or mask them, save, power-cycle, and measure every output
  before connecting a valve.
- **Put an overcurrent device ahead of every power supply**, and size the PE
  conductor from that breaker (NEC Table 250.122 or the local equivalent), not
  from the load.

## Ordering
- **Net the BOM against what you own.**
  `buy = need + spares - owned - on order`, rounded up to the pack size. Put
  the stock count and its date on each line.

## Fixtures / interfaces
- One centreline height across all SKUs (`center_height`), derive the rest.
- Anti-rotation feature + single centre screw beats multiple tapped holes.
- Set-screw hubs on caps make stack length adjustable without new parts.
- Fit clearances explicit (`fit_clr`, `iface_fit`), never baked into a
  dimension.

## Interchangeability
- Left/right: flip-symmetric about a midplane, rotate 180°, prove residual 0.
- Universal side plate: add the mirrored flange rather than a second SKU.
