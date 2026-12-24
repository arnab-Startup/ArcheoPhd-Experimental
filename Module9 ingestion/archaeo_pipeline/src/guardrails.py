"""Stage 6 — Guardrail & Grounding Validation Layer (PDF pp. 20–21)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

ALLOWED_CATEGORIES = frozenset(
    {
        "evidence_image",
        "field_photo",
        "stratigraphic_section",
        "wall_drawing",
        "unknown_or_mixed",
    }
)

REQUIRED_KEYS_BY_CATEGORY = {
    "evidence_image": {"category", "bounding_box_px", "scale_bar_detected", "morphology", "material_claim", "absolute_date"},
    "field_photo": {"category", "ocr_context", "ranging_pole_detected", "north_arrow_detected", "visible_features", "needs_human_review"},
    "stratigraphic_section": {"category", "ocr_labels", "draft_topology", "contradiction_alert", "soil_composition"},
    "wall_drawing": {"category", "total_motifs_detected", "motifs", "superimpositions", "chronological_sequence"},
    "unknown_or_mixed": {"category", "needs_human_review"},
}


def is_valid_bbox(bbox: Any, width_px: int, height_px: int) -> bool:
    if not isinstance(bbox, list) or len(bbox) != 4:
        return False
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in bbox):
        return False
    x1, y1, x2, y2 = bbox
    return 0 <= x1 <= x2 <= width_px and 0 <= y1 <= y2 <= height_px


def _check_all_bboxes(node: Any, path: str, width_px: int, height_px: int, errors: list[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in {"bbox_px", "bounding_box_px", "interface_bbox_px"}:
                if not is_valid_bbox(v, width_px, height_px):
                    errors.append(f"Bounding box outside image dimensions or malformed at {path}.{k}: {v!r}")
            elif k == "polygon_bboxes_px" and isinstance(v, list):
                for idx, box in enumerate(v):
                    if not is_valid_bbox(box, width_px, height_px):
                        errors.append(f"Polygon bbox out of bounds at {path}.{k}[{idx}]: {box!r}")
            else:
                _check_all_bboxes(v, f"{path}.{k}", width_px, height_px, errors)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _check_all_bboxes(item, f"{path}[{idx}]", width_px, height_px, errors)


def validate_guardrails(
    payload: dict[str, Any],
    *,
    expected_category: str,
    width_px: int,
    height_px: int,
    low_ocr_threshold: float = 0.75,
) -> dict[str, Any]:
    """Execute the 5-step validation chain on PDF p. 20:
    1. JSON Schema Validation
    2. Category Consistency Check
    3. Bounding Box Validation
    4. Claim and Evidence Validation
    5. Forbidden Inference Check
    """
    clean = deepcopy(payload)
    checks: dict[str, bool] = {
        "json_schema_validation": True,
        "category_consistency_check": True,
        "bounding_box_validation": True,
        "claim_and_evidence_validation": True,
        "forbidden_inference_check": True,
    }
    violations: list[str] = []
    nullified_or_flagged: list[str] = []

    # Step 1: JSON Schema Validation
    if not isinstance(clean, dict):
        return {
            "status": "flagged_for_review",
            "all_checks_passed": False,
            "checks": {**checks, "json_schema_validation": False},
            "violations": ["Payload is not a JSON object"],
            "nullified_or_flagged": [],
            "payload": clean,
        }

    req_keys = REQUIRED_KEYS_BY_CATEGORY.get(expected_category, {"category"})
    missing = sorted(req_keys - set(clean.keys()))
    if missing:
        checks["json_schema_validation"] = False
        violations.append(f"Missing required schema keys for {expected_category}: {missing}")

    # Step 2: Category Consistency Check
    cat = clean.get("category")
    if cat not in ALLOWED_CATEGORIES or cat != expected_category:
        checks["category_consistency_check"] = False
        violations.append(f"Wrong category schema: payload='{cat}' vs expected='{expected_category}'")

    # Step 3: Bounding Box Validation
    bbox_errors: list[str] = []
    _check_all_bboxes(clean, "payload", width_px, height_px, bbox_errors)
    if bbox_errors:
        checks["bounding_box_validation"] = False
        violations.extend(bbox_errors)

    # Step 4 & 5: Claim/Evidence Grounding + Forbidden Inference Check
    if expected_category == "evidence_image":
        if not clean.get("scale_calibrated") and clean.get("estimated_length_mm") is not None:
            clean["estimated_length_mm"] = None
            nullified_or_flagged.append("nullified_uncalibrated_estimated_length_mm")
        for idx, art in enumerate(clean.get("artifacts", [])):
            if not clean.get("scale_calibrated") and art.get("estimated_length_mm") is not None:
                art["estimated_length_mm"] = None
                art["estimated_width_mm"] = None
                nullified_or_flagged.append(f"nullified_uncalibrated_artifact_mm[{idx}]")
        if clean.get("material_claim") is not None:
            clean["material_claim"] = None
            nullified_or_flagged.append("nullified_unsupported_chemical_composition")
        if clean.get("absolute_date") is not None:
            clean["absolute_date"] = None
            nullified_or_flagged.append("nullified_unsupported_absolute_date")

    elif expected_category == "field_photo":
        ocr_ctx = clean.get("ocr_context", {})
        coords = ocr_ctx.get("ocr_coordinates", [])
        if not isinstance(coords, list):
            checks["claim_and_evidence_validation"] = False
            violations.append("ocr_context.ocr_coordinates must retain extracted OCR bounding boxes")
        has_low_ocr = any(float(c.get("confidence", 0.0)) < low_ocr_threshold for c in coords)
        if not coords or has_low_ocr:
            if not clean.get("needs_human_review"):
                clean["needs_human_review"] = True
                nullified_or_flagged.append("set_needs_human_review_due_to_low_confidence_or_empty_ocr")

    elif expected_category == "stratigraphic_section":
        if clean.get("soil_composition") is not None:
            clean["soil_composition"] = None
            nullified_or_flagged.append("nullified_unsupported_soil_mineralogy")
        if clean.get("contradiction_alert") is not None:
            nullified_or_flagged.append("raised_stratigraphic_contradiction_alert")

    elif expected_category == "wall_drawing":
        if clean.get("chronological_sequence") is not None:
            clean["chronological_sequence"] = None
            nullified_or_flagged.append("nullified_rock_art_chronological_sequence")
        for idx, sup in enumerate(clean.get("superimpositions", [])):
            if sup.get("overlap_method") != "segmented_motif_masks":
                checks["claim_and_evidence_validation"] = False
                violations.append(
                    f"superimpositions[{idx}] must rely on segmented_motif_masks (PDF p. 19 Special Rule)"
                )

    needs_review = bool(
        clean.get("needs_human_review")
        or clean.get("contradiction_alert")
        or expected_category == "unknown_or_mixed"
        or len(violations) > 0
    )
    all_passed = all(checks.values()) and not needs_review
    status = "accepted" if (all(checks.values()) and not needs_review) else "flagged_for_review"

    return {
        "status": status,
        "all_checks_passed": all(checks.values()),
        "needs_human_review": needs_review,
        "checks": checks,
        "violations": violations,
        "nullified_or_flagged": nullified_or_flagged,
        "payload": clean,
    }
