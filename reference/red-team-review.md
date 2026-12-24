# Red-team design review (no phantom motion, no placeholder release)

A generator that prints `interference: 0.000 mm^3`, `STEP round-trip: PASS`,
and saves clean renders proves only that the modeled solids do not overlap in
one parked pose. It does **not** prove the machine can power up, execute a real
physical cycle, contact the workpiece, change over SKUs, survive an E-stop, or
be wired and serviced.

Run an adversarial red-team review **before releasing any machine or multi-part
cell for fabrication, laser cutting, or hardware procurement**. Treat the
verdict as `HOLD` until every `P0` finding is resolved or formally gated behind
a scoped bench trial.

## How to run the review

Use **read-only reviewers** that did not author the current revision — ideally
two independent tracks running in parallel with fresh context:

1. **Track A — Mechanical, kinematic & DFM red-team:** traces one physical
   workpiece from arrival through every station and discharge, inspecting the
   actual saved solids (`FCStd`/STEP), config, and fabrication DXFs.
2. **Track B — Electrical, actuation, controls & safety red-team:** reconciles
   every required physical motion, sensor, and safety stop against the BOM,
   fieldbus topology, panel layout, power/air budgets, and failure modes.

Record the combined review in the consuming project at
`docs/design-review-rNNN.md` and link a visible `HOLD` banner at the top of the
project's CAD guide while any `P0` remains open.

## Cross-provider adversarial protocol

A reviewer from the same model family as the builder tends to share its blind
spots and to accept its framing. For release reviews, give the adversarial pass
to a **fresh reviewer from a different model family**, with the brief, the file
list and the builder's claims, but not the builder's conclusions. See
[multi-agent-cad-workflow.md](multi-agent-cad-workflow.md) for ownership and
handoff rules.

The reviewer:

1. Reopens the saved `FCStd` (and exported STEPs) **headlessly** and checks
   their SHA-256 against the hashes the builder reported. A mismatch ends the
   review: it is reviewing a different design.
2. Runs its own probes in a scratch directory (`/tmp` or equivalent), never in
   the project tree: positive-control clash, lifecycle sweep rows, local support
   bands, fastener engagement, recomputed sizing. It reports numbers.
3. Keeps a **corrections ledger**: every builder claim it checked, marked
   `confirmed`, `overstated` (risk or margin claimed larger than measured),
   `understated`, or `missed detail`, with the measured value beside the claim.
   Corrections cut both ways; an overstated risk is also a defect.
4. Issues one verdict:

| Verdict | Meaning |
|---|---|
| `GO` | No open `P0`; remaining `P1`/`P2` items are bounded and scheduled. Release for fabrication. |
| `CONDITIONAL_RFQ_HOLD_FAB` | Quotes may be requested; nothing is cut or ordered until the listed conditions close. |
| `REDESIGN` | A `P0` needs geometry or architecture change; do not request quotes on this revision. |

Save the ledger and verdict with the review in `docs/design-review-rNNN.md`.

## Classification rubric (anti-phantom-motion rule)

Classify every required degree of freedom (DOF) and subsystem explicitly:

| Classification | Meaning | Release gate |
|---|---|---|
| **REAL & ACTUATED** | Identifiable actuator, transmission, guide, mounting, end/position feedback, and wired electrical/pneumatic channel all match between CAD and BOM. | Eligible for prototype build |
| **PLACEHOLDER ENVELOPE** | Layout block or proposed part number exists, but transmission, guide, coupling, load path, or mounting hardware is incomplete. | Concept layout only; not buildable |
| **PHANTOM / MISSING ACTUATION** | Process requires a motion, clamp, lock, or sensing sweep that has **no implementing mechanism or actuator** in CAD or BOM (e.g., generator draws a finished bead or seated part without a mechanism to make it). | **P0 — automatic HOLD** |

Never count a `PLACEHOLDER ENVELOPE` or `PHANTOM` axis as working hardware in
an acceptance summary.

## Track A — Mechanical, kinematic & DFM checklist

