# Diagnostic 6-view renders, comparison sheets & standalone HTML explorers

A single shaded isometric screenshot hides internal interference, floating
spacers, missing dowels, and misaligned cutting edges. Standardize every major
revision review on three visual artifacts: an **in-memory 6-view diagnostic
render set**, **zero-overlap Matplotlib revision comparison sheets**, and an
**offline standalone HTML evolution explorer**.

Archive every image you inspect to make or verify a decision using
`tools/screenshot_archive.py` — see
[screenshot-archive.md](screenshot-archive.md).

## In-memory, non-mutating 6-view render macro

Generate six diagnostic views per revision from a single saved `FCStd`:

| View key | What it shows | Key macro rule |
|---|---|---|
| **`exploded`** | Axial/layer separation of functional stack | Translate copies in memory along the primary stack axis (e.g., `+Z`) with uniform tier spacing; expose seats, shims, and fasteners |
| **`xray`** | Internal hardware inside structural envelope | Hide or set structural plates to `~84%` transparency selectively so inserts, pins, springs, guides, and fasteners stay sharp |
| **`section_long`** | Longitudinal cross-section along feed/major axis | Slice in memory at the primary datum plane; check progression pitch, stack heights, and tool-to-die engagement |
| **`section_trans`** | Transverse cross-section through critical station | Slice perpendicular to feed across worst-case holes, cams, or clamp rails; check clearance and wall thickness |
| **`cutaway_iso`** | 3/4 isometric quadrant cutaway | Remove one near-side quadrant in memory to show depth, mating faces, counterbores, and pocket floors together |
| **`plan`** | Orthographic top-down plan | Check hole symmetry, edge margins, clamp reach, progression alignment, and envelope footprint |

Strict safety rules for the render macro:
- **Never mutate or overwrite the source `FCStd`.** Perform every explosion
  shift, transparency override, visibility toggle, and boolean cutaway
  strictly **in memory** (or on a temporary clone opened read-only and closed
  with `save=False`).
- **One GUI instance at a time on macOS.** Serialize `freecad` GUI render runs
  strictly sequentially (see
  [multi-agent-cad-workflow.md](multi-agent-cad-workflow.md)).
- Use a neutral, matte studio background and consistent camera framing per view
  across revisions so pixel comparisons stay directly aligned.

## Semantic high-contrast hardware palette

Use one fixed, project-wide color map across every render, cutaway, and
comparison sheet so reviewers immediately recognize part roles without guessing:

| Functional class | Semantic color | Suggested RGB / Hex | Notes |
|---|---|---|---|
| **Structural plates** (shoes, bolsters, frames) | Cool slate gray | `#6E7B8B` | Low saturation; ~`84%` transparent in `xray` mode |
| **Backing / sub-plates** | Steel blue-gray | `#4A657A` | Visually distinct from main shoe/frame plates |
| **Wear / carbide inserts** | Deep amber-gold | `#C98A1A` | High contrast against steel and strip |
| **Workpiece strip / part** | Bright copper / teal | `#1E8C93` | Never share a hue with steel plates |
| **Cutting tools / punches** | Crimson-red | `#C6362F` | Immediately exposes clearances and engagement |
| **Guides / cages / bushings** | Cobalt blue | `#2C6CC9` | Distinguishes guidance from structural steel |
| **Cam / actuators / gas springs** | Royal violet | `#7B4CB2` | Highlights motion hardware and dead lengths |
| **Shims / spacers** | Warm sand / cream | `#D8C39A` | Easy to spot missing or collapsed stack layers |
| **Dowels / locating pins** | Bright cyan | `#29B6D1` | Makes pin pairs and placement checks obvious |
| **Clamps / hold-downs** | Forest green | `#2E8B57` | Separates clamping hardware from fixed plates |
| **Wedges / gibs** | Olive-bronze | `#8A8D32` | Clear contrast next to cams and wear plates |
| **Fasteners (black-oxide)** | Charcoal / near-black | `#2B2F36` | Visible in `xray` and `exploded` against bright plates |
| **Lift rings / hoist points** | Safety orange | `#F26419` | Instant rigging & CG-access check |
| **Valves / sensors / switches** | Signal yellow | `#E5C100` | Flags field devices, air ports, and keep-outs |

Keep transparency overrides limited to occluding structural layers so small
cyan dowels, red punches, charcoal fasteners, and orange lift rings never fade
into ghost mode.

## Zero-overlap Matplotlib comparison sheets

