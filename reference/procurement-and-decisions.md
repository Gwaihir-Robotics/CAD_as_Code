# Decision logs, restricted commercial catalogs & vendor release hygiene

Engineering designs lose institutional memory quickly—and commercial data
leaks into vendor packages just as quickly when quotes, benchmarks, and RFQ
specs share folders or naming prefixes. Keep **why choices were made**, **what
costs or catalog limits exist**, and **what leaves the building** in three
cleanly separated systems with automated release gates.

## Append-only Engineering Decision Log

Maintain an append-only Architectural/Engineering Decision Log at:

```text
docs/decisions/DECISION_LOG.md
```

Use a structured table so every major geometry, tooling, material, or safety
decision records **both** the chosen path and why rejected options failed:

| Column | Content |
|---|---|
| **`ID`** | Monotonic identifier (`ADR-001`, `ADR-002`, ...) |
| **`Date`** | ISO date (`YYYY-MM-DD`) |
| **`Status`** | `PROPOSED` / `ACCEPTED` / `SUPERSEDED by ADR-NNN` / `HOLD` |
| **`Context`** | Constraint, failure mode, or trade-off triggering the decision |
| **`Options Considered`** | Chosen option **plus** rejected alternatives and why each failed |
| **`Decision`** | Concise imperative statement of the chosen design rule |
| **`Quantitative Basis`** | Measured numbers, FEM brackets, catalog ratings, or test deltas |
| **`Source Files`** | Relative paths to configs, macros, manifests, or review reports |
| **`Reversal / Verification Gate`** | Exact test, quote, or measurement that would confirm or overturn it |

Rules:
- **Append-only:** never delete or rewrite settled rows to hide a past error.
  When facts change, append a new ADR row and flip the old row's `Status` to
  `SUPERSEDED by ADR-NNN`.
- Capture **rejected alternatives** explicitly—otherwise future revisions and
  new agents repeatedly re-propose dead ends (e.g., an undersized actuator that
  exceeds shut height or a single-pin locator that binds).

## Restricted internal commercial catalog

Keep all pricing, vendor comparisons, OEM machine ledgers, patent notes, and
literature citations **physically separated** from vendor-facing RFQ documents:

```text
docs/commercial/
  CATALOG.md       # human-readable restricted index
  catalog.yaml     # machine-readable structured ledger
```

Mandatory structure:
- **Prominent restricted header banner** at the top of both files:
  ```markdown
  > **INTERNAL / RESTRICTED — NOT FOR EXTERNAL DISTRIBUTION.**
  > Do not attach, copy, or glob into any vendor RFQ, email, or export bundle.
  ```
- **Five structured sections:**
  1. **Vendor quotes & benchmarks** — supplier tiers, lead times, tooling/unit
     estimates, and quote status (keep raw PDFs/records archived separately).
  2. **Machine fleet OEM ledger** — press/cell capacities, bolster sizes, shut
     heights, SPM limits, control interfaces, and OEM manual references.
  3. **COTS components, SKUs & CAD portal status** — standard springs, cams,
     guides, sensors, fasteners, exact series codes, operating ceilings, and
     whether an authoritative vendor STEP is downloaded (`available` /
     `missing` / `placeholder`).
  4. **Patents & academic literature index** — patent numbers/status, key
     claims, freedom-to-operate notes, peer-reviewed forming/clearance papers,
     and extracted design thresholds.
  5. **Open commercial actions** — pending quotes, sample requests, NDA status,
     lead-time checks, and owner/target date.
- **Explicit provenance tags** on every commercial or numeric claim:
  - `quoted` — formal written vendor quotation with validity date
  - `benchmark` — historical or comparable industry reference point
  - `estimate` — internal engineering estimate awaiting market quote
  - `verified` — confirmed against primary OEM datasheet, STEP, or measurement
- **Strict filename-prefix isolation:** never place internal commercial notes
  in the same directory as vendor-facing RFQ docs, and never share revision
  prefixes such as `r004-*.md` between internal and external files. Glob-based
  packaging commands (`zip pkg.zip docs/rfq/r004-*.md`) routinely leak
  neighboring internal files when prefixes collide.

## Automated confidentiality gate

Run an automated pre-release scanner against **every** file destined for an
external recipient before zipping, attaching, or uploading:

```sh
python3 tools/check_vendor_release.py docs/rfq/r004/*.md docs/rfq/r004/*.step
```

Enforce these check categories in the scanner (exit non-zero on any hit):
- **Currency & pricing leaks:** currency symbols, decimal price patterns,
  cost/margin keywords adjacent to numbers, and budget ceilings.
- **Contact & identity leaks:** email addresses, phone numbers, internal chat
  handles, and author/employee names.
- **Local filesystem leaks:** absolute workstation paths, home directories, or
  `..` traversals exposing internal repo layouts.
- **Internal classification markers:** `INTERNAL`, `RESTRICTED`,
  `CONFIDENTIAL — DO NOT SEND`, `DO NOT SHARE`, or internal backlog tags.
