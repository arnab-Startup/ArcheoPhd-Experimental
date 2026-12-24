"""HTTP API & Frontend Asset Integration Tests for ArchaeoPipeline Server."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
MODULE_ROOT = PIPELINE_ROOT.parent
sys.path.insert(0, str(MODULE_ROOT))

from archaeo_pipeline.src.pipeline import run_pipeline_batch
from archaeo_pipeline.src.server import create_server


class TestPipelineServer(unittest.TestCase):
    def test_server_endpoints_and_ui_serving(self) -> None:
        test_dir = PIPELINE_ROOT / "test_images"
        sample_subset = [
            test_dir / "02_evidence_two_sherds_scale.jpg",
            test_dir / "04_field_pda_pg04_tags.jpg",
            test_dir / "08_rockart_deer_hands.jpg",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "outputs"
            run_pipeline_batch(sample_subset, out_dir)

            srv = create_server(
                host="127.0.0.1",
                port=0,
                output_dir=out_dir,
            )
            port = srv.server_address[1]
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{port}"

            try:
                # 1. Root API info
                with urllib.request.urlopen(f"{base}/") as resp:
                    self.assertEqual(resp.status, 200)
                    root_info = json.loads(resp.read().decode("utf-8"))
                    self.assertIn("ArchaeoPipeline", root_info["service"])

                # 2. Health & Records list
                with urllib.request.urlopen(f"{base}/api/health") as resp:
                    health = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(health["status"], "ok")
                    self.assertEqual(health["counts"]["total"], 3)

                with urllib.request.urlopen(f"{base}/api/records") as resp:
                    recs = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(recs["records"]), 3)

                # 3. Record detail & enhanced image variant
                with urllib.request.urlopen(f"{base}/api/records/08_rockart_deer_hands") as resp:
                    detail = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(detail["payload"]["category"], "wall_drawing")

                with urllib.request.urlopen(
                    f"{base}/api/image/08_rockart_deer_hands?variant=yre"
                ) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertGreater(len(resp.read()), 10000)

                with urllib.request.urlopen(
                    f"{base}/api/records/08_rockart_deer_hands/cidoc"
                ) as resp:
                    self.assertEqual(resp.status, 200)
                    cidoc = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(len(cidoc) >= 1)

                # 4. Search endpoint
                search_req = urllib.request.Request(
                    f"{base}/api/search",
                    data=json.dumps({"query": "PDA PG 04 SETT 2"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(search_req) as resp:
                    s_data = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(s_data["hits"][0]["image_id"], "04_field_pda_pg04_tags")

                # 5. Live Upload / Ingest endpoint
                b64_img = base64.b64encode(
                    (test_dir / "05_stratigraphy_west_face.jpg").read_bytes()
                ).decode("ascii")
                ingest_req = urllib.request.Request(
                    f"{base}/api/ingest",
                    data=json.dumps(
                        {
                            "filename": "uploaded_section.jpg",
                            "image_base64": b64_img,
                            "field_report_text": "Notes claim Layer 5-b cuts refuse pit.",
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(ingest_req) as resp:
                    ing = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(ing["category_detection"]["predicted_category"], "stratigraphic_section")
                    self.assertIsNotNone(ing["payload"]["contradiction_alert"])
                    self.assertIn("is_acyclic", ing["payload"]["harris_dag"])
                    uploaded_id = ing["intake"]["image_id"]

                with urllib.request.urlopen(
                    f"{base}/api/records/{uploaded_id}/harris"
                ) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("graphml", resp.read().decode("utf-8"))

                # 6. Human Correction endpoint
                corr_req = urllib.request.Request(
                    f"{base}/api/correct",
                    data=json.dumps(
                        {
                            "image_id": "04_field_pda_pg04_tags",
                            "corrected_category": "field_photo",
                            "notes": "Verified T 10 on slate",
                            "rerun": True,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(corr_req) as resp:
                    c_data = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(c_data["rerun"])
                    self.assertTrue((out_dir / "human_corrections.jsonl").is_file())
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
