# Multi-agent CAD execution & cross-provider red-teaming

Running a complex mechanical assembly through a single linear coding session
conflates authoring, physics checking, commercial lookup, and visual sign-off—
and leaves the same model family grading its own homework. Split the work into
**file-disjoint parallel tracks**, scout hard catalog and prior-art limits
**before** freezing CAD architecture, respect macOS FreeCAD concurrency limits,
and finish every release candidate with a **cross-provider adversarial
red-team** that probes the saved solids from scratch.

See [red-team-review.md](red-team-review.md) for the mechanical and electrical
review checklists and [verification.md](verification.md) for deterministic
geometry checks.

## File-disjoint parallel tracks

Assign parallel agents strictly non-overlapping write scopes so concurrent runs
never clobber shared manifests, scripts, or docs:

| Track | Primary write scope | Mode | Responsibility |
|---|---|---|---|
| **CAD generators** | `macros/*.FCMacro`, `config/*.yaml`, `output/` | Read/write | Parametric solids, STEP/DXF exports, `cad-manifest.json`, deterministic geometry checks |
| **Physics, FEM & BOM** | `tools/`, `tests/`, `reports/fem/` | Read/write (pure Python) | Sizing math, STEP-meshed FEM checks, fastener/BOM reconciliation, unit tests — never edit `macros/` |
| **Vendor & decision docs** | `docs/rfq/`, `docs/decisions/`, `docs/commercial/` | Read/write | Spec packages, ADR entries, commercial catalog updates, confidentiality gating |
| **OEM, patent & literature scouts** | None (read-only) | Read-only | Catalog limits, actuator dead lengths, STEP availability, prior-art patents, peer-reviewed forming/clearance thresholds; return structured summaries only |

Rules for parallel dispatch:
- Every agent brief states the **exact files it owns**, the files it must treat
  as read-only, and its exit metric.
- Shared config files (e.g., a master assembly YAML) have **one** owner per wave;
  other tracks propose parameter diffs in their handback rather than editing
  the file concurrently.
- Pure-Python tracks never depend on uncommitted geometry edits mid-wave; pin
  them to the previous wave's manifest SHA.

## Pre-freeze commercial, patent & academic scouting

Spin up parallel read-only scouts **before freezing CAD architecture** (not
after plates are already detailed and meshed). Late discoveries force full
frame or shut-height re-layouts.

Scope each scout tightly:

- **Catalog operating limits:** continuous vs. intermittent ratings—for example,
  strokes-per-minute (SPM) thermal ceilings on nitrogen gas springs, duty-cycle
  deratings on cam drivers, or side-load limits on linear guides.
- **Real actuator dead lengths:** collapsed/extended lengths, mounting flange
  stack, stroke margins, and rod-end clearances compared directly against
  available shut height and platen space.
- **Standard-component STEP availability:** verify whether each COTS item has
  an authoritative vendor STEP download or only a dimensional PDF (flag missing
  CAD as a placeholder risk rather than inventing detailed geometry).
- **Prior-art mechanism patents:** survey active and expired patents covering
  the target cam, transfer, lifter, or feeding kinematics to spot freedom-to-
  operate issues and proven alternative linkages.
- **Peer-reviewed forming & clearance thresholds:** pull published ranges for
  die clearance vs. sheet thickness/temper, minimum bend radius, springback
  compensation, carbide/wear-plate grades, and galling limits so design rules
  rest on literature rather than guesses.

Feed verified scout findings into the engineering decision log and restricted
commercial catalog before starting Wave 2 geometry work; see
[procurement-and-decisions.md](procurement-and-decisions.md).

## Sequential wave discipline

Advance multi-track work in gated waves so downstream checks always inspect
frozen, hashed artifacts:

| Wave | Activities | Exit gate |
|---|---|---|
| **1. Engine & physics** | Pre-freeze read-only scouting, sizing hand-calcs, pure-Python engine updates, unit tests, architecture ADRs | Scouts reported; physics tests green; CAD datum & shut-height envelope frozen |
| **2. Variant build & audit** | Parallel headless CAD generation across variants/SKUs, manifest emission, deterministic geometry & hole audits, STEP-meshed FEM checks | All variants emit `cad-manifest.json` with SHA-256 hashes; checks pass or report explicit numeric deltas |
| **3. Cross-provider red-team** | Independent reviewer from a different model family reopens saved `FCStd`/STEP read-only, runs `/tmp` probes, reconciles claims | Structured verdict issued (`GO` / `CONDITIONAL_RFQ_HOLD_FAB` / `REDESIGN`); false builder claims documented |
| **4. Visuals & archive** | Single-instance GUI 6-view renders, comparison sheets, standalone HTML evolution explorer, `screenshot_archive.py` upload | Visuals inspected; review frames archived; explorer tabs match final metrics |
| **5. Commit & push** | Make logical commits by concern (config/generator source, tests/checks, curated `exports/`/visuals, and docs/reviews); run confidentiality gate if vendor files changed; push to the active branch's remote without waiting to be asked (unless local-only/read-only) | Clean `git status`, zero gitignored `output/` or scratch artifacts, branch pushed, and SHAs reported |

