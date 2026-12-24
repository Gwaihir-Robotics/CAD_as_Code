---
name: cad-as-code
description: Build and evolve CAD as version-controlled, parametric FreeCAD generator macros driven by config, run headless, verified by scripted checks, with regenerable outputs. Load whenever the user asks for a CAD part, fixture, jig, plate, bracket, arbor, or assembly; wants to change a dimension in an existing generator; asks about FreeCAD/OCC scripting; asks how to make CAD work with a coding agent; wants a DFM or 3D-print support check before printing or ordering; wants a mechanical/electrical red-team review to catch phantom motion or actuation gaps before fabrication; or wants simplified machine envelopes for factory layout, access clearances, or material-flow interfaces. Also load for config-driven SVG electrical/component visualizations of industrial machinery (PLC/control panels, drives, field I/O, utilities), not general electronics or PCB design. Use for wire harnesses, enclosure reflow, wire labels and illustrated wiring work instructions. Load before touching any *.FCMacro, output/ or generated/ folder.
license: MIT
---

# CAD as Code (a.k.a. CAD as Config)

You are not a CAD operator. You are the author of a **generator**: a headless
FreeCAD macro that reads **config** and writes **geometry**, plus the **checks**
that prove the geometry is right. Treat every request for "a part" as a request
for a program that produces that part.

The pattern is config-as-code borrowed from infrastructure (Kubernetes):

| Infra | CAD as Code |
|---|---|
| manifest (`deployment.yaml`) | config: YAML file, `PARAMS` dict, or FreeCAD `Params` spreadsheet |
| controller / reconciler | the generator macro (`*.FCMacro`) |
| live cluster state | `output/<family>/<SKU>/<rev>/` (FCStd, STEP, DXF, PNG) + `cad-manifest.json` — regenerable, never hand-edited |
| `kubectl apply` | `freecadcmd macros/Foo.FCMacro` |
| readiness probe | verification script: residuals, interference, symmetry, clash |
| CRD | the config keys a generator promises to consume |

## Opening an existing model

For requests such as "show me the assembly in FreeCAD" or "open the model",
open the existing `.FCStd` directly with the operating system's file launcher.
On macOS, use `open -a FreeCAD "/absolute/path/to/model.FCStd"`.
Use its saved view; do not invoke Computer Use, rebuild the model, or run the
modeling workflow just to display a file. Reserve Computer Use for requested UI
interaction that cannot be handled through FreeCAD's CLI or macros.

## The one rule you must say out loud

**You cannot model an airliner from a sentence.** If the request is a machine,
an assembly, or "a bracket for X" with no datums, do not start modelling.
Decompose first, and tell the user you're doing so:

1. Identify the parts. One generator per part family (plate, arbor family, jig).
2. Pin the **frame**: origin, +Z, which face is "front", units. Write it into
   the macro docstring.
3. Get **ground truth**: vendor STEPs, measured datums, an existing DXF. Measure
   them with code (`Shape.BoundBox`, `slice`, `Faces` with cylinder surfaces).
4. State the **acceptance check** for each part in one sentence. If you can't,
   the ask is still too big.

Only then write the generator.

## Workflow

### 0. Orient
- Look for an existing generator (`macros/*.FCMacro`, `*Generator*`) and its
  config before writing anything. Extend; don't fork.
- Read `reference/repo-layout.md` for the expected tree; create it if absent.
- Check project memory for measured datums and known OCC workarounds.

### 1. Config first
- Every dimension the user might change is a named parameter with a comment
  and unit. Group: `COMMON`, then per-part dicts, or a YAML file
  (see `reference/config-schema.md`).
- If a shared product config exists (e.g. a stator YAML), **read it**; if you
  need a new per-SKU knob, **add a namespaced key** to it (`side_guide.tip_gap`)
  with a comment naming the consumer, using an **idempotent** writer.
- Machine-level constraints become single numbers the generator derives from
  (e.g. `center_height` constant across SKUs).

### 2. Generator
- Headless-safe: works under `freecadcmd`; GUI-only calls guarded by
  `App.GuiUp`. See `reference/freecad-headless.md`.
- Build with `Part` primitives + booleans; slice vendor STEPs for profiles
  rather than describing them.
- Placement: compose (`pose.multiply(obj.Placement)`), never overwrite, for
  imported multi-solid parts.
- Save to `output/<family>/<SKU>/<rev>/`: FCStd **and** one STEP per part
  (`<id>-<part>.step`) **and** `cad-manifest.json` with the config sha and
  resolved params (`reference/output-convention.md`). Write `GuiDocument.xml`
  so headless saves open visible. Delete-and-recreate objects; `purgeTouched()`.