1. **End-to-end workpiece trace & DOF matrix**
   - Trace the workpiece through every handoff and operation. Count every
     required translation, rotation, clamp/unclamp, dwell-lock, singulation,
     transfer, seating, withdrawal, and inspection sweep.
   - Check multi-station indexing phase math: if a part has `N` features and an
     indexer has `S` stations, verify whether `N / S` is an integer. A
     half-pitch shift means a feature aligned at station `k` arrives out of
     phase at station `k + 1`.
   - Confirm how parts are registered angularly and retained through
     acceleration, tool withdrawal, and transfer (holding an outer carrier does
     not automatically restrain loose or wet subcomponents).

2. **Desired contact vs. forbidden collision**
   - A static `0.0 mm^3` clash check passes even when a tool misses the
     workpiece in thin air. Write **positive engagement checks** (actual tool
     contact/overlap with the target feature, actual jaw contact on pickup
     flats, actual seating support on both source and destination fixtures).
   - Translate payloads to **both** handoff endpoints (e.g., dial nest onto
     conveyor pallet at the advertised common datum height) and verify zero
     collision AND positive bearing support at both ends.
   - Check tolerance stacks: fixture-to-part clearance must not exceed the
     mating feature clearance it depends on for blind alignment.

3. **One physical frame across all SKUs**
   - Compare fixed welded or machined datums across every generated SKU
     manifest. If a generator moves welded steel faces, columns, or mounting
     axes between SKUs, one fabricated frame cannot run both recipes.
   - Freeze welded steel interfaces and move SKU offsets into keyed removable
     adapters or calibrated axes.

4. **Fastener, tool-access & alignment audit**
   - Project a realistic socket/wrench cylinder behind every bolted foot and
     bracket to catch bolts intersecting structural cross-members, gussets, or
     blind cavities.
   - Audit locating pin pairs: two straight round pins at wide spacing create a
     binding risk. Verify that a configured round + relieved diamond pin pair
     is actually modeled, not ignored by the generator.
   - Confirm deck/plate machining drawings exist for every bolted foot and
     dowel (a drilled foot blank without matching deck holes is half a joint).

5. **Utility penetrations, routing & moving services**
   - Inspect deck, bulkhead, and enclosure DXFs for real cable/hose bulkhead
     cutouts (sized for ~40% fill, with power/signal separation and drip
     collars where process fluids exist).
   - Verify moving-axis cable chains, bend radii, and any rotary union / slip
     ring actually have routed media paths — never draw a solid cylinder
     labeled "rotary union" with no ports or hoses.
   - Verify every cable on a moving axis is flex-rated (10-million-cycle class)
     at the bend radius drawn, and that the clash sweep kept its fittings,
     switches and cables. A sweep of bare bodies passes, then a fitting hits the
     frame.

6. **Stiffness, wear, refill cadence & service access**
   - Run hand-calc deflection sanity checks on cantilevered arms, portals, and
     slender pushers under realistic working and jam loads (including column
     buckling on slender pushers against unlimited servo thrust).
   - Check consumable capacity (magazines, cartridges, reels) against target
     cycle time to catch unsustainable refill intervals or refills trapped
     behind interlocked guards.
   - Sweep full operator withdrawal paths (with handles, connectors, hoses, and
     doors installed), not just straight-up bounding boxes.

