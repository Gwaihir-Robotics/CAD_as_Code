# Real-STEP FEM verification & load-path integrity

Hand-calc beam models and idealized rectangular plates catch order-of-magnitude
sizing mistakes early, but they routinely miss compliance from bolt
counterbores, lightening pockets, clamp cutouts, missing intermediate spacers,
and eccentric loading. Before trusting any deflection or stress margin for
tooling, frames, or structural plates, verify the **actual exported STEP
solid** with strict load-balance, centroid, boundary-condition, and mesh-
convergence gates.

## Mesh the real exported STEP solid

Always mesh the **exact exported STEP solid** produced by the current
revision's generator manifest—including bolt counterbores, dowel holes,
pockets, key slots, and clamp cutouts.

- **Real STEP solid = verification source of truth.** Record the STEP file's
  SHA-256 and volume delta against `cad-manifest.json` in the FEM report so
  results cannot silently drift behind a newer CAD revision.
- **Idealized surrogate plate = fast sensitivity check only.** Use unperforated
  plates or beam formulas solely to explore thickness/span trade-offs or sanity-
  check solver order of magnitude. Never label a surrogate plate result as
  verified assembly deflection or stress.
- Verify the imported STEP stays a valid closed solid (`Solids` non-empty,
  volume within `0.1%` of the generator manifest) before meshing.

## Verify the CAD load path exists first

A solver happily produces clean numbers for a load path that does not physically
exist. Before running FEM, prove the **real CAD contact chain** connects the
applied load face through every intermediate layer to the support face:

1. Walk the structural stack from tool/workpiece contact to machine bolster or
   frame (for example: die insert → backing plate → spacer/parallel → shoe →
   bolster rails).
2. Confirm every intermediate layer is **present as a solid** in the assembly
   export—not hidden, omitted as a "future plate", or modeled as an empty
   air gap.
3. Measure face-to-face axial gap / contact area between each mating pair
   (`common` area or bounding-plane delta). Flag any unintended gap `> 0.05 mm`
   or floating spacer as a load-path `P0`.
4. **Never shortcut a missing layer** by applying the working force directly
   to the outer plate to "get a number": that models a structure that does not
   exist in CAD.

## Centroid-preserving nodal loads

A common silent bug in custom FEM scripts is applying `F_total / N_nodes` to
every mesh node inside a load or pad rectangle. Real STEP meshes are **denser
around holes, counterbores, fillets, and pockets**, so equal-per-node weighting
pulls the resultant force toward local mesh refinement and silently changes
the bending moment.

Use **area- or moment-consistent nodal weighting**:

- Integrate distributed pressure over the **surface triangles** intersecting the
  load patch (each triangle contributes `p * A_tri / 3` to its three vertices),
  or solve a moment-constrained nodal weight vector so the discrete load matches
  both total force and target `(cx, cy)` centroid.
- Apply the same audit to **reaction forces** at the supports to catch
  asymmetric fixtures or unintended partial lift-off.

Gate every solve on **both** equilibrium checks before reading displacement or
stress:

| Check | Formula | Hard gate |
|---|---|---|
| **Force balance** | `\|ΣF_reaction + ΣF_applied\| / \|ΣF_applied\|` | `<= 0.1%` |
| **Load centroid error (X, Y)** | `max(\|x_load - x_target\|, \|y_load - y_target\|)` | `<= 0.5 mm` |
| **Reaction centroid error (X, Y)** | `max(\|x_react - x_expected\|, \|y_react - y_expected\|)` | `<= 0.5 mm` |

```python
import numpy as np

def audit_nodal_load(coords, forces, target_F, target_xy,
                     rel_tol=1e-3, centroid_tol_mm=0.5):
    """Fail loudly if nodal load weighting shifts force magnitude or moment arm."""
    total = forces.sum(axis=0)
    f_err = np.linalg.norm(total - target_F) / max(np.linalg.norm(target_F), 1e-12)

    # Normal-component weighted centroid (adjust axis index for load direction)
    weights = forces[:, 2]
    w_sum = weights.sum()
    assert abs(w_sum) > 1e-12, "Zero net normal load"
    c_xy = (coords[:, :2] * weights[:, None]).sum(axis=0) / w_sum
    c_err = np.max(np.abs(c_xy - np.asarray(target_xy)))

    assert f_err <= rel_tol, f"Force balance error {f_err:.4%} exceeds {rel_tol:.2%}"
    assert c_err <= centroid_tol_mm, (
        f"Load centroid error {c_err:.3f} mm exceeds {centroid_tol_mm:.2f} mm "
        f"(got {c_xy.round(3)}, expected {np.asarray(target_xy).round(3)})"
    )
    return {"force_rel_err": float(f_err), "centroid_err_mm": float(c_err)}
```