- Follow `reference/occ-workarounds.md` when booleans/offsets/STEP misbehave.
- Choose the process first and read its section of `reference/dfm-checklist.md`
  before setting walls, bends, threads or print orientation. Encode DFM as
  parameters/rules, not prose.

### 3. Verify — non-negotiable
Every generator ends by printing checks that a human can read as pass/fail
(see `reference/verification.md`):
- boolean residual (cutter ∩ result volume == 0.0),
- interference between mating parts (== 0 or == the intended seat volume),
- symmetry residual when a part is claimed L/R-interchangeable,
- expected-hole audit (cylindrical faces at expected XY/Ø),
- fixture/keep-out clash per SKU,
- exactly one solid per fabricated part, and again after the STEP round-trip,
- flat ceilings off the bed in the print pose, for every printed part,
- a clear insertion path for every part that goes inside another.
Print numbers, not adjectives. Do not claim success in prose you have not
measured. `freecadcmd` exits `0` even after a failed `assert`, so end each macro
with the `run()` wrapper from `reference/verification.md`, which exits `1`.

One parked pose is not a design. For tooling and mechanisms, also run (recipes
in `reference/verification.md`):
- **lifecycle sweeps**: workpiece feed, wear/regrind tiers, adjuster travel,
  `±1°` anti-rotation on non-keyed tools, extraction and overtravel. A parked
  `0.0 mm³` is one state of many,
- a **positive-control clash** (a deliberate overlap must report `> 0`) before
  trusting any global `0.0 mm³` sweep,
- **per-feature local support** under every aperture, never a whole-plate
  average,
- **geometry-coupled sizing**: spring preload and forces from the modeled seat
  dimensions, not from catalog assumptions,
- **CAD-derived BOM reconciliation**: modeled solid counts and mount halves
  against BOM quantities.

### 4. Iterate on pictures
Render (`render_views.FCMacro`-style GUI macro, or `saveImage`) and look.
Map the user's human feedback ("wrong axis", "leg should fold the other way")
onto parameters. Re-run, re-render, re-check.

**Archive what you looked at.** When you render or screenshot a model to view
or review it, send that picture to the shared screenshot archive:

    python3 <this skill>/tools/screenshot_archive.py put <image> \
        --subject <design or SKU> --label <view> --note "<why it was captured>"

One private bucket holds every project, foldered by project, year and month
and named by UTC timestamp, so a year can be reviewed project by project. Not
every frame goes up: the ones you inspected to make or check a decision, or
showed the user, do. It never blocks work: unconfigured it skips, and offline
it queues for `flush`. See
[reference/screenshot-archive.md](reference/screenshot-archive.md).

### Factory-layout exports (when relevant)
For machine placement, floor plans, service space or material-flow integration,
export a lightweight envelope alongside the detailed CAD. Read
[reference/envelope-exports.md](reference/envelope-exports.md): derive conservative
solids from verified geometry/config, keep equipment and clearance volumes
separate, preserve units/origin and flow datums, and label unselected interfaces.
This is an optional output mode for assemblies, not a requirement for every part.

### Industrial electrical visualization (when relevant)
For an industrial machine's PLC/control panel, drives, field I/O, power paths or
machine utilities, read
[reference/industrial-electrical-svg.md](reference/industrial-electrical-svg.md).
Generate a config-driven SVG component view with optional offline HTML layer
controls, using the project's component tags and electrical relationships.
Preserve existing schematics; keep selections and proprietary artifacts in the
project. This mode complements mechanical CAD and uses topology/SVG/browser
checks rather than FreeCAD solid checks. It does not cover general electronics
or PCB design.

### Wire harnesses and enclosure reflow
For point-to-point wiring, cable cores, terminal bridges, prototype-to-production
panel layout, cut lists, label batches and progressive inspection, use the
[wire harness module](reference/wire-harness.md). Run the work-instructions
compiler in harness mode. Keep project photos, terminal schedules and production
measurements in the consuming project. Use the fictional CNC example for sharing.

### Illustrated work instructions (when relevant)
For assembly, weldment fabrication or BOM-linked visual work packages, read
[reference/work-instructions.md](reference/work-instructions.md). Keep authored
process definitions in the consuming project; use the reusable schema/compiler
here. Pin exact source content, separate part numbers from installed instances,
preserve immutable instruction revisions and build records, and retain unknown
manufacturing requirements as release-blocking holds. CAD validity alone does
not release a fabrication procedure.

### DFM and print-support gate (before slicing, quoting or ordering)
A clean solid can still be impossible to print, bend, cast or put together.
Before a part reaches a slicer, a vendor or a cart, run the sections of
[reference/dfm-checklist.md](reference/dfm-checklist.md) for its process:
- **Printed:** every print-prep script measures `flat_ceiling_off_bed_mm2` in
  the print pose, and refuses `enable_support=0` over a flat ceiling or an
  annular ledge. Fiber-filled filament uses 0.16–0.20 mm layers, never 0.10 mm.