7. **Lifecycle sweeps, not one parked pose**
   - Require the sweep matrix from
     [verification.md](verification.md#multi-state-lifecycle-sweep-matrix):
     full-pitch feed of the formed workpiece, wear/regrind tiers
     `0 / mid / end-of-life`, adjuster/wedge travel along its taper, `±1°`
     anti-rotation on every non-keyed or symmetric tool, extraction withdrawal,
     and overtravel against sensors and collars.
   - Confirm the sweep ran a positive control; a `0.0 mm^3` without one is not
     evidence.

8. **Per-feature local bearing and backing transitions**
   - Check support in a narrow band under every aperture against each layer
     (shim, backing), by worst sector, not plate average.
   - Look for backing cutouts larger than the layer above, which leave edges
     cantilevered, and radial steps that face upstream into the load path.

9. **Modeled fasteners and lifting completeness**
   - Thread engagement `>= 1.5D`, blind-hole bottom clearance, tap-wall
     thickness, straight socket access, and no holes in brittle materials.
   - Lifting points for each lift that happens: upper half, lower half and the
     complete assembly separately, rated for that mass and centre of gravity.

10. **Real-STEP FEM and load path**
    - When loads govern, verify the FEM meshed the exported STEP, the boundary
      conditions match the real supports, and the load centroid moment was
      checked by hand. See [fem-verification.md](fem-verification.md).

11. **Geometry-coupled sizing**
    - Recompute spring preload, exit force and deflection % (and any other
      force budget) from the modeled seat dimensions. Flag any budget that used
      a part which does not physically fit its CAD seat, or BOM quantities that
      differ from the modeled solid count or mount halves.

12. **Manufacturing, print-support and assembly gates**
    - Run [dfm-checklist.md](dfm-checklist.md) for every process the design
      uses. Check the exported STEP and the sliced file, not the builder's log:
      solid count, flat ceilings off the bed in the print pose, fiber-filled
      layer height, load across layers, and walls left after reaming or
      countersinking.
    - Assemble it in order. Each part has to pass its entry with everything
      fitted before it in place, and nothing may be welded in at both ends.
    - Ask what moves each mechanism back, and what sets each locating face. A
      slack O-ring and a plain bent fold are not answers.
    - Compare every open order with the current export: revision, STEP hash,
      stock already owned and pack size.

## Track B — Electrical, actuation, controls & safety checklist

1. **Cold power-up & fieldbus bootstrap deadlock check**
   - Trace power-on from main disconnect closed with all software stopped.
   - Verify no contactor or power-enable relay coil is driven exclusively by a
     fieldbus I/O node that sits downstream of drives or devices whose control
     power depends on that same contactor.
   - Check fault recovery: watchdog trip, controller reboot, or branch-fuse
     blow must never strand the machine in an unrecoverable dark-bus state.
   - Check what every drive digital output does at power-up, before the
     controller writes to it. Factory mappings report Ready or Fault and will
     fire a valve wired to them; remap or mask them before connecting valves.

2. **Config-to-BOM actuator reconciliation**
   - Every `*_travel_mm`, `*_stroke_mm`, `*_angle_deg`, or station motion in
     mechanical config must map 1-to-1 to a real servo drive, stepper, or
     pneumatic valve (with end-of-travel proofs) in the electrical BOM — or be
     explicitly declared `fixed` / `manual`.
   - Every sensor or process instrument required by the station contract (force
     trace, pressure regulation, camera trigger, polarity/presence, double-part
     detection) must map to a real electrical channel (analog, load-cell
     bridge, digital trigger, or verified protocol) — never an unselected black
     box labeled "over LAN".

3. **Sensor physics & range sanity**
   - Check sensor physics across every SKU (working distance, field of view,
     multipole magnetic field decay `(r/R)^(p-1)` across bore sizes, minimum
     detectable force vs. drive torque resolution).

4. **Safety architecture & pneumatic fail-safe states**
   - Walk through E-stop, guard open, light-curtain trip, and sudden power loss
     at **every phase of the cycle** (including mid-index and mid-transfer):
     - Vertical pneumatic lifts must not drop into moving axes (use a rod lock,
       or pilot-operated check valves fed by a 5/3 exhaust-center valve; that
       valve on its own vents both ports and lets the load fall).
     - Grippers carrying parts must not release on air dump (use spring-closed
       or self-locking grippers on a separate hold zone or detented valves).
     - Monostable valves must not cause unexpected motion on safety reset.
     - Air loss and air return are separate cases from an E-stop. A
       spring-return valve throws its blade or clamp to the rest end; a
       double-solenoid valve holds its last position only while there is air.
     - Process energy (adhesive dispense, heaters, lasers) must be gated off in
       a stop.
   - Verify the safety relay or safety controller actually has the inputs,
     OSSD/muting support, timed SS1 outputs, force-guided feedback (EDM), and
     cross-zone handshakes required by the guarding and line interface.
   - Verify drive STO certification, pinout, fan-out current, and stopping
     distance/inertia before relying on STO as a safety function.

5. **Controller & safety ownership boundaries**
   - Verify no axis is owned by an external handling/conveyor controller while
     wired to the local cell's fieldbus and local E-stop relay (which can freeze
     tooling inside an active neighboring zone).