Do not start Wave 4 renders on geometry that failed Wave 3 `P0` checks unless
the render explicitly documents the defect for the red-team report.

## Cross-provider adversarial red-teaming

An author session inherits its own assumptions. For every major revision or
pre-RFQ freeze, commission a **read-only red-team reviewer from a different
model family** than the builder (for example, pairing distinct vendor models so
blind spots and phrasing bias do not correlate).

Reviewer protocol:

1. **Zero repo mutation:** do not edit, rebuild, or overwrite anything inside
   the project checkout. Run all inspection scripts and B-Rep probes in a
   throwaway `/tmp/redteam-<rev>-<id>/` directory.
2. **Hash verification first:** compute SHA-256 hashes of the saved `FCStd` and
   exported STEP files and compare them against `cad-manifest.json`. If a hash
   mismatches, stop and report a stale-artifact `P0`.
3. **Independent headless reopen:** open the saved `FCStd` directly with
   `freecadcmd` and inspect live shapes, bounding boxes, cylindrical faces,
   boolean intersections, positive contact gaps, and placement transforms—do
   not trust prose summaries or previously printed logs.
4. **Adversarial claim audit:** read the builder's summary and verify every
   quantitative claim (clearances, fastener counts, stroke margins, deflection,
   mass, contact area) against the actual files.
5. **Structured verdict & report:** emit one of three release verdicts:

| Verdict | Meaning | Allowed next action |
|---|---|---|
| **`GO`** | Zero open `P0` findings; remaining `P1`/`P2` items are bounded and scheduled. | Eligible for prototype fabrication or release |
| **`CONDITIONAL_RFQ_HOLD_FAB`** | Architecture is coherent enough for supplier quoting/DFM feedback, but open gaps prohibit cutting metal or ordering long-lead tooling. | Issue RFQ with explicit hold-fabrication banner; block PO/fab |
| **`REDESIGN`** | Fundamental kinematic, load-path, shut-height, safety, or SKU-invariance flaw invalidates the current layout. | Return to Wave 1; do not release RFQ or fab |

Required report structure:
- **Header & verified artifact hashes** (revision, reviewer model family,
  `FCStd`/STEP SHA-256 verification status).
- **Verdict** (`GO` / `CONDITIONAL_RFQ_HOLD_FAB` / `REDESIGN`) and one-paragraph
  rationale.
- **Severity-ranked findings (`P0` / `P1` / `P2`)** matching the rubric in
  [red-team-review.md](red-team-review.md), each with exact part name, measured
  value, expected limit, and minimal fix direction.
- **False / overstated builder claims** — a dedicated correction table listing
  every builder assertion that did not match the reopened geometry or physics
  (`Claim`, `Measured Reality`, `Correction`, `Severity`).
- **Throwaway probe inventory** — short summary of the `/tmp` scripts run and
  their printed numeric outputs.

## FreeCAD concurrency rule on macOS

Headless and GUI FreeCAD binaries have fundamentally different concurrency
safety on macOS:

- **Headless (`freecadcmd`) — parallel safe with isolation:** multiple
  `freecadcmd` processes may run in parallel **provided** each process writes
  to its own isolated output and scratch directory (for example,
  `/tmp/fc-<variant>-<pid>/` or a unique revision subfolder). Pass output paths
  explicitly and never share temporary STEP/BREP filenames, config lockfiles,
  or a single target `FCStd` between concurrent processes.
- **GUI (`freecad`) — strictly single-instance:** OpenGL context creation,
  window-server focus, and user-profile state collide when two GUI instances
  render at once, causing blank frames, corrupted viewports, or crashes.
  Always serialize GUI render jobs **one instance at a time** (e.g., via a
  single sequential macro queue or an explicit shell lock around `freecad`).

```sh
# Safe: parallel headless runs writing to isolated /tmp dirs
mkdir -p /tmp/fc-r002-varA /tmp/fc-r002-varB
freecadcmd -c "OUT='/tmp/fc-r002-varA'; exec(open('macros/build_a.FCMacro').read())" &
freecadcmd -c "OUT='/tmp/fc-r002-varB'; exec(open('macros/build_b.FCMacro').read())" &
wait

# Required: serialized GUI render runs (never background two GUI instances)
freecad macros/render_views.FCMacro /path/to/varA.FCStd
freecad macros/render_views.FCMacro /path/to/varB.FCStd
```

On headless-only verification steps, keep `App.GuiUp` guards active so probes
never accidentally trigger GUI initialization (see
[freecad-headless.md](freecad-headless.md)).

## Shared-skill boundary

Keep project-specific scout memos, red-team reports, manifest hashes, and
variant build scripts inside the consuming project. Keep this workflow pattern
generic and reusable across assemblies and tooling families.