- **Cast, bent or machined:** check the limits for that process. A plain bent
  fold is never a sub-millimetre stop.
- **Assembled:** prove each part can reach its seat and come out again, and
  never weld a cylinder in at both ends.
- **Ordered:** net the BOM against owned stock and pack sizes, and pin the
  STEP's SHA-256 to the order.

Record the results under `dfm_manufacturing` in the audit manifest below.

### Red-team design review (before fabrication or procurement)
Static `0.0 mm³` interference and valid STEPs only prove parked boxes do not
overlap; they do not prove a machine can power up, touch the workpiece, change
over SKUs, or survive an E-stop. Before cutting metal or ordering drives/panels
for any multi-axis or multi-station assembly, read
[reference/red-team-review.md](reference/red-team-review.md) and run a
read-only two-track adversarial review (mechanical/kinematic + electrical/safety)
plus `python3 <this skill>/tools/red_team_audit.py <audit.json>`:
- Classify every required DOF as **REAL & ACTUATED**, **PLACEHOLDER ENVELOPE**,
  or **PHANTOM / MISSING ACTUATION** (`P0` → automatic `HOLD`).
- Verify positive tool-to-workpiece contact and payload handoff at both source
  and destination, not just forbidden collisions.
- Diff fixed welded/machined datums across all SKUs so generators never shift
  welded steel per SKU instead of using removable adapters.
- Check cold power-up / fieldbus bootstrap deadlocks, drive outputs at boot,
  sensor physics across SKUs, gravity/gripper rest states on E-stop and air
  loss, bolt-socket access, deck cable penetrations, flex-rated cables on
  moving axes, and post-audit cabinet capacity.
- Save the review in the consuming project (`docs/design-review-rNNN.md`) and
  put a `HOLD` banner in the CAD guide until every `P0` is closed.

### Real-STEP FEM verification (when loads matter)
When a part carries real load (press tooling, cantilevers, thin webs), mesh the
exported STEP, not a simplified stand-in, and check the load path and the
centroid moment against hand calculations. Read
[reference/fem-verification.md](reference/fem-verification.md).

### Visual comparison and evolution explorers (when relevant)
For diagnostic six-view renders, revision-to-revision comparisons, or a
standalone offline HTML explorer that steps through a design's evolution, read
[reference/visual-comparison-explorer.md](reference/visual-comparison-explorer.md).

### Multi-agent CAD work and cross-provider red-teaming
When several agents build, review or re-check one design, split ownership by
file, hand off saved `FCStd` and SHA-256 hashes rather than prose claims, and
put the adversarial review on a reviewer from a different model family. Read
[reference/multi-agent-cad-workflow.md](reference/multi-agent-cad-workflow.md).

### Procurement, decision logs and vendor release (before anything ships)
Keep a decision log, keep restricted commercial catalogs and internal pricing
apart from what a vendor receives, and gate every RFQ or order bundle through
`python3 <this skill>/tools/check_vendor_release.py`. Read
[reference/procurement-and-decisions.md](reference/procurement-and-decisions.md).

### 5. Commit and push — proactively, in logical slices
Do not wait for the user to remind you to commit or push finished work. Once
checks pass at the end of a milestone, wave, or self-contained change:
- **Split into logical commits** instead of one catch-all dump — separate
  (1) config/generator/macro changes, (2) verification scripts/tests,
  (3) curated `exports/` (vendor bundles, latest STEP per part, renders or
  animations), and (4) design reviews/ADRs/docs so each commit tells a clean
  story and is independently revertible.
- **Keep `output/` out of Git:** `output/` is gitignored (reproducible via
  manifest sha); only commit curated `exports/` and source. Never hand-edit
  either. Run `tools/check_vendor_release.py` before committing vendor bundles,
  check `git status` and file sizes so scratch artifacts or oversized files do
  not slip in, and never sweep unrelated pre-existing uncommitted work into
  the same commit without separating it cleanly.
- **Push immediately after committing** to the active branch's remote
  (`git push origin <branch>`), unless the user explicitly asked for local-only
  work or a read-only audit. Never force-push or rewrite shared history; use
  feature branches for project CAD changes (the PR is the config diff) and
  report the committed SHAs and pushed branch in your reply.
- Update memory with measured datums and any new workaround.

## Things that go wrong (recognise them fast)
- Keyhole/oval holes → a hole grazes a cutout edge; the generator slotted it to
  avoid a sliver. Change hole size/pattern or accept.
- Objects invisible / "recompute?" on open → missing `GuiDocument.xml`.
- STEP re-imports as a shell → `cleaned_solid`, `to_analytic`, single-plane
  slices.
