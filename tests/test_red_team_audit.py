"""Unit tests for tools/red_team_audit.py using generic fictional machine fixtures."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import red_team_audit as rta  # noqa: E402


def clean_fixture() -> dict:
    return {
        "mechanical_config": {
            "stations": {
                "transfer": {"slide_stroke_mm": 300.0},
                "press": {"z_travel_mm": 80.0},
            }
        },
        "actuators": [
            {
                "id": "M1",
                "kind": "servo",
                "status": "real",
                "bus_owner": "cell",
                "safety_owner": "cell",
                "gravity_loaded": False,
            },
            {
                "id": "M2",
                "kind": "servo",
                "status": "real",
                "bus_owner": "cell",
                "safety_owner": "cell",
                "gravity_loaded": True,
                "failsafe": "holding_brake",
            },
            {
                "id": "V_GRIP",
                "kind": "pneumatic",
                "status": "real",
                "end_sensors": 2,
                "holds_payload": True,
                "dumped_on_estop": True,
                "failsafe": "spring_closed",
            },
        ],
        "motions": [
            {
                "id": "transfer_x",
                "config_key": "stations.transfer.slide_stroke_mm",
                "classification": "real",
                "actuator_id": "M1",
                "owner": "cell",
            },
            {
                "id": "press_z",
                "config_key": "stations.press.z_travel_mm",
                "classification": "real",
                "actuator_id": "M2",
                "owner": "cell",
            },
            {
                "id": "part_grip",
                "classification": "real",
                "actuator_id": "V_GRIP",
                "owner": "cell",
            },
        ],
        "power_switches": [
            {"id": "K1", "coil_controlled_by": "IO1"},
        ],
        "fieldbus_nodes": [
            {"id": "IO1", "switched_by": [], "control_power_shares_mains": False},
            {"id": "D1", "switched_by": ["K1"], "control_power_shares_mains": True},
            {"id": "D2", "switched_by": ["K1"], "control_power_shares_mains": True},
        ],
        "fieldbus_chains": [
            {"name": "ethercat", "order": ["CTRL1", "IO1", "D1", "D2"]},
        ],
        "process_energy_devices": [
            {"id": "DISP1", "gated_by_safety": True},
        ],
        "dc_fuse_branches": [
            {"id": "F1", "load_roles": ["controller"]},
            {"id": "F2", "load_roles": ["safety", "contactor_coil"]},
            {"id": "F3", "load_roles": ["field_sensor"]},
        ],
        "sku_fixed_datums": {
            "sku-a": {"press_column_face_x": 200.0, "foot_z": 650.0},
            "sku-b": {"press_column_face_x": 200.0, "foot_z": 650.0},
        },
        "required_sensors": [
            {"id": "LC1", "interface": "ethercat_el3356"},
        ],
        "force_limited_axes": [
            {
                "id": "M2",
                "rated_thrust_n": 900,
                "tool_buckling_n": 300,
                "force_monitoring_required": True,
                "has_force_sensor": True,
                "has_torque_limit": True,
            }
        ],
        "cabinet": {
            "min_wire_entry_clearance_mm": 22.0,
            "max_voltage_vac": 240,
            "tool_secured_enclosure": True,
            "deck_penetration_area_mm2": 4000,
            "required_cable_area_mm2": 2800,
        },
    }


class TestRedTeamAudit(unittest.TestCase):
    def test_clean_machine_passes_release_gate(self) -> None:
        res = rta.audit(clean_fixture(), release_gate=True)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["counts"], {"P0": 0, "P1": 0, "P2": 0})
        self.assertEqual(res["motion_summary"]["real_actuated"], 3)

    def test_catches_unmapped_config_travel_as_phantom_p0(self) -> None:
        spec = clean_fixture()
        spec["mechanical_config"]["stations"]["inspect"] = {"z_travel_mm": 100.0}
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "HOLD")
        checks = {f["check"] for f in res["findings"] if f["severity"] == "P0"}
        self.assertIn("unmapped_config_motion", checks)

    def test_catches_fieldbus_contactor_bootstrap_deadlock(self) -> None:
        spec = clean_fixture()
        # Put IO1 downstream of K1-switched drives D1, D2
        spec["fieldbus_chains"][0]["order"] = ["CTRL1", "D1", "D2", "IO1"]
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "HOLD")
        checks = {f["check"] for f in res["findings"] if f["severity"] == "P0"}
        self.assertIn("bootstrap_deadlock", checks)

    def test_catches_sku_welded_datum_drift(self) -> None:
        spec = clean_fixture()
        spec["sku_fixed_datums"]["sku-b"]["press_column_face_x"] = 218.5
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "HOLD")
        checks = {f["check"] for f in res["findings"] if f["severity"] == "P0"}
        self.assertIn("sku_fixed_datum_drift", checks)

    def test_catches_gravity_drop_and_gripper_release(self) -> None:
        spec = clean_fixture()
        spec["actuators"][1]["failsafe"] = "none"
        spec["actuators"][2]["failsafe"] = "vent_to_atmosphere"
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "HOLD")
        checks = {f["check"] for f in res["findings"] if f["severity"] == "P0"}
        self.assertIn("gravity_failsafe", checks)
        self.assertIn("gripper_drop", checks)

    def test_catches_ownership_conflict_and_missing_force_sensor(self) -> None:
        spec = clean_fixture()
        spec["motions"][0]["owner"] = "conveyor"
        spec["force_limited_axes"][0]["has_force_sensor"] = False
        spec["force_limited_axes"][0]["has_torque_limit"] = False
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "HOLD")
        checks = {f["check"] for f in res["findings"] if f["severity"] == "P0"}
        self.assertIn("ownership_conflict", checks)
        self.assertIn("missing_force_sensor", checks)
        self.assertIn("tooling_overload", checks)

    def test_catches_cabinet_and_fuse_p1_gaps(self) -> None:
        spec = clean_fixture()
        spec["dc_fuse_branches"][1]["load_roles"].append("field_sensor")
        spec["cabinet"]["min_wire_entry_clearance_mm"] = 0.4
        spec["cabinet"]["tool_secured_enclosure"] = False
        spec["cabinet"]["deck_penetration_area_mm2"] = 0
        res = rta.audit(spec)
        self.assertEqual(res["verdict"], "PASS")
        p1 = {f["check"] for f in res["findings"] if f["severity"] == "P1"}
        self.assertEqual(p1, {"single_point_fuse", "wire_entry_clearance", "enclosure_access", "deck_penetration"})

    def test_cli_exit_codes_and_commented_json_flow(self) -> None:
        import contextlib
        import io

        spec = clean_fixture()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "audit.yaml"
            p.write_text("# comment line\n" + json.dumps(spec), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rta.main([str(p), "--release-gate", "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["verdict"], "PASS")
            bad = copy.deepcopy(spec)
            bad["required_sensors"][0]["interface"] = "unselected"
            p2 = Path(td) / "bad.json"
            p2.write_text(json.dumps(bad), encoding="utf-8")
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = rta.main([str(p2)])
            self.assertEqual(rc2, 1)
            self.assertIn("VERDICT: HOLD", buf2.getvalue())


class TestToolingAudit(unittest.TestCase):
    spring = {
        "name": "return springs", "count": 2, "rate_n_per_mm": 10,
        "free_length_mm": 50, "seat_closed_mm": 40, "working_stroke_mm": 8,
        "exit_travel_mm": 3, "required_force_n": 140,
        "max_deflection_pct": 20, "max_deflection_mm": 10,
    }

    def test_minimal_manifest_preserves_result(self) -> None:
        self.assertEqual(rta.audit({}), {
            "verdict": "PASS", "release_gate": False,
            "counts": {"P0": 0, "P1": 0, "P2": 0},
            "motion_summary": {"real_actuated": 0, "placeholder": 0, "phantom_or_unmapped": 0},
            "findings": [],
        })
        self.assertEqual(rta.audit({"lifecycle_sweeps": {"sweeps": []}}), rta.audit({}))

    def test_clean_tooling_at_limits_preserves_machine_result(self) -> None:
        spec = clean_fixture()
        expected = rta.audit(spec, release_gate=True)
        spec.update({
            "lifecycle_sweeps": {"positive_control_clash_mm3": 0.01,
                                 "sweeps": {"feed": {"clash_mm3": 0.001, "passed": True}}},
            "bom_cad_reconciliation": [
                {"item": "stop", "bom_qty": 2, "cad_qty": 2, "bom_location": "upper", "cad_location": "upper"},
                {"item": "spare", "bom_qty": 1, "cad_qty": 0, "waived": True,
                 "bom_location": "storage", "cad_location": "off model"},
            ],
            "geometry_coupled_sizing": [self.spring, {
                "name": "pad", "count": 1, "rate_n_per_mm": 10, "free_length_mm": 20,
                "seat_closed_mm": 19.8, "working_stroke_mm": 0.1, "required_force_n": 2,
            }],
            "per_feature_support": [{"name": "plate", "min_local_support_pct": 80,
                                     "required_min_pct": 80, "failing_features": 0, "total_features": 8}],
            "fem_integrity": {"name": "plate", "source": "exported_step", "force_balance_err_pct": -0.1,
                              "load_centroid_err_mm": 0.5, "reaction_centroid_err_mm": 0.5},
        })
        self.assertEqual(rta.audit(spec, release_gate=True), expected)

    def test_sweeps_and_positive_control(self) -> None:
        lifecycle = {"sweeps": [
            {"name": "feed", "clash_mm3": 0.002, "passed": True},
            {"name": "extraction", "clash_mm3": 0, "passed": False},
        ]}
        spec = {"lifecycle_sweeps": lifecycle}
        result = rta.audit(spec)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertCountEqual([(f["severity"], f["subject"]) for f in result["findings"]],
                              [("P0", "feed"), ("P0", "extraction"), ("P1", "lifecycle_sweeps")])
        lifecycle["sweeps"] = {"wear": {"clash_mm3": 0}}
        for control in (0, -0.1):
            with self.subTest(control=control):
                lifecycle["positive_control_clash_mm3"] = control
                result = rta.audit(spec)
                self.assertEqual(result["counts"], {"P0": 1, "P1": 0, "P2": 0})
                self.assertEqual(result["findings"][0]["check"], "failed_positive_control")

    def test_bom_location_and_quantity_severity(self) -> None:
        rows = [
            {"item": "guide", "bom_qty": 1, "cad_qty": 1, "bom_location": "upper", "cad_location": "lower"},
            {"item": "stop", "bom_qty": 2, "cad_qty": 1, "safety_critical": True},
            {"item": "shim", "bom_qty": 3, "cad_qty": 2, "bom_location": "upper"},
        ]
        findings = rta.audit({"bom_cad_reconciliation": rows})["findings"]
        self.assertCountEqual([(f["severity"], f["subject"]) for f in findings],
                              [("P0", "guide"), ("P0", "stop"), ("P1", "shim")])

    def test_sizing_checks_each_limit_from_seat_geometry(self) -> None:
        for field, value, check in [
            ("working_stroke_mm", 10, "open_preload"),
            ("exit_travel_mm", 3.1, "exit_force"),
            ("max_deflection_pct", 19, "closed_deflection_pct"),
            ("max_deflection_mm", 9, "closed_deflection_mm"),
            ("free_length_mm", 0, "invalid_free_length"),
        ]:
            with self.subTest(field=field):
                entry = {**self.spring, field: value}
                findings = rta.audit({"geometry_coupled_sizing": [entry]})["findings"]
                self.assertEqual([(f["severity"], f["check"]) for f in findings], [("P0", check)])
        released = dict(self.spring, exit_travel_mm=11, required_force_n=0)
        self.assertEqual(rta.audit({"geometry_coupled_sizing": [released]})["findings"], [])

    def test_local_support_failures_and_masking(self) -> None:
        base = {"required_min_pct": 80, "total_features": 10}
        result = rta.audit({"per_feature_support": [
            dict(base, name="slot", min_local_support_pct=70, failing_features=0, whole_area_avg_pct=80),
            dict(base, name="hole", min_local_support_pct=80, failing_features=1),
        ]})
        self.assertEqual(result["counts"]["P0"], 2)
        self.assertIn("masked", result["findings"][0]["message"])
        self.assertNotIn("masked", result["findings"][1]["message"])

    def test_fem_blockers_and_advisories(self) -> None:
        bad = {"name": "base", "source": "exported_step", "force_balance_err_pct": -0.11,
               "load_centroid_err_mm": 0.51, "reaction_centroid_err_mm": 0.51, "load_path_modeled": False}
        gaps = {"name": "cap", "source": "idealized_surrogate", "force_balance_err_pct": 0,
                "lower_bound_support_checked": False, "mesh_converged": False}
        self.assertEqual(rta.audit({"fem_integrity": gaps}, release_gate=True)["verdict"], "PASS")
        result = rta.audit({"fem_integrity": [bad, gaps]}, release_gate=True)
        self.assertEqual(result["verdict"], "HOLD")
        self.assertEqual({f["check"] for f in result["findings"] if f["severity"] == "P0"},
                         {"fem_force_balance", "fem_load_centroid", "fem_reaction_centroid", "fem_load_path"})
        self.assertEqual({f["check"] for f in result["findings"] if f["severity"] == "P1"},
                         {"fem_source", "fem_lower_bound_support", "fem_mesh_convergence"})


class TestManufacturingAudit(unittest.TestCase):
    # The first row of each section sits exactly on its limit.
    clean = {
        "print_parts": [
            {"name": "bearing cap", "supports_enabled": False, "flat_ceiling_off_bed_mm2": 20.0,
             "fiber_filled": True, "layer_height_mm": 0.16, "solids_count": 1, "z_layer_tension_or_bending": False},
            {"name": "mounting tab", "supports_enabled": True, "flat_ceiling_off_bed_mm2": 410.0,
             "fiber_filled": False, "layer_height_mm": 0.10, "solids_count": 1, "z_layer_tension_or_bending": False},
        ],
        "assembly_paths": [
            {"name": "return spring", "entry_clearance_mm": 0.01, "trapped_between_welds": False},
        ],
        "sheet_metal_datums": [
            {"name": "end stop", "uses_unadjusted_bend_as_stop": True, "required_tol_mm": 0.76, "bend_stack_mm": 0.76},
            {"name": "jack-screw stop", "uses_unadjusted_bend_as_stop": False},
        ],
        "envelope_checks": [{"name": "clamp slide", "fitting_envelopes_discarded": False}],
        "elastomers": [
            {"name": "jaw band", "provides_return_force": True, "free_id_mm": 49.9, "groove_od_mm": 50.0},
            {"name": "dust seal", "provides_return_force": False},
        ],
        "procurement_netting": [{"name": "valve order", "netted_against_owned_stock": True}],
    }

    def audit_row(self, section: str, **changes) -> dict:
        """Audit the section's limit row alone, with some fields changed."""
        row = {**self.clean[section][0], **changes}
        return rta.audit({"dfm_manufacturing": {section: [row]}})

    def test_omitted_or_empty_section_preserves_result(self) -> None:
        broken = clean_fixture()
        broken["actuators"][1]["failsafe"] = "none"
        broken["dc_fuse_branches"][1]["load_roles"].append("field_sensor")
        for spec in ({}, clean_fixture(), broken):
            expected = rta.audit(spec, release_gate=True)
            self.assertEqual(set(expected), {"verdict", "release_gate", "counts", "motion_summary", "findings"})
            for empty in ({}, None, {section: [] for section in self.clean}):
                with self.subTest(spec=len(spec), empty=empty):
                    self.assertEqual(rta.audit({**spec, "dfm_manufacturing": empty}, release_gate=True), expected)

    def test_clean_rows_at_limits_preserve_machine_result(self) -> None:
        self.assertEqual(set(self.clean), set(rta.MANUFACTURING_CHECKS))
        spec = clean_fixture()
        expected = rta.audit(spec, release_gate=True)
        spec["dfm_manufacturing"] = self.clean
        self.assertEqual(rta.audit(spec, release_gate=True), expected)

    def test_each_rule_fires_alone_with_its_severity(self) -> None:
        for section, changes, severity, check in [
            ("print_parts", {"flat_ceiling_off_bed_mm2": 20.1}, "P0", "print_flat_ceiling"),
            ("print_parts", {"flat_ceiling_off_bed_mm2": 8, "max_unsupported_flat_mm2": 0}, "P0", "print_flat_ceiling"),
            ("print_parts", {"layer_height_mm": 0.10}, "P0", "print_fiber_layer_height"),
            ("print_parts", {"solids_count": 2}, "P0", "print_solid_count"),
            ("print_parts", {"solids_count": 0}, "P0", "print_solid_count"),
            ("print_parts", {"z_layer_tension_or_bending": True}, "P1", "print_layer_load"),
            ("assembly_paths", {"entry_clearance_mm": 0}, "P0", "assembly_entry_clearance"),
            ("assembly_paths", {"entry_clearance_mm": -2.5}, "P0", "assembly_entry_clearance"),
            ("assembly_paths", {"trapped_between_welds": True}, "P0", "assembly_trapped"),
            ("sheet_metal_datums", {"required_tol_mm": 0.2}, "P0", "bend_used_as_stop"),
            ("envelope_checks", {"fitting_envelopes_discarded": True, "moving_axis": True}, "P0", "envelope_discarded"),
            ("envelope_checks", {"fitting_envelopes_discarded": True, "moving_axis": False}, "P1", "envelope_discarded"),
            ("elastomers", {"free_id_mm": 50.0}, "P0", "elastomer_return_force"),
            ("elastomers", {"free_id_mm": 52}, "P0", "elastomer_return_force"),
            ("procurement_netting", {"netted_against_owned_stock": False}, "P1", "order_not_netted"),
        ]:
            with self.subTest(section=section, changes=changes):
                result = self.audit_row(section, **changes)
                self.assertEqual([(f["severity"], f["check"], f["subject"]) for f in result["findings"]],
                                 [(severity, check, self.clean[section][0]["name"])])
                self.assertEqual(result["verdict"], "HOLD" if severity == "P0" else "PASS")

    def test_rules_do_not_fire_where_they_do_not_apply(self) -> None:
        for section, changes in [
            ("print_parts", {"flat_ceiling_off_bed_mm2": 35, "max_unsupported_flat_mm2": 40}),
            ("print_parts", {"flat_ceiling_off_bed_mm2": 900, "supports_enabled": True}),
            ("print_parts", {"layer_height_mm": 0.10, "fiber_filled": False}),
            ("sheet_metal_datums", {"required_tol_mm": 0.1, "uses_unadjusted_bend_as_stop": False}),
            ("elastomers", {"free_id_mm": 60, "provides_return_force": False}),
        ]:
            with self.subTest(section=section, changes=changes):
                self.assertEqual(self.audit_row(section, **changes)["findings"], [])

    def test_one_row_reports_every_fault(self) -> None:
        result = self.audit_row("print_parts", flat_ceiling_off_bed_mm2=163.4, layer_height_mm=0.1,
                                solids_count=3, z_layer_tension_or_bending=True)
        self.assertEqual(result["counts"], {"P0": 3, "P1": 1, "P2": 0})
        result = self.audit_row("assembly_paths", entry_clearance_mm=-1, trapped_between_welds=True)
        self.assertEqual(result["counts"], {"P0": 2, "P1": 0, "P2": 0})

    def test_unreadable_evidence_is_reported_instead_of_passing(self) -> None:
        for section, field, value in [
            ("print_parts", "supports_enabled", None),
            ("print_parts", "max_unsupported_flat_mm2", None),
            ("print_parts", "fiber_filled", "PETG-CF"),
            ("print_parts", "layer_height_mm", None),
            ("print_parts", "solids_count", True),
            ("print_parts", "z_layer_tension_or_bending", None),
            ("assembly_paths", "entry_clearance_mm", None),
            ("assembly_paths", "trapped_between_welds", "no"),
            ("sheet_metal_datums", "uses_unadjusted_bend_as_stop", None),
            ("sheet_metal_datums", "bend_stack_mm", None),
            ("envelope_checks", "fitting_envelopes_discarded", None),
            ("elastomers", "provides_return_force", 1),
            ("elastomers", "groove_od_mm", None),
            ("procurement_netting", "netted_against_owned_stock", "yes"),
        ]:
            with self.subTest(section=section, field=field, value=value):
                findings = self.audit_row(section, **{field: value})["findings"]
                self.assertEqual([(f["severity"], f["check"]) for f in findings], [("P1", "dfm_evidence_missing")])
                self.assertIn(field, findings[0]["message"])

    def test_print_support_gate_fails_closed(self) -> None:
        for changes in [
            {"supports_enabled": "0", "flat_ceiling_off_bed_mm2": 410},  # slicer profiles store "0", which is truthy
            {"supports_enabled": None, "flat_ceiling_off_bed_mm2": 410},
            {"flat_ceiling_off_bed_mm2": None},  # supports off, overhang audit never run
            {"flat_ceiling_off_bed_mm2": float("nan")},
            {"flat_ceiling_off_bed_mm2": 410, "max_unsupported_flat_mm2": "any"},  # falls back to the default limit
        ]:
            with self.subTest(changes=changes):
                result = self.audit_row("print_parts", **changes)
                self.assertEqual(result["verdict"], "HOLD")
                self.assertEqual([(f["severity"], f["check"]) for f in result["findings"]],
                                 [("P0", "print_flat_ceiling"), ("P1", "dfm_evidence_missing")])
        # A row that says nothing about supports is an evidence gap, not a demonstrated defect.
        result = self.audit_row("print_parts", supports_enabled=None, flat_ceiling_off_bed_mm2=None)
        self.assertEqual(result["counts"], {"P0": 0, "P1": 1, "P2": 0})

    def test_misspelled_names_do_not_pass_silently(self) -> None:
        row = dict(self.clean["print_parts"][0], fibre_filled=True, layer_height_mm=0.1)
        del row["fiber_filled"]
        findings = rta.audit({"dfm_manufacturing": {
            "print_parts": row, "elastomer": [{"name": "jaw band"}], "note": "first article",
        }})["findings"]
        self.assertEqual([(f["check"], f["subject"]) for f in findings],
                         [("dfm_evidence_missing", "bearing cap"), ("dfm_unknown_section", "elastomer")])
        self.assertIn("fiber_filled", findings[0]["message"])

    def test_rows_without_a_name_stay_identifiable(self) -> None:
        orders = [{"id": "PO-1", "netted_against_owned_stock": False}, {"netted_against_owned_stock": False}]
        findings = rta.audit({"dfm_manufacturing": {"procurement_netting": orders}})["findings"]
        self.assertEqual([f["subject"] for f in findings], ["PO-1", "procurement_netting[1]"])

    def test_cli_holds_on_p0_and_strict_fails_on_p1(self) -> None:
        import contextlib
        import io

        def run(section: str, *flags: str, **changes) -> tuple[int, str]:
            spec = {**clean_fixture(), "dfm_manufacturing": {section: {**self.clean[section][0], **changes}}}
            with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()) as out:
                path = Path(td) / "audit.json"
                path.write_text(json.dumps(spec), encoding="utf-8")
                return rta.main([str(path), *flags]), out.getvalue()

        code, text = run("print_parts", flat_ceiling_off_bed_mm2=163.4)
        self.assertEqual(code, 1)
        self.assertIn("VERDICT: HOLD", text)
        self.assertIn("[P0] print_flat_ceiling (bearing cap)", text)
        self.assertEqual(run("procurement_netting")[0], 0)
        self.assertEqual(run("procurement_netting", netted_against_owned_stock=False)[0], 0)
        self.assertEqual(run("procurement_netting", "--strict", netted_against_owned_stock=False)[0], 1)


if __name__ == "__main__":
    unittest.main()