- **Custom project blocklist:** configurable YAML/text list of internal codenames,
  competing vendor names, and non-public customer references.
- **Sibling colocation hazards:** fail if any scanned file shares a directory
  or filename prefix with a file inside `docs/commercial/` or marked restricted.

Treat a non-zero exit from `check_vendor_release.py` as a **hard release
stop**. Never bypass or strip findings manually without documenting an explicit
exception inside the project's decision log.

## Honest evidence tags in technical specs

Tag every quantitative specification inside vendor-facing and internal specs so
suppliers and reviewers immediately know what is locked vs. provisional:

| Tag | Meaning | Supplier action |
|---|---|---|
| **`[REQ]`** | Binding functional, interface, or safety requirement | Must meet; propose deviation formally |
| **`[CAD]`** | Directly measured from the saved, hashed solid/STEP | Verify consistency with attached STEP |
| **`[CALC]`** | Computed from stated physics, FEM, or tolerance model | Sanity-check assumptions during DFM |
| **`[OEM]`** | Sourced from published manufacturer catalog or datasheet | Confirm exact series/rating availability |
| **`[EST]`** | Nominal estimate pending measurement, test, or quote | **Do not freeze tooling** without confirmation |

Never rewrite an `[EST]` nominal number as `[CAD]` or verified geometry to make
a specification look more mature. Alongside evidence tags, keep three
contractual guardrails intact on every RFQ package:
- **Supplier design responsibility:** clearly distinguish build-to-print
  interfaces from supplier-engineered internals (e.g., proprietary spring
  sizing, carbide brazing, or die-protection layout).
- **NDA & IP / data ownership:** reference active confidentiality terms and
  state ownership of CAD, inspection data, and tooling modifications.
- **Hold-fabrication banner:** whenever any `P0` review finding or unverified
  `[EST]` critical interface remains open, place a prominent banner on page 1:
  `QUOTE / DFM REVIEW ONLY — HOLD FABRICATION UNTIL RELEASED`.

## Physical-quantization-aware metrology

Check whether any tolerance-controlled dimension is **physically quantized** in
discrete steps—for example, stamped sheet-stack lamination counts, ratchet
tooth pitches, indexed detent positions, or shim-pack increments.

Before writing statistical capability requirements (`Cpk` / `Ppk`) onto a spec:
1. Compute the minimum step quantum `q` (e.g., single lamination thickness,
   index pitch, or discrete shim step).
2. Compare total tolerance width `T = USL - LSL` against `q`:
   - If `T < 2 * q`, continuous `Cpk` / `Ppk` targets are mathematically
     unattainable inside a single step—rounding noise alone swings parts out
     of spec even with zero process drift.
   - Even when `T` spans several quanta, coarse discretization inflates
     apparent variation and breaks standard normal-distribution capability
     assumptions.
3. Replace impossible continuous limits with **physically honest acceptance
   criteria**: discrete count bounds (`N ± ΔN`) paired with an overall height
   window, variable-count target with trim/shim allowance, or attribute pass/
   fail gauging.

## Regulatory & safety ordering sanity

Write maintenance, die-setting, and troubleshooting sequences in **physically
executable energy order**. Do not confuse powered setup modes with full
lockout/tagout (`LOTO`):

| Energy state | Definition | Permitted tasks |
|---|---|---|
| **`POWERED-INCH`** | Controlled low-energy setup / inch mode with guarding/controls designed for positioning | Ram positioning to bottom dead center, slow alignment jogs, sensor teach — **no hands in pinch zone** |
| **`BLOCKED-GRAVITY`** | Mechanical safety blocks / die props installed and verified seated against gravity drop | Required support state before clearing upper tooling or accessing beneath suspended masses |
| **`ZERO-ENERGY-LOTO`** | All electrical, pneumatic, hydraulic, and stored kinetic/spring energy isolated, bled, locked, tagged, and **tried** | Hands-in-hazard work, insert swaps, fastener torqueing, wiring, and guarded-zone entry |

Ordering rule: **never write a sequence that locks out power before an action
that requires powered positioning** (e.g., commanding "apply LOTO, then jog the
slide to bottom dead center and install safety blocks"). Always verify the step
order executes cleanly from start to finish:

1. Position mechanism under `POWERED-INCH` (or controlled setup mode).
2. Install positive mechanical restraints (`BLOCKED-GRAVITY`) where suspended
   loads exist.
3. Isolate, bleed stored energy, apply `ZERO-ENERGY-LOTO`, and verify zero
   energy state.
4. Perform hands-in-hazard work.
5. Clear tools/personnel, remove LOTO, remove safety blocks in reverse order,
   and re-establish normal guarding before run mode.

## Shared-skill boundary

Keep project-specific ADR logs, commercial catalogs, vendor RFQs, release
blocklists, and local `check_vendor_release.py` policies inside the consuming
project. Keep this governance and release-hygiene playbook generic and
project-agnostic.