- Rails / multi-solid imports scrambled → you overwrote per-solid Placement.
- FreeCAD shows old geometry after regen → close and reopen the FCStd.
- Config file grows duplicate headers → your append wasn't idempotent.
- Static `0.0 mm³` clash passes on a machine that cannot run → you checked only
  forbidden collisions, not positive contact, real actuation, power-up order,
  SKU-invariant steel, or E-stop fail-safe states; run the red-team review.
- Fixed clamps or gibs collide at the first regrind tier → the shim raised the
  insert into stationary clamps; sweep the wear tiers, not just new tooling.
- Whole-plate bearing ratio passes but aperture edges sit cantilevered → an
  oversized backing cutout; audit a narrow band around each aperture.
- A force or BOM budget passes on paper → it used assumed part dimensions that
  do not fit the CAD seat, or counts that drifted from the modeled solids and
  mount halves; derive both from the model.
- A narrow web is thinner than the minimum ligament → `makeOffset2D` with
  mitred joins (`join=2`) pushed sharp corners out; measure the section wires.
- A self-contained gas spring or unverified actuator is specified at high press
  SPM → check catalog thermal and cycle-rate limits.
- An internal pricing memo ships with the vendor RFQ → it shared the bundle's
  filename glob prefix; run `tools/check_vendor_release.py` on the bundle.
- A printed bearing ledge has strands across the bore → supports were off over
  an annular ceiling; gate `enable_support=0` on the overhang audit.
- Fiber-filled walls and chamfers come out starved → the fibers clog at 0.10 mm
  layers; use 0.16–0.20 mm layers and a hardened nozzle.
- A printed lug splits along its layers → clamp preload or bending pulled them
  apart; print it on its side, or carry the load in a through-bolt and metal.
- A boss comes out loose or missing → the check was `len(Solids) >= 1`, or
  `cleaned_solid()` dropped it; require exactly one solid before cleanup.
- A cylinder will not go into its finished weldment → both ends of the pocket
  were welded; bolt one on, and test the insertion path.
- A bent-fold stop sits a millimetre out → every bend adds ±0.38 mm and ±1°;
  use an adjustable stop or machine the face after welding.
- Jaws open but never close → nothing drives the return, or the O-ring is slack
  at rest (`free_id >= groove_od`).
- The clash sweep passes, then a fitting hits the frame → fittings, switches or
  cables were left out of the sweep.
- A valve fires at power-up → the drive output kept its factory Ready/Fault
  mapping; remap or mask it before connecting the valve.
- A check fails and the job carries on → `freecadcmd` exited `0` after the
  exception; end the macro with `run()` from `reference/verification.md`.
- An order arrives for parts already on the shelf → the BOM was not netted
  against owned stock and pack sizes.

## Bundled references
- `reference/repo-layout.md` — folder conventions
- `reference/industrial-electrical-svg.md` — industrial machine power/control topology, layered SVG reviews and verification
- `reference/red-team-review.md` — two-track adversarial review (phantom motion, power-up deadlocks, SKU drift, E-stop fail-safe states, manufacturing gates) + `tools/red_team_audit.py`
- `reference/envelope-exports.md` — lightweight machine/site STEP, layered floor-plan DXF, flow datums and containment checks
- `reference/output-convention.md` — output/<family>/<SKU>/<rev>/, cad-manifest.json, hybrid git policy
- `reference/config-schema.md` — YAML/PARAMS/spreadsheet conventions, idempotent writers
- `reference/freecad-headless.md` — freecadcmd, saving, visibility, STEP I/O, spreadsheets, rendering
- `reference/occ-workarounds.md` — battle-tested fixes for OCC/FreeCAD edge cases
- `reference/verification.md` — check patterns with code, incl. one-solid, print-support gate, insertion path, lifecycle sweeps, positive-control clash, per-feature support, BOM reconciliation
- `reference/fem-verification.md` — real-STEP FEM: meshing the exported solid, load paths, centroid-moment checks
- `reference/visual-comparison-explorer.md` — diagnostic six-view renders and standalone HTML evolution explorers
- `reference/multi-agent-cad-workflow.md` — file ownership, hash-pinned handoffs, cross-provider adversarial review
- `reference/procurement-and-decisions.md` — decision logs, restricted catalogs, vendor confidentiality gate + `tools/check_vendor_release.py`
- `reference/screenshot-archive.md` — one shared bucket for review screenshots: when to archive, naming, commands, settings
- `reference/dfm-checklist.md` — release gate per process: 3D printing, casting, sheet metal, milling, turning, gears, mechanisms, pneumatics and wiring, ordering
- `templates/` — generator skeleton, config example, verify macro, run script (run `templates/run.sh` to see a PASS)
- `examples/stator-jig/` — trimmed real example (stator YAML → arbor)
- `blog/cad-as-config.md` — the long-form write-up
