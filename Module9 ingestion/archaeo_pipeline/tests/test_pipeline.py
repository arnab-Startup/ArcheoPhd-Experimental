"""End-to-End Verification Suite for the 7-Stage Archaeological Pipeline Architecture."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
MODULE_ROOT = PIPELINE_ROOT.parent
sys.path.insert(0, str(MODULE_ROOT))

from archaeo_pipeline.src.category_engine import record_human_correction
from archaeo_pipeline.src.guardrails import validate_guardrails
from archaeo_pipeline.src.intake import ingest_image
from archaeo_pipeline.src.pass1_processors import compare_topology_with_field_report
from archaeo_pipeline.src.pipeline import run_pipeline_batch
from archaeo_pipeline.src.vector_db import LocalVectorDatabase


class TestArchaeologicalPipeline(unittest.TestCase):
    def test_guardrails_and_report_contradiction(self) -> None:
        ev_res = validate_guardrails(
            {
                "category": "evidence_image",
                "bounding_box_px": [10, 10, 200, 200],
                "scale_bar_detected": True,
                "scale_calibrated": False,
                "estimated_length_mm": 54.2,
                "morphology": {"vessel_part": "rim"},
                "material_claim": "obsidian",
                "absolute_date": "2500 BCE",
            },
            expected_category="evidence_image",
            width_px=500,
            height_px=500,
        )
        self.assertIsNone(ev_res["payload"]["estimated_length_mm"])
        self.assertIsNone(ev_res["payload"]["material_claim"])
        self.assertIsNone(ev_res["payload"]["absolute_date"])

        bad_bbox = validate_guardrails(
            {
                "category": "wall_drawing",
                "total_motifs_detected": 1,
                "motifs": [{"id": "m1", "category": "zoomorphic", "bbox_px": [10, 10, 999, 200]}],
                "superimpositions": [{"pair": ["m1", "m2"], "iou_overlap_score": 0.45}],
                "chronological_sequence": ["m2", "m1"],
            },
            expected_category="wall_drawing",
            width_px=500,
            height_px=500,
        )
        self.assertFalse(bad_bbox["all_checks_passed"])
        self.assertEqual(bad_bbox["status"], "flagged_for_review")
        self.assertIsNone(bad_bbox["payload"]["chronological_sequence"])

        # Written field report contradicting drawing topology
        conflict = compare_topology_with_field_report(
            [{"subject": "refuse pit", "predicate": "CUTS", "object": "Layer 5-b", "interface_bbox_px": [10, 10, 50, 50]}],
            "Field notes state Layer 5-b cuts refuse pit during Phase II.",
        )
        self.assertIsNotNone(conflict)
        self.assertTrue(conflict["flag"])

    def test_end_to_end_7_stages_duplicate_and_multivector_search(self) -> None:
        test_dir = PIPELINE_ROOT / "test_images"
        images = sorted(test_dir.glob("*.jpg"))
        self.assertEqual(len(images), 8)
        diagram = MODULE_ROOT / "download (1).png"
        all_inputs = images + ([diagram] if diagram.is_file() else [])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_dir = tmp_dir / "outputs"
            run = run_pipeline_batch(all_inputs, out_dir)
            self.assertTrue(run["summary"]["all_guardrail_checks_passed"])

            by_name = {r["intake"]["file_name"]: r for r in run["records"]}

            # Evidence 1 & 2 checks (scale calibration on 02, honest null on 01)
            ev1 = by_name["01_evidence_sherd_ruler.jpg"]["payload"]
            self.assertEqual(ev1["category"], "evidence_image")
            self.assertTrue(ev1["scale_bar_detected"])
            self.assertFalse(ev1["scale_calibrated"])
            self.assertIsNone(ev1["estimated_length_mm"])

            ev2 = by_name["02_evidence_two_sherds_scale.jpg"]["payload"]
            self.assertEqual(ev2["category"], "evidence_image")
            self.assertEqual(len(ev2["artifacts"]), 2)
            self.assertTrue(ev2["scale_bar_detected"])
            self.assertTrue(ev2["scale_calibrated"])
            # Right rim sherd (art_002) measured directly against the 5 cm scale bar (~54.1 mm)
            art2_mm = ev2["artifacts"][1]["estimated_length_mm"]
            self.assertIsNotNone(art2_mm)
            self.assertGreaterEqual(art2_mm, 50.0)
            self.assertLessEqual(art2_mm, 58.0)

            # Field photos
            fp3 = by_name["03_field_sdw_poo_20_trench.jpg"]["payload"]
            self.assertEqual(fp3["category"], "field_photo")
            self.assertIn("2020G25", fp3["ocr_context"]["raw_text"])

            fp4 = by_name["04_field_pda_pg04_tags.jpg"]["payload"]
            self.assertEqual(fp4["category"], "field_photo")
            self.assertTrue(fp4["ranging_pole_detected"])
            self.assertTrue(fp4["needs_human_review"])  # due to low-confidence OCR tokens like T Io / ace

            # Stratigraphy
            st5 = by_name["05_stratigraphy_west_face.jpg"]["payload"]
            self.assertEqual(st5["category"], "stratigraphic_section")
            self.assertGreaterEqual(len(st5["segmented_polygons"]), 8)
            self.assertGreaterEqual(len(st5["draft_topology"]), 3)
            self.assertIsNone(st5["soil_composition"])

            # Rock art + DStretch working image
            rk8 = by_name["08_rockart_deer_hands.jpg"]["payload"]
            self.assertEqual(rk8["category"], "wall_drawing")
            self.assertIsNone(rk8["chronological_sequence"])
            self.assertGreaterEqual(max(m["mask_area_px"] for m in rk8["motifs"]), 50000)
            self.assertTrue(Path(rk8["enhanced_working_image_path"]).is_file())

            # Unknown/mixed abstention
            if diagram.is_file():
                self.assertEqual(by_name["download (1).png"]["payload"]["category"], "unknown_or_mixed")

            # Duplicate hash detection (Stage 1) & Category-Aware Retrieval (Stage 7)
            vdb = LocalVectorDatabase(out_dir / "archaeo_knowledge.db")
            try:
                dup_copy = tmp_dir / "duplicate_sherd.jpg"
                shutil.copy2(test_dir / "02_evidence_two_sherds_scale.jpg", dup_copy)
                dup_intake = ingest_image(dup_copy, duplicate_lookup=vdb.lookup_by_sha256)
                self.assertTrue(dup_intake["is_duplicate"])
                self.assertEqual(dup_intake["duplicate_of_image_id"], "02_evidence_two_sherds_scale")

                # 4 category-aware retrieval tests matching PDF p. 22
                h_ev = vdb.search(
                    "red terracotta ceramic pottery sherd",
                    query_image_path=test_dir / "02_evidence_two_sherds_scale.jpg",
                )
                self.assertEqual(h_ev[0]["category"], "evidence_image")

                h_fp = vdb.search("PDA PG 04 SETT 2 RR 41")
                self.assertEqual(h_fp[0]["image_id"], "04_field_pda_pg04_tags")

                h_st = vdb.search("refuse pit cuts Layer 5-b")
                self.assertEqual(h_st[0]["image_id"], "05_stratigraphy_west_face")

                h_rk = vdb.search(
                    "rock art motifs deer hand",
                    query_image_path=test_dir / "08_rockart_deer_hands.jpg",
                )
                self.assertEqual(h_rk[0]["category"], "wall_drawing")
            finally:
                vdb.close()

            # Human correction feedback logging
            corr = record_human_correction(
                image_id="download (1)",
                file_path=str(diagram),
                predicted_category="unknown_or_mixed",
                corrected_category="unknown_or_mixed",
                notes="Architecture diagram — keep excluded from archaeological photo pipelines",
                log_path=out_dir / "human_corrections.jsonl",
            )
            self.assertEqual(corr["corrected_category"], "unknown_or_mixed")
            self.assertTrue((out_dir / "human_corrections.jsonl").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
