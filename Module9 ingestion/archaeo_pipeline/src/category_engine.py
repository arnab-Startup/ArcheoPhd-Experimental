"""Stage 2 & Stage 3 — Category Detection Engine, Category Router, and Human Correction Log."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

STRAT_OCR_RE = re.compile(
    r"\b(?:layer|level|stratigraph\w*|excavation|pit|channel|feature|ash|oven|refuse|scoop)\b",
    re.IGNORECASE,
)
FIELD_OCR_RE = re.compile(
    r"\b(?:PDA|SDW|SETT|RR|US|Tr|T\s*\d+|T\s*Io|\d{2}\s+\d{2}\s+\d{2})\b",
    re.IGNORECASE,
)
DIAGRAM_OCR_RE = re.compile(
    r"\b(?:VLM|GUARDRAIL\w*|OCR|JSON|SCHEMA|CLUSTER\w*|VIEWER|PASS\s*[12]|LOCAL\s+CV)\b",
    re.IGNORECASE,
)

ROUTING_TABLE = {
    "evidence_image": {
        "routing_decision": "evidence_processing_pipeline",
        "pass1_tools": ["foreground_masking", "artifact_segmentation", "scale_bar_detection"],
        "pass2_focus": "morphology, vessel_parts, surface_treatments, dominant_colors, taphonomy_flags",
        "guardrail_rules": ["no_visual_provenance", "no_chemical_composition", "no_absolute_dates", "scale_calibration_gate"],
    },
    "field_photo": {
        "routing_decision": "field_photo_processing_pipeline",
        "pass1_tools": ["field_slate_ocr", "ranging_pole_detection", "north_arrow_detection"],
        "pass2_focus": "visible_features, excavation_context",
        "guardrail_rules": ["unreadable_slate_triggers_review", "no_unsupported_feature_interpretations", "context_priority_retrieval"],
    },
    "stratigraphic_section": {
        "routing_decision": "stratigraphy_processing_pipeline",
        "pass1_tools": ["polygon_segmentation", "label_ocr", "written_report_comparison"],
        "pass2_focus": "draft_topology_ABOVE_BELOW_CUTS",
        "guardrail_rules": ["no_soil_mineralogy_claims", "boundary_based_topology", "flag_report_contradictions"],
    },
    "wall_drawing": {
        "routing_decision": "rock_art_processing_pipeline",
        "pass1_tools": ["contrast_enhancement", "decorrelation_stretch", "motif_segmentation"],
        "pass2_focus": "closed_vocabulary_motif_classification, physical_mask_overlap",
        "guardrail_rules": ["no_cultural_period_claims", "no_chronology_from_overlap", "mask_overlap_analysis"],
    },
    "unknown_or_mixed": {
        "routing_decision": "human_review_queue",
        "pass1_tools": ["ocr_extraction_only"],
        "pass2_focus": "flag_for_human_triage",
        "guardrail_rules": ["require_human_category_assignment"],
    },
}


def extract_visual_features(image_path: str | Path) -> dict[str, float]:
    with Image.open(image_path) as img:
        arr = np.asarray(img.convert("RGB"), dtype=np.float32)

    border = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
    bg_rgb = np.median(border, axis=0)
    bg_dist = np.linalg.norm(arr - bg_rgb, axis=2)
    border_dist = np.linalg.norm(border - bg_rgb, axis=1)

    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    gray = arr.mean(axis=2)

    gx = float(np.abs(np.diff(gray, axis=1)).mean())
    gy = float(np.abs(np.diff(gray, axis=0)).mean())

    return {
        "border_std": float(border_dist.std()),
        "fg_ratio": float(np.mean(bg_dist > 35.0)),
        "white_ratio": float(np.mean((mn > 225.0) & ((mx - mn) < 25.0))),
        "black_ratio": float(np.mean(mx < 25.0)),
        "mean_sat": float(sat.mean()),
        "mean_grad": float((gx + gy) / 2.0),
        "warm_pigment_ratio": float(np.mean((arr[:, :, 0] > arr[:, :, 2] + 25.0) & (sat > 0.22))),
        "bright_white_patch_ratio": float(np.mean((mn > 215.0) & ((mx - mn) < 30.0))),
    }


def _softmax(scores: dict[str, float]) -> dict[str, float]:
    max_s = max(scores.values())
    exps = {k: math.exp(v - max_s) for k, v in scores.items()}
    total = sum(exps.values()) or 1.0
    return {k: round(v / total, 4) for k, v in exps.items()}


def detect_category_and_route(
    image_path: str | Path,
    ocr_result: dict[str, Any],
    *,
    confidence_threshold: float = 0.55,
    min_margin: float = 0.12,
) -> dict[str, Any]:
    """Classify archaeological image category and return Stage 2 + Stage 3 routing decision."""
    feats = extract_visual_features(image_path)
    full_text = str(ocr_result.get("full_text", ""))
    ocr_count = len(ocr_result.get("ocr_tokens") or [])
    scale_count = len(ocr_result.get("scale_labels") or [])

    strat_hits = len(STRAT_OCR_RE.findall(full_text))
    field_hits = len(FIELD_OCR_RE.findall(full_text))
    diagram_hits = len(DIAGRAM_OCR_RE.findall(full_text))

    scores = {
        "evidence_image": 0.0,
        "field_photo": 0.0,
        "stratigraphic_section": 0.0,
        "wall_drawing": 0.0,
    }

    if feats["border_std"] < 24.0:
        scores["evidence_image"] += 2.2
    if feats["mean_grad"] < 4.5:
        scores["evidence_image"] += 1.8
    if 0.10 <= feats["fg_ratio"] <= 0.55 and feats["white_ratio"] < 0.20:
        scores["evidence_image"] += 1.4
    if feats["black_ratio"] > 0.45:
        scores["evidence_image"] += 1.4
    if scale_count > 0 and strat_hits == 0 and field_hits == 0:
        scores["evidence_image"] += 1.1

    if feats["border_std"] < 3.0 and feats["white_ratio"] > 0.20:
        scores["stratigraphic_section"] += 2.0
    if strat_hits >= 2:
        scores["stratigraphic_section"] += 3.2
    elif strat_hits == 1:
        scores["stratigraphic_section"] += 1.4
    if diagram_hits >= 2 and strat_hits == 0:
        scores["stratigraphic_section"] -= 3.0

    if feats["border_std"] >= 24.0:
        scores["field_photo"] += 1.1
    if feats["mean_grad"] >= 5.0:
        scores["field_photo"] += 0.9
    if field_hits >= 2:
        scores["field_photo"] += 3.2
    elif field_hits == 1 or (ocr_count >= 2 and strat_hits == 0 and diagram_hits == 0):
        scores["field_photo"] += 2.0
    if feats["bright_white_patch_ratio"] > 0.004 and feats["white_ratio"] < 0.20:
        scores["field_photo"] += 0.9

    if feats["border_std"] >= 24.0 and feats["mean_grad"] >= 5.0:
        scores["wall_drawing"] += 1.4
    if ocr_count == 0 and feats["mean_grad"] >= 5.0:
        scores["wall_drawing"] += 2.4
    if feats["warm_pigment_ratio"] >= 0.40 and feats["white_ratio"] < 0.01:
        scores["wall_drawing"] += 1.5
    if field_hits > 0 or strat_hits > 0 or diagram_hits > 0:
        scores["wall_drawing"] -= 2.5

    probs = _softmax(scores)
    ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    top_cat, top_prob = ranked[0]
    second_prob = ranked[1][1]
    margin = round(top_prob - second_prob, 4)

    abstained = top_prob < confidence_threshold or margin < min_margin or diagram_hits >= 2
    predicted_category = "unknown_or_mixed" if abstained else top_cat
    confidence = round(min(top_prob, 0.49), 4) if abstained else top_prob
    route_spec = ROUTING_TABLE[predicted_category]

    return {
        "predicted_category": predicted_category,
        "confidence": confidence,
        "routing_decision": route_spec["routing_decision"],
        "needs_human_review": abstained,
        "category_probabilities": probs,
        "top_margin": margin,
        "route_config": route_spec,
        "features": {k: round(v, 4) for k, v in feats.items()},
    }


def record_human_correction(
    *,
    image_id: str,
    file_path: str,
    predicted_category: str,
    corrected_category: str,
    notes: str = "",
    log_path: str | Path = "archaeo_pipeline/outputs/human_corrections.jsonl",
) -> dict[str, Any]:
    """Append human review correction to labelled feedback log for classifier retraining (PDF p. 5)."""
    valid_targets = set(ROUTING_TABLE.keys())
    if corrected_category not in valid_targets:
        raise ValueError(f"Invalid corrected_category '{corrected_category}'. Allowed: {sorted(valid_targets)}")

    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "image_id": image_id,
        "file_path": file_path,
        "predicted_category": predicted_category,
        "corrected_category": corrected_category,
        "notes": notes,
    }
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry
