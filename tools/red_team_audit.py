#!/usr/bin/env python3
"""Deterministic red-team pre-check for CAD-as-Config machine designs.

Catches recurring design-review blockers before fabrication or procurement:
  1. Phantom or unactuated motions (config strokes/DOFs without real actuators)
  2. Cold power-up / fieldbus bootstrap deadlocks (contactor driven by downstream I/O)
  3. Unsafe gravity-axis, gripper, and process-energy fail-safe states on E-stop
  4. Multi-SKU fixed-datum drift (generators moving welded steel faces per SKU)
  5. Unspecified sensor/force interfaces and single-point fuse sharing
  6. Cabinet wire-entry, enclosure-access, and deck-penetration gaps
  7. Lifecycle clashes, BOM/CAD discrepancies, spring sizing, local support
     and finite element model integrity (optional tooling checks)
  8. Print supports and layers, assembly paths, bent-fold stops, discarded
     envelopes, elastomer returns and order netting (optional dfm_manufacturing)

Standard library only. Reads JSON or JSON-flow YAML (whole-line '#' comments).

Usage:
    python3 tools/red_team_audit.py path/to/audit.json
    python3 tools/red_team_audit.py path/to/audit.json --release-gate --json
"""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable

MOTION_KEY_SUFFIXES = ("_travel_mm", "_stroke_mm", "_angle_deg")
PLACEHOLDER_STATUSES = {"placeholder", "envelope", "allowance", "concept", "provisional", "unselected"}
SAFE_VERTICAL_ELECTRIC = {"holding_brake", "self_locking_screw", "counterbalanced"}
SAFE_VERTICAL_PNEUMATIC = {"rod_lock", "pilot_check_valve", "spring_retract_safe", "mechanical_latch"}
SAFE_GRIPPER_RETENTION = {"spring_closed", "self_locking", "separate_hold_zone", "detented_with_check"}
MAX_UNSUPPORTED_FLAT_MM2 = 20.0
MIN_FIBER_LAYER_MM = 0.16


def load_spec(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    cleaned = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    return json.loads(cleaned)


def _norm_vec(val: Any) -> list[float]:
    if isinstance(val, (int, float)):
        return [float(val)]
    if isinstance(val, list) and all(isinstance(v, (int, float)) for v in val):
        return [float(v) for v in val]
    raise TypeError(f"Expected numeric datum or list of numbers, got {type(val).__name__}")


def _extract_config_motion_keys(obj: Any, prefix: str = "") -> list[tuple[str, float]]:
    found: list[tuple[str, float]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else k
            if isinstance(v, (int, float)) and any(k.endswith(suf) for suf in MOTION_KEY_SUFFIXES):
                if abs(float(v)) > 0:
                    found.append((full, float(v)))
            else:
                found.extend(_extract_config_motion_keys(v, full))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_extract_config_motion_keys(item, f"{prefix}[{idx}]"))
    return found


AddFinding = Callable[[str, str, str, str], None]


def _audit_sizing(element: dict[str, Any], add: AddFinding) -> None:
    # Use decimal dimensions so subtraction at a catalog limit (e.g. 20 - 19.8)
    # cannot turn an exactly adequate force into a spurious shortfall.
    name = element["name"]
    free = Decimal(str(element["free_length_mm"]))
    if free <= 0:
        add("P0", "invalid_free_length", name, f"Free length must be positive (got {free} mm).")
        return
    seat = Decimal(str(element["seat_closed_mm"]))
    open_seat = seat + Decimal(str(element["working_stroke_mm"]))
    open_preload = free - open_seat
    closed_compression = free - seat
    exit_compression = closed_compression - Decimal(str(element.get("exit_travel_mm", 0)))
    total_rate = Decimal(str(element["count"])) * Decimal(str(element["rate_n_per_mm"]))
    exit_force = total_rate * max(exit_compression, 0)
    deflection_pct = 100 * closed_compression / free

    if open_preload <= 0:
        add("P0", "open_preload", name,
            f"Open preload is {open_preload:g} mm at a seat length of {open_seat:g} mm (must be positive).")
    required = Decimal(str(element["required_force_n"]))
    if exit_force < required:
        add("P0", "exit_force", name,
            f"Exit force is {exit_force:g} N (< {required:g} N required).")
    max_pct = element.get("max_deflection_pct")
    if max_pct is not None and deflection_pct > Decimal(str(max_pct)):
        add("P0", "closed_deflection_pct", name,
            f"Closed deflection is {deflection_pct:g}% (> {max_pct}% allowed).")
    max_mm = element.get("max_deflection_mm")
    if max_mm is not None and closed_compression > Decimal(str(max_mm)):
        add("P0", "closed_deflection_mm", name,
            f"Closed compression is {closed_compression:g} mm (> {max_mm} mm allowed).")


def _audit_tooling(spec: dict[str, Any], add: AddFinding) -> None:
    lifecycle = spec.get("lifecycle_sweeps", {})
    sweeps = lifecycle.get("sweeps", [])
    if sweeps:
        control = lifecycle.get("positive_control_clash_mm3")
        if control is None:
            add("P1", "missing_positive_control", "lifecycle_sweeps",
                "No positive-control clash reported. Verify that a deliberate overlap is detected.")
        elif control <= 0:
            add("P0", "failed_positive_control", "lifecycle_sweeps",
                f"Deliberate overlap measured {control:g} mm^3. Sweep results are unreliable.")
        tol = lifecycle.get("clash_tol_mm3", 0.001)
        entries = sweeps.items() if isinstance(sweeps, dict) else ((s["name"], s) for s in sweeps)
        for key, sweep in entries:
            clash = sweep["clash_mm3"]
            if clash > tol:
                reason = f"Clash {clash:g} mm^3 exceeds tolerance {tol:g} mm^3."
            elif sweep.get("passed") is False:
                reason = f"Sweep reported failure despite a clash of only {clash:g} mm^3."
            else:
                continue
            add("P0", "lifecycle_sweep_failed", sweep.get("name", key), reason)

    for row in spec.get("bom_cad_reconciliation", []):
        if row.get("waived") is True:
            continue
        bom, cad = row.get("bom_location"), row.get("cad_location")
        if bom is not None and cad is not None and bom != cad:
            add("P0", "bom_cad_location", row["item"], f"BOM location {bom!r} differs from CAD location {cad!r}.")
        if row["bom_qty"] != row["cad_qty"]:
            add("P0" if row.get("safety_critical") else "P1", "bom_cad_quantity", row["item"],
                f"BOM quantity {row['bom_qty']} differs from CAD quantity {row['cad_qty']}.")

    for element in spec.get("geometry_coupled_sizing", []):
        _audit_sizing(element, add)

    for support in spec.get("per_feature_support", []):
        minimum = support["min_local_support_pct"]
        required = support["required_min_pct"]
        failing = support["failing_features"]
        if failing > 0 or minimum < required:
            message = (f"{failing}/{support['total_features']} features reported failing. "
                       f"Minimum local support {minimum:g}% (required {required:g}%).")
            average = support.get("whole_area_avg_pct")
            if average is not None and average >= required:
                message += f" Whole-area average {average:g}% masked the local failure."
            add("P0", "per_feature_support", support["name"], message)

    models = spec.get("fem_integrity", [])
    if isinstance(models, dict):
        models = [models]
    for model in models:
        name = model["name"]
        balance = model["force_balance_err_pct"]
        if abs(balance) > 0.1:
            add("P0", "fem_force_balance", name, f"Force balance error {balance:g}% exceeds ±0.1%.")
        for kind in ("load", "reaction"):
            error = model.get(f"{kind}_centroid_err_mm")
            if error is not None and error > 0.5:
                add("P0", f"fem_{kind}_centroid", name, f"{kind.title()} centroid error {error:g} mm exceeds 0.5 mm.")
        if model.get("load_path_modeled") is False:
            add("P0", "fem_load_path", name, "Load path was omitted from the model.")
        if model.get("source") != "exported_step":
            add("P1", "fem_source", name, f"Expected exported_step geometry, got {model.get('source')!r}.")
        if model.get("lower_bound_support_checked") is False:
            add("P1", "fem_lower_bound_support", name, "Lower-bound support case was not checked.")
        if model.get("mesh_converged") is False:
            add("P1", "fem_mesh_convergence", name, "Mesh convergence was not demonstrated.")


class _Evidence:
    """One dfm_manufacturing row. Remembers every value it was asked for and could
    not read, so a misspelled field or a slicer's "0" cannot pass as a clean check."""

    def __init__(self, data: dict[str, Any], fallback_name: str) -> None:
        self.data = data
        self.name = str(data.get("name") or data.get("id") or fallback_name)
        self.unreadable: list[str] = []

    def flag(self, key: str) -> bool | None:
        value = self.data.get(key)
        if isinstance(value, bool):
            return value
        self.unreadable.append(key)
        return None

    def number(self, key: str, default: float | None = None) -> float | None:
        value = self.data.get(key, default)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return value
        self.unreadable.append(key)
        return default


def _check_print_part(row: _Evidence, add: AddFinding) -> None:
    supports = row.flag("supports_enabled")
    flat = row.number("flat_ceiling_off_bed_mm2")
    limit = row.number("max_unsupported_flat_mm2", MAX_UNSUPPORTED_FLAT_MM2)
    if supports is False and flat is None:
        add("P0", "print_flat_ceiling", row.name,
            "Supports are off and the flat ceiling off the bed was never measured; run the overhang audit.")
    elif supports is not True and flat is not None and flat > limit:
        add("P0", "print_flat_ceiling", row.name,
            f"Supports are {'off' if supports is False else 'not confirmed on'} with {flat:g} mm^2 "
            f"of flat ceiling off the bed (> {limit:g} mm^2 allowed).")
    if row.flag("fiber_filled"):
        layer = row.number("layer_height_mm")
        if layer is not None and layer < MIN_FIBER_LAYER_MM:
            add("P0", "print_fiber_layer_height", row.name,
                f"Fiber-filled layers of {layer:g} mm clog and under-extrude (need >= {MIN_FIBER_LAYER_MM:g} mm).")
    solids = row.number("solids_count")
    if solids is not None and solids != 1:
        add("P0", "print_solid_count", row.name, f"One fabricated part has {solids:g} solids (must be exactly 1).")
    if row.flag("z_layer_tension_or_bending"):
        add("P1", "print_layer_load", row.name,
            "Tension or bending pulls the printed layers apart; reorient the part or carry the load in metal.")


def _check_assembly_path(row: _Evidence, add: AddFinding) -> None:
    clearance = row.number("entry_clearance_mm")
    if clearance is not None and clearance <= 0:
        add("P0", "assembly_entry_clearance", row.name,
            f"Entry clearance is {clearance:g} mm (must be positive); the part cannot reach its seat.")
    if row.flag("trapped_between_welds"):
        add("P0", "assembly_trapped", row.name,
            "Part is trapped between welded ends; bolt one end so it can go in and come out.")


def _check_bend_datum(row: _Evidence, add: AddFinding) -> None:
    if row.flag("uses_unadjusted_bend_as_stop"):
        required, stack = row.number("required_tol_mm"), row.number("bend_stack_mm")
        if required is not None and stack is not None and required < stack:
            add("P0", "bend_used_as_stop", row.name,
                f"Unadjusted bend stacks to ±{stack:g} mm but must hold ±{required:g} mm; "
                "add an adjustable stop or machine the face after forming.")


def _check_envelope(row: _Evidence, add: AddFinding) -> None:
    if row.flag("fitting_envelopes_discarded"):
        moving = row.flag("moving_axis")
        add("P0" if moving else "P1", "envelope_discarded", row.name,
            f"Fitting, switch or cable envelopes were left out of the clash sweep{' of a moving axis' if moving else ''}.")


def _check_elastomer(row: _Evidence, add: AddFinding) -> None:
    if row.flag("provides_return_force"):
        free_id, groove_od = row.number("free_id_mm"), row.number("groove_od_mm")
        if free_id is not None and groove_od is not None and free_id >= groove_od:
            add("P0", "elastomer_return_force", row.name,
                f"Free ID {free_id:g} mm is not smaller than the {groove_od:g} mm groove, so it gives no return force.")


def _check_order_netting(row: _Evidence, add: AddFinding) -> None:
    if row.flag("netted_against_owned_stock") is False:
        add("P1", "order_not_netted", row.name, "Order was not netted against owned stock and pack quantities.")


MANUFACTURING_CHECKS: dict[str, Callable[[_Evidence, AddFinding], None]] = {
    "print_parts": _check_print_part,
    "assembly_paths": _check_assembly_path,
    "sheet_metal_datums": _check_bend_datum,
    "envelope_checks": _check_envelope,
    "elastomers": _check_elastomer,
    "procurement_netting": _check_order_netting,
}


def _audit_manufacturing(dfm: dict[str, Any], add: AddFinding) -> None:
    for section, entries in dfm.items():
        check = MANUFACTURING_CHECKS.get(section)
        if check is None:
            if not isinstance(entries, str):  # plain text is a note, anything else expected a check
                add("P1", "dfm_unknown_section", section,
                    f"Nothing checks '{section}'. Expected one of {sorted(MANUFACTURING_CHECKS)}.")
            continue
        rows = [entries] if isinstance(entries, dict) else entries or []
        for index, data in enumerate(rows):
            row = _Evidence(data, f"{section}[{index}]")
            check(row, add)
            if row.unreadable:
                add("P1", "dfm_evidence_missing", row.name,
                    f"Not checked, missing or wrong type in {section}: {', '.join(row.unreadable)}.")


def audit(spec: dict[str, Any], release_gate: bool = False) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []

    def add(severity: str, check: str, subject: str, message: str) -> None:
        findings.append({
            "severity": severity,
            "check": check,
            "subject": subject,
            "message": message,
        })

    actuators = {a["id"]: a for a in spec.get("actuators", [])}
    motions = spec.get("motions", [])

    # 1. Motion-to-actuator reconciliation & ownership consistency
    mapped_config_keys: set[str] = set()
    real_count = 0
    placeholder_count = 0
    phantom_count = 0

    for m in motions:
        mid = m["id"]
        if m.get("config_key"):
            mapped_config_keys.add(m["config_key"])
        cls = str(m.get("classification", "phantom")).lower()
        waiver = m.get("waiver")
        act_id = m.get("actuator_id")

        if waiver in ("manual", "fixed"):
            continue

        if cls == "phantom" or not act_id or act_id not in actuators:
            phantom_count += 1
            reason = "no matching actuator_id in BOM" if not act_id or act_id not in actuators else "classified as phantom"
            add("P0", "phantom_motion", mid, f"Required motion '{mid}' has no real actuation ({reason}).")
            continue

        act = actuators[act_id]
        act_status = str(act.get("status", "real")).lower()
        if cls == "placeholder" or act_status in PLACEHOLDER_STATUSES:
            placeholder_count += 1
            sev = "P0" if release_gate else "P1"
            add(sev, "placeholder_actuator", mid,
                f"Motion '{mid}' relies on placeholder/unselected actuator '{act_id}' (status={act_status}).")
        else:
            real_count += 1

        if act.get("kind") == "pneumatic":
            end_sensors = int(act.get("end_sensors", 0))
            if end_sensors < 2 and not act.get("single_sensor_waiver"):
                add("P1", "pneumatic_feedback", act_id,
                    f"Pneumatic actuator '{act_id}' for motion '{mid}' has {end_sensors} end sensors (need >=2 for retracted/extended proof).")

        m_owner = m.get("owner")
        if m_owner:
            if act.get("bus_owner") and act["bus_owner"] != m_owner:
                add("P0", "ownership_conflict", mid,
                    f"Motion '{mid}' owner '{m_owner}' conflicts with actuator '{act_id}' fieldbus owner '{act['bus_owner']}'.")
            if act.get("safety_owner") and act["safety_owner"] != m_owner:
                add("P0", "ownership_conflict", mid,
                    f"Motion '{mid}' owner '{m_owner}' conflicts with actuator '{act_id}' safety owner '{act['safety_owner']}'.")

    # Scan raw config block (if provided) for unmapped *_travel_mm / *_stroke_mm keys
    raw_cfg = spec.get("mechanical_config")
    if raw_cfg is not None:
        ignored = set(spec.get("ignored_config_motion_keys", []))
        for key, val in _extract_config_motion_keys(raw_cfg):
            if key not in mapped_config_keys and key not in ignored:
                phantom_count += 1
                add("P0", "unmapped_config_motion", key,
                    f"Configured motion parameter '{key}={val:g}' is not mapped to any actuator or waiver.")

    # 2. Cold power-up / fieldbus bootstrap deadlock detection
    power_switches = {s["id"]: s for s in spec.get("power_switches", [])}
    nodes_by_id = {n["id"]: n for n in spec.get("fieldbus_nodes", [])}
    for chain in spec.get("fieldbus_chains", []):
        cname = chain.get("name", "fieldbus")
        order: list[str] = list(chain.get("order", []))
        pos = {nid: idx for idx, nid in enumerate(order)}
        for sw_id, sw in power_switches.items():
            ctrl_node = sw.get("coil_controlled_by")
            if not ctrl_node or ctrl_node not in pos:
                continue
            ctrl_idx = pos[ctrl_node]
            blockers = []
            for nid in order[:ctrl_idx]:
                node = nodes_by_id.get(nid, {})
                if sw_id in node.get("switched_by", []) and node.get("control_power_shares_mains", True):
                    blockers.append(nid)
            if blockers:
                add("P0", "bootstrap_deadlock", sw_id,
                    f"Power switch '{sw_id}' coil is driven by '{ctrl_node}' on '{cname}', which sits downstream of unpowered node(s) {blockers}.")

    # 3. Fail-safe states (gravity axes, grippers, process energy, single-point fuses)
    for act_id, act in actuators.items():
        kind = str(act.get("kind", "")).lower()
        failsafe = str(act.get("failsafe", "")).lower()
        if act.get("gravity_loaded"):
            if kind in ("servo", "stepper", "electric") and failsafe not in SAFE_VERTICAL_ELECTRIC:
                add("P0", "gravity_failsafe", act_id,
                    f"Gravity-loaded electric axis '{act_id}' lacks a safe holding mechanism (got failsafe={failsafe!r}).")
            elif kind == "pneumatic" and failsafe not in SAFE_VERTICAL_PNEUMATIC:
                add("P0", "gravity_failsafe", act_id,
                    f"Gravity-loaded pneumatic axis '{act_id}' drops on air dump (got failsafe={failsafe!r}).")
        if act.get("holds_payload") and kind == "pneumatic":
            if act.get("dumped_on_estop", True) and failsafe not in SAFE_GRIPPER_RETENTION:
                add("P0", "gripper_drop", act_id,
                    f"Payload-holding pneumatic gripper/clamp '{act_id}' releases on E-stop air dump (failsafe={failsafe!r}).")

    for proc in spec.get("process_energy_devices", []):
        if not proc.get("gated_by_safety", False):
            sev = "P0" if release_gate else "P1"
            add(sev, "ungated_process_energy", proc["id"],
                f"Process energy device '{proc['id']}' stays enabled during a safety stop.")

    for branch in spec.get("dc_fuse_branches", []):
        roles = set(branch.get("load_roles", []))
        if ("safety" in roles or "contactor_coil" in roles) and "field_sensor" in roles:
            add("P1", "single_point_fuse", branch["id"],
                f"Fuse branch '{branch['id']}' mixes safety/contactor coils with field sensors ({sorted(roles)}).")

    # 4. Multi-SKU fixed welded/structural datum drift
    sku_manifests: dict[str, dict[str, Any]] = spec.get("sku_fixed_datums", {})
    tol = float(spec.get("fixed_datum_tol_mm", 1e-3))
    skus = sorted(sku_manifests.keys())
    if len(skus) >= 2:
        ref_sku = skus[0]
        ref_datums = sku_manifests[ref_sku]
        all_keys = sorted({k for d in sku_manifests.values() for k in d})
        for key in all_keys:
            if key not in ref_datums:
                add("P0", "sku_fixed_datum_missing", key,
                    f"Fixed datum '{key}' is missing in reference SKU '{ref_sku}'.")
                continue
            ref_v = _norm_vec(ref_datums[key])
            for sku in skus[1:]:
                if key not in sku_manifests[sku]:
                    add("P0", "sku_fixed_datum_missing", key,
                        f"Fixed datum '{key}' is missing in SKU '{sku}'.")
                    continue
                cur_v = _norm_vec(sku_manifests[sku][key])
                if len(cur_v) != len(ref_v):
                    add("P0", "sku_fixed_datum_drift", key,
                        f"Fixed datum '{key}' dimension mismatch between '{ref_sku}' and '{sku}'.")
                    continue
                delta = max(abs(a - b) for a, b in zip(ref_v, cur_v))
                if delta > tol:
                    add("P0", "sku_fixed_datum_drift", key,
                        f"Fixed structural datum '{key}' shifts by {delta:.3f} mm between '{ref_sku}' and '{sku}' (tol {tol:g} mm); use removable SKU adapters.")

    # 5. Sensor interfaces & force/buckling protection
    for s in spec.get("required_sensors", []):
        sid = s["id"]
        iface = str(s.get("interface", "")).strip().lower()
        if not iface or iface in ("unselected", "unspecified", "none", "tbd"):
            add("P0", "missing_sensor_interface", sid,
                f"Required sensor '{sid}' has no defined electrical interface (got {s.get('interface')!r}).")

    for press in spec.get("force_limited_axes", []):
        pid = press["id"]
        thrust = float(press.get("rated_thrust_n", 0.0))
        buckle = float(press.get("tool_buckling_n", 0.0))
        has_force_sensor = bool(press.get("has_force_sensor", False))
        has_torque_limit = bool(press.get("has_torque_limit", False))
        if press.get("force_monitoring_required", False) and not has_force_sensor:
            add("P0", "missing_force_sensor", pid,
                f"Axis '{pid}' requires force/seating monitoring but has no force transducer channel.")
        if buckle > 0 and thrust > buckle and not (has_force_sensor or has_torque_limit):
            add("P0", "tooling_overload", pid,
                f"Axis '{pid}' rated thrust ({thrust:.0f} N) exceeds tool buckling load ({buckle:.0f} N) without force sensing or torque limiting.")

    # 6. Cabinet buildability, enclosure access & deck utility penetrations
    cab = spec.get("cabinet")
    if cab:
        min_clr = cab.get("min_wire_entry_clearance_mm")
        req_clr = float(cab.get("required_wire_entry_clearance_mm", 15.0))
        if min_clr is not None and float(min_clr) < req_clr:
            add("P1", "wire_entry_clearance", "cabinet",
                f"Minimum terminal-to-duct wire-entry clearance is {float(min_clr):.1f} mm (< {req_clr:.1f} mm required).")
        if float(cab.get("max_voltage_vac", 0)) >= 50 and not cab.get("tool_secured_enclosure", False):
            add("P1", "enclosure_access", "cabinet",
                f"Cabinet exposes >=50 VAC ({cab['max_voltage_vac']} VAC) without a tool-secured or interlocked enclosure.")
        deck_area = cab.get("deck_penetration_area_mm2")
        req_area = cab.get("required_cable_area_mm2")
        if deck_area is not None and req_area is not None and float(deck_area) < float(req_area):
            add("P1", "deck_penetration", "cabinet",
                f"Deck utility penetration area ({float(deck_area):.0f} mm^2) is below required cable/hose area ({float(req_area):.0f} mm^2).")

    _audit_tooling(spec, add)
    _audit_manufacturing(spec.get("dfm_manufacturing") or {}, add)

    counts = {sev: sum(1 for f in findings if f["severity"] == sev) for sev in ("P0", "P1", "P2")}
    verdict = "HOLD" if counts["P0"] > 0 else "PASS"
    return {
        "verdict": verdict,
        "release_gate": release_gate,
        "counts": counts,
        "motion_summary": {
            "real_actuated": real_count,
            "placeholder": placeholder_count,
            "phantom_or_unmapped": phantom_count,
        },
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic red-team checks on a CAD-as-Config machine audit spec.")
    parser.add_argument("spec", type=Path, help="Path to JSON or JSON-flow YAML audit manifest.")
    parser.add_argument("--release-gate", action="store_true", help="Escalate placeholder actuators and ungated process energy to P0.")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on P1 findings as well as P0.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    args = parser.parse_args(argv)

    result = audit(load_spec(args.spec), release_gate=args.release_gate)
    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        c = result["counts"]
        ms = result["motion_summary"]
        print(f"VERDICT: {result['verdict']}  (P0={c['P0']}, P1={c['P1']}, P2={c['P2']})")
        print(f"MOTIONS: real={ms['real_actuated']}, placeholder={ms['placeholder']}, phantom/unmapped={ms['phantom_or_unmapped']}")
        for f in result["findings"]:
            print(f"  [{f['severity']}] {f['check']} ({f['subject']}): {f['message']}")
    if result["counts"]["P0"] > 0:
        return 1
    if args.strict and result["counts"]["P1"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