6. **Cabinet capacity, buildability, enclosure rating & thermal**
   - Re-check panel rail width, drive row width, breaker count, PE bank,
     Ethernet switch ports, 24 VDC load, and mains ampacity against the **post-
     audit actuator count**, not the under-counted concept count.
   - Verify an overcurrent device sits ahead of every power supply, and that
     each PE conductor is sized from that breaker, not from the load.
   - Verify terminal-to-duct wire-entry clearance (top/bottom entry terminals
     need real bend space, not `< 5 mm` gaps) and vendor convection clearances.
   - Verify the electrical cabinet is an actual tool-secured or interlocked
     enclosure (never expose mains behind tool-less fasteners or open fronts).
   - Estimate heat dissipation vs. enclosure cooling/ventilation, and verify
     power-loss recovery (DC-UPS, power-loss-protected storage, encoder
     batteries) when mid-cycle state must survive an outage.

7. **Metrology that the process can actually hit**
   - Check that every inspected tolerance is attainable given physical
     quantization (lamination or sheet thickness, stack counts, discrete shim
     steps). A `Ppk` target on a band narrower than one discrete step cannot be
     met by any process; widen it or measure a continuous quantity instead.

8. **Setup mode vs. lockout sequencing**
   - Separate reduced-speed setup/inch modes from lockout/tagout. Verify the
     procedure says which energy is isolated for each task (die change, clearing
     a jam, sensor adjustment) and that setup mode is never the protection for
     work that requires lockout under the governing regulation.

9. **High-speed thermal and cycle-rate limits**
   - At the target strokes per minute, check every gas spring, cylinder, valve
     and actuator against its catalog cycle-rate and thermal limits.
     Self-contained gas springs at high SPM overheat; use a linked or
     manifold system or a different return, and record the catalog limit used.

10. **Vendor release hygiene**
    - Run `tools/check_vendor_release.py` on every RFQ or order bundle before it
      leaves. Confirm internal pricing memos, competitor quotes and restricted
      catalogs are not in the bundle, including files that share its filename
      glob prefix. See
      [procurement-and-decisions.md](procurement-and-decisions.md).

## Automated pre-check tool

`tools/red_team_audit.py` runs deterministic checks against a machine's
red-team manifest (JSON or JSON-flow YAML) before or alongside human/agent
review:

```sh
python3 tools/red_team_audit.py path/to/machine-audit.json
```

It catches five recurring failure modes automatically:

1. **Unactuated / phantom motions:** any declared motion (`travel_mm`,
   `stroke_mm`, or process DOF) without a real actuator mapping (`drive`,
   `valve`, or explicit `manual`/`fixed` waiver) or with placeholder status.
2. **Power-up / fieldbus bootstrap deadlocks:** any contactor whose coil depends
   on a fieldbus node located downstream of a device powered by that same
   contactor.
3. **Multi-SKU fixed-datum drift:** any welded/structural datum that shifts
   beyond tolerance across SKU manifests.
4. **Unsafe gravity / gripper fail-safe states:** vertical axes without a
   brake/rod-lock/check-valve, or grippers that release on air dump.
5. **Single-point branch faults & release readiness:** fuses mixing safety/coil
   loads with field sensors, or any `P0` / placeholder axis present when
   checking `--release-gate`.

Six optional manifest sections extend the audit to tooling, sizing and
manufacturing evidence. A manifest that omits a section is not checked for it; a
section that is present is checked:

| Key | What it records | What the audit flags |
|---|---|---|
| `lifecycle_sweeps` | `sweeps` (each with `clash_mm3`, optional `passed`), `positive_control_clash_mm3`, `clash_tol_mm3` | `P0` for a sweep over tolerance or a positive control `<= 0`; `P1` when no positive control was reported |
| `bom_cad_reconciliation` | Rows of `item`, `bom_qty`, `cad_qty`, optional `bom_location` / `cad_location`, `safety_critical`, `waived` | `P0` for a location mismatch; quantity drift is `P1`, or `P0` when safety-critical |
| `geometry_coupled_sizing` | Per element: `free_length_mm`, `seat_closed_mm`, `working_stroke_mm`, `rate_n_per_mm`, `count`, `required_force_n`, optional `exit_travel_mm`, `max_deflection_pct` / `max_deflection_mm` | `P0` for no open preload, exit force below required, or over-deflection |
| `per_feature_support` | `min_local_support_pct`, `required_min_pct`, `failing_features`, `total_features`, optional `whole_area_avg_pct` | `P0` for any failing feature, and says when the whole-area average masked it |
| `fem_integrity` | `force_balance_err_pct`, load/reaction centroid errors, `load_path_modeled`, `source`, `lower_bound_support_checked`, `mesh_converged` | `P0` for force balance over `±0.1%`, a centroid error over `0.5 mm`, or an omitted load path; `P1` when the source is not `exported_step`, or the lower-bound support or mesh convergence check is missing |
| `dfm_manufacturing` | Print, assembly, sheet-metal, envelope, elastomer and order rows, listed below | `P0` or `P1` by row type |