If either gate fails, **reject the run**—never rescale displacement linearly
afterward to hide an off-centroid load.

## Three-bracket boundary conditions

Support stiffness in bolted tooling and machine assemblies is rarely ideal.
Never report a single fully clamped solve as "the deflection." Bracket every
load case with **three boundary conditions**:

| Bracket | Restraint definition | Role |
|---|---|---|
| **Lower-stiffness bound (conservative)** | Narrow pin/line or minimum rail-land support, rotations free | Worst-case deflection & bending stress; use for tool-clearance / snap-through checks |
| **Nominal support** | Actual bolster, parallel, or mounting-pad contact footprint with unilateral/realistic restraint | Expected service behavior; pair with measured datum tolerances |
| **Upper-stiffness bound (clamped)** | Full bolt-land or flange face fixed in translation/rotation | Optimistic ceiling; shows sensitivity to clamp preload and joint seating |

Report all three side-by-side (`min / nominal / max` deflection and span slope).
If the gap between the conservative and clamped brackets spans the design
limit (e.g., allowable strip-clearance deflection or bearing slope), treat the
clamp/support joint itself as a **critical design parameter** that must be
pinned by hardware or verified by test—not wished away by picking the stiffest
curve.

## Singularity separation & mesh convergence

Sharp re-entrant corners, line supports, and rigid load-patch edges produce
artificial stress spikes that climb unboundedly as mesh size shrinks. Report
stress in **three distinct buckets** so singularities never mask or fabricate
a failure:

1. **Global max von Mises:** raw peak across all elements/nodes (always
   disclosed, explicitly flagged when located on a sharp support/load edge).
2. **Interior peak:** max von Mises excluding elements within a documented
   distance (e.g., `>= 2×` local element size or outside an explicit boundary-
   mask radius) of load-application edges and support lines.
3. **Hole-edge / notch peak:** max von Mises around bolt holes, counterbores,
   and machined pockets, compared separately against local bearing/yield or
   fatigue allowables.

Convergence rule: run at least **two distinct mesh densities** (coarse and
refined, typically `1.5×–2.0×` finer characteristic element size in critical
regions) before calling any result converged:

- **Deflection:** delta between coarse and refined solves should settle within
  `<= 2–5%`.
- **Interior & hole-edge stress:** delta should settle cleanly (typically
  `<= 5–10%`).
- **Rising global peak with flat deflection and flat interior stress:** classic
  edge/corner singularity—report it in the global bucket and explain the local
  artifact rather than thickening the entire plate blindly.

## Machine-config coupling

Never hardcode machine constants inside FEM scripts. Pull every external
envelope and load parameter directly from versioned machine YAML configs:

- Moving mass (ram, upper shoe, slide, or carriage) and nominal press/drive
  force ratings.
- Bolster dimensions, T-slot or mounting-rail spans, throat/open-height limits,
  and bed deflection limits.
- Support-rail width / allowable bearing pressure and clamping pattern.
- Material elastic constants (`E`, `ν`, yield) referenced from a shared material
  table rather than scattered literals.

Record both the **machine config path + SHA-256** and the **design config /
STEP SHA-256** inside every FEM JSON summary. When a machine config changes
(for example, retargeting a die to a wider-bed press), re-running the FEM suite
automatically reflects the new span and bolster limits with zero code edits.

## Minimum FEM summary table

Include a compact table like this in every verification note or HTML explorer
tab:

| Case | Mesh (coarse → fine) | Load balance | Centroid err (X, Y) | Defl. (cons / nom / clamp) | VM global (singular?) | VM interior | VM hole-edge | Verdict |
|---|---|---|---|---|---|---|---|---|
| `<case_id>` | `<h1 → h2>` mm | `0.02%` | `0.18, 0.11 mm` | `0.084 / 0.051 / 0.029 mm` | `248 MPa (support edge)` | `92 MPa` | `141 MPa` | `PASS` |

## Shared-skill boundary

Keep solver input files, machine YAMLs, exported STEPs, and project FEM reports
inside the consuming project. Keep this verification protocol generic and
reusable across tooling, frames, fixtures, and structural assemblies.
