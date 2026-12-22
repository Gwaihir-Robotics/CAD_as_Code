import csv
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from build_records import validate_event
from wire_harness import compile_layout, generate_harness
from work_instructions import read, write


class WireHarnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(ROOT / "examples/wire-harness", self.root, dirs_exist_ok=True)
        self.config = self.root / "cnc.json"
        self.data = read(self.config)

    def compile(self, layout="prototype"):
        write(self.config, self.data)
        return compile_layout(self.config, self.root, layout)

    def test_reflow_keeps_ids_and_cuts(self):
        proto, small, _, picks, labels = self.compile()
        prod, large, _, new_picks, new_labels = self.compile("production")
        self.assertEqual(
            [o["id"] for o in proto["operations"]],
            [o["id"] for o in prod["operations"]],
        )
        self.assertNotEqual(small, large)
        self.assertEqual(labels, new_labels)
        self.assertEqual((len(picks), len(labels)), (4, 12))
        self.assertEqual([x[3] for x in new_picks[1:]], [None] * 3)
        self.assertEqual(len(prod["requirements"]), 6)
        self.data.update(status="released", reviewed_by="fixture")
        with self.assertRaisesRegex(ValueError, "Mandatory hold"):
            self.compile("production")

    def test_rejects_overflow_and_reused_core(self):
        self.data["layouts"]["prototype"]["panels"]["Cabinet"]["width_mm"] = 10
        with self.assertRaisesRegex(ValueError, "will not fit"):
            self.compile()
        self.data["layouts"]["prototype"]["panels"]["Cabinet"]["width_mm"] = 98
        self.data["passes"][1]["runs"][1]["cut"] = "C-X"
        with self.assertRaisesRegex(ValueError, "used twice"):
            self.compile()

    def test_wire_pick_and_photo_registration(self):
        # Synthetic image exercises registration in this temporary package only.
        from PIL import Image

        Image.new("RGB", (320, 200), "gray").save(self.root / "fixture.png")
        self.data["stock"]["single"] = dict(
            kind="wire",
            title="Single blue",
            spec=dict(awg="18", color="Blue", insulation="PVC"),
        )
        self.data["cuts"]["extra"] = dict(stock="single")
        self.data["layouts"]["prototype"]["lengths_mm"]["extra"] = 110
        self.data["passes"].append(
            dict(
                title="Local wire",
                view="local",
                runs=[
                    dict(
                        id="W4",
                        cut="extra",
                        stops=["A1", "A2"],
                        qc="Read the printed wire ID.",
                    )
                ],
            )
        )
        view = dict(path="fixture.png", terminals={"A1": [0.1, 0.2], "A2": [0.3, 0.4]})
        self.data["layouts"]["prototype"]["views"]["local"] = dict(
            drawing=view,
            photo=dict(view, terminals={"A1": [0.5, 0.2], "A2": [0.6, 0.8]}),
        )
        _, _, sheets, picks, labels = self.compile()
        self.assertNotEqual(
            sheets[-1]["coords"]["photo"][1], sheets[-1]["coords"]["drawing"][1]
        )
        self.assertEqual(len(picks), 5)
        self.assertEqual(len(labels), 14)
        out = self.root / "built"
        target = generate_harness(self.config, self.root, out, "prototype")
        self.assertIn("<figcaption>Photo", (target / "index.html").read_text())
        self.assertEqual(
            generate_harness(self.config, self.root, out, "prototype"), target
        )
        self.assertEqual(
            len(list(csv.DictReader((target / "labels.csv").read_text().splitlines()))),
            14,
        )
        validate_event(
            dict(
                schema_version=1,
                event_id=str(uuid.uuid4()),
                event_type="assembly.inspection_recorded",
                occurred_at_utc="2026-12-02T00:00:00Z",
                product_id="three-axis-cnc",
                variant_id="prototype",
                instruction_revision="r001",
                instruction_sha256=read(target / "manifest.json")["instruction_sha256"],
                build_id="bench",
                work_order_id="demo",
                operation_instance_id="bench.install.W4",
                operation_id="install.W4",
                actor="tester",
                payload=dict(
                    inspection_requirement_id="qc.W4",
                    disposition="accepted",
                    evidence_id="fixture",
                ),
            ),
            target,
        )
        del self.data["layouts"]["prototype"]["views"]["local"]["photo"]["terminals"][
            "A2"
        ]
        with self.assertRaisesRegex(ValueError, "missing photo terminal"):
            self.compile()