`dfm_manufacturing` records the results of the
[DFM checklist](dfm-checklist.md). Each key takes one row or a list of rows, and
every row gets a `name`:

| Key | Fields | What the audit flags |
|---|---|---|
| `print_parts` | `supports_enabled`, `flat_ceiling_off_bed_mm2`, `solids_count`, `fiber_filled`, `z_layer_tension_or_bending`; `layer_height_mm` when fiber-filled; optional `max_unsupported_flat_mm2` (default `20`) | `P0` for more flat ceiling than the limit unless supports are confirmed on, for supports off with the ceiling never measured, for fiber-filled layers under `0.16 mm`, or for a solid count other than `1`; `P1` for load across the layers |
| `assembly_paths` | `entry_clearance_mm`, `trapped_between_welds` | `P0` for an entry clearance `<= 0`, or a part trapped between welds |
| `sheet_metal_datums` | `uses_unadjusted_bend_as_stop`, `required_tol_mm`, `bend_stack_mm` | `P0` when the tolerance is tighter than the bend stack |
| `envelope_checks` | `fitting_envelopes_discarded`, `moving_axis` | `P0` on a moving axis, `P1` otherwise |
| `elastomers` | `provides_return_force`, `free_id_mm`, `groove_od_mm` | `P0` when `free_id_mm >= groove_od_mm`, so nothing is stretched |
| `procurement_netting` | `netted_against_owned_stock` | `P1` when false |

```json
{"dfm_manufacturing": {
  "print_parts": [
    {"name": "idler bracket", "supports_enabled": true, "flat_ceiling_off_bed_mm2": 163.2,
     "max_unsupported_flat_mm2": 0, "fiber_filled": true, "layer_height_mm": 0.2,
     "solids_count": 1, "z_layer_tension_or_bending": false}],
  "assembly_paths": [
    {"name": "lift cylinder", "entry_clearance_mm": 0.6, "trapped_between_welds": false}]
}}
```

- Leave out a key that does not apply. In a row that is present, a missing field
  or one of the wrong type is a `P1`, and so is a misspelled key. A slicer's
  `"0"` is a string, not `false`.
- Use `max_unsupported_flat_mm2: 0` for an annular ledge. The `support_gate()`
  recipe in
  [verification.md](verification.md#overhang-audit-and-print-support-gate) fills
  this in.
- For SLS and MJF record `supports_enabled: true`: the powder holds the part up.

`tools/red_team_audit.py` and its tests are the source of truth for field names.

## Severity levels

- **P0 (Release blocker):** Phantom motion, power-up deadlock, workpiece miss
  or handoff clash, SKU-shifting welded steel, safety/E-stop drop hazard,
  contradictory ownership, or a part that cannot be made or assembled as drawn
  (unsupported ceiling, loose solid, trapped cylinder). Automatically sets
  review verdict to `HOLD`.
- **P1 (Major gap):** Fastener clash, missing deck/bulkhead cable cutouts,
  cabinet/power/I/O overflow, unbuildable wire-entry clearance, missing cooling
  or enclosure rating, unsustainable refill cadence, printed part loaded across
  its layers, order not netted against owned stock.
- **P2 (Detail hold):** Stale documentation, unverified vendor dimensions,
  missing cable/shield hardware, cosmetic or audit-script improvements.

## Shared-skill boundary

Keep project-specific review reports (`docs/design-review-rNNN.md`), machine
configs, and vendor selections inside the consuming project. Keep this playbook
and `tools/red_team_audit.py` generic and project-agnostic.