When comparing revisions (`rNNN-1 → rNNN`) or design options, assemble clean
static PNG/PDF sheets with Matplotlib so reviewers can scan changes without
zooming into raw folders:

- **Autocrop whitespace first:** trim flat background margins around each
  rendered frame with a small uniform pad (e.g., `2–4%`) so every part fills
  its cell consistently.
- **Fixed aspect-ratio fit:** preserve original image aspect ratio inside each
  grid cell (`aspect="equal"` / letterbox padding). Never stretch or squash
  orthographic CAD views.
- **Grid layouts:** use `1×3` strips for single-view revision evolution (e.g.,
  `r001 | r002 | r003`) or `2×3` matrices for all six diagnostic views of one
  revision.
- **Dedicated callout strip under each image:** reserve an explicit footer band
  below every axes box for concise revision deltas, dimensions, and notes.
  **Never overlay callout text or leader boxes on top of geometry.**
- **Severity pills:** render compact pill badges in the callout strip header:
  - `OK` — green fill, white text (verified pass / resolved)
  - `WARN` — amber fill, dark text (open `P1`/`P2`, unverified catalog item)
  - `FAIL` — red fill, white text (open `P0`, load-path break, clash)
- **Shared footer legend:** place one horizontal footer bar across the bottom
  of the figure with color swatches for active hardware classes, units, config
  SHA prefixes, and generation timestamp.

Save comparison sheets at crisp review resolution (e.g., `180–240 DPI` PNG)
and archive inspected sheets:

```sh
python3 ~/.claude/skills/cad-as-code/tools/screenshot_archive.py put \
    renders/compare-r002-r003.png \
    --subject assembly-a --label compare-r002-r003 \
    --note "r003 adds missing backing plate and clears dowel clash"
```

## Offline standalone HTML evolution explorer

For multi-revision design reviews and stakeholder handoffs, bundle the image
set and audit tables into **one self-contained `.html` file** that opens
directly via `file://` with zero external dependencies:

- **Inline base64 JPEGs:** resize and encode rendered frames (balanced quality,
  typically `q=82–88`) directly inside the HTML data payload. Zero external
  CDNs, zero remote fonts, zero local HTTP server required.
- **Mode tabs:** one tab per diagnostic view (`Exploded`, `X-Ray`,
  `Longitudinal`, `Transverse`, `Cutaway Iso`, `Plan`).
- **Layout toggle:** switch instantaneously between `2-way diff` (previous vs.
  current revision) and `3-way` (baseline vs. previous vs. current).
- **Click-to-zoom spotlight modal:** clicking any image opens a full-viewport
  inspector with previous/next buttons **and** keyboard navigation
  (`ArrowLeft`, `ArrowRight`, `Escape`).
- **Toggleable callouts:** let reviewers flip per-image callout notes on/off
  when comparing raw silhouettes or zoomed geometry.
- **Structured bottom tabs** keeping visual claims tied to hard numbers:
  1. **`Scorecard`** — pass/fail gate summary per revision (geometry checks,
     red-team verdict, open `P0`/`P1`/`P2` counts, manifest SHAs).
  2. **`Fasteners & BOM Reconciliation`** — CAD instance counts vs. BOM/spec
     counts, missing/orphan hardware, thread engagement flags.
  3. **`FEM & Sizing Reality`** — three-bracket deflection table, load-balance
     & centroid error gates, singularity-separated von Mises, catalog limits
     (see [fem-verification.md](fem-verification.md)).
  4. **`Red-Team Backlog`** — open and closed adversarial findings with owner,
     severity, target revision, and closure evidence.

Keep generated HTML explorers under gitignored `output/` (or archive snapshots
separately if oversized) and commit only the reproducible generator script and
small curated review images as required by the repository policy.

## Archiving review visuals

Do not archive every intermediate frame. Archive the renders, comparison sheets,
and key captures you actually inspected to make a design decision or share in a
review:

```sh
T=~/.claude/skills/cad-as-code/tools/screenshot_archive.py
python3 $T put renders/r003-xray.png --subject die-a --label xray \
    --note "verified dowel/fastener clearance after backing-plate update"
```

See [screenshot-archive.md](screenshot-archive.md) for bucket layout, naming,
offline outbox flushing, and `gallery` generation.

## Shared-skill boundary

Keep project renders, HTML explorer outputs, palette overrides, and archive
uploads inside the consuming project. Keep this rendering, comparison-sheet, and
explorer pattern generic and reusable across CAD assemblies.
