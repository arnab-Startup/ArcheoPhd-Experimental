"""Offline OCR Engine (RapidOCR PP-OCRv4 ONNX + OpenCV Deskewing) & Context Parsers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

ARCHAEO_LINE_PATTERNS = re.compile(
    r"^(?:US\s*\d+|U6\s*\d+|-?u5\d+|Layer\s+[\w-]+|Level\s+[A-Za-z0-9-]+|SETT\s*\d+|T\s*[A-Za-z0-9]+|"
    r"RR\s*\d+|PDA\b.*|SDW\b.*|Figure\s+\d+|Pit\b.*|Channel\b.*|ash\b|oven\b|"
    r"refuse\s+pits?|fire\s+scoop|\d*\s*cm|\d+\s*m|N\d+\s*E\d+)$",
    re.IGNORECASE,
)

SCALE_PATTERN = re.compile(r"(?:\b\d*\s*cm\b|\b\d+\s*mm\b|\b1\s*m\b)", re.IGNORECASE)

_OCR_INSTANCE: RapidOCR | None = None


def _get_rapid_ocr() -> RapidOCR:
    global _OCR_INSTANCE
    if _OCR_INSTANCE is None:
        _OCR_INSTANCE = RapidOCR()
    return _OCR_INSTANCE


def clamp_bbox(bbox: list[int | float], width_px: int, height_px: int) -> list[int]:
    x1, y1, x2, y2 = (int(round(float(v))) for v in bbox)
    x1 = max(0, min(width_px, x1))
    y1 = max(0, min(height_px, y1))
    x2 = max(x1, min(width_px, x2))
    y2 = max(y1, min(height_px, y2))
    return [x1, y1, x2, y2]


def box_iou(a: list[int], b: list[int]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(area_a + area_b - inter)


def _poly_to_bbox(poly: list[list[float]], width_px: int, height_px: int) -> list[int]:
    xs = [pt[0] for pt in poly]
    ys = [pt[1] for pt in poly]
    return clamp_bbox([min(xs), min(ys), max(xs), max(ys)], width_px, height_px)


def run_pass1_ocr(image_path: str | Path, width_px: int, height_px: int) -> dict[str, Any]:
    """Run offline RapidOCR PP-OCRv4 ONNX with automatic upscaling for low-res drawings."""
    path = Path(image_path).resolve()
    img = cv2.imread(str(path))
    if img is None:
        raise FileNotFoundError(f"Could not read image via OpenCV: {path}")

    scale = 2.0 if width_px < 1000 else 1.0
    work = (
        cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        if scale > 1.0
        else img
    )

    ocr = _get_rapid_ocr()
    raw_res, _ = ocr(work)

    deduped: list[dict[str, Any]] = []
    src_name = "rapidocr_onnx_upscale2x" if scale > 1.0 else "rapidocr_onnx_v4"

    for item in raw_res or []:
        poly, text, conf = item
        cleaned = str(text).strip()
        if not cleaned:
            continue
        scaled_poly = [[pt[0] / scale, pt[1] / scale] for pt in poly]
        bbox = _poly_to_bbox(scaled_poly, width_px, height_px)
        conf_val = round(max(0.0, min(1.0, float(conf))), 4)

        token = {
            "text": cleaned,
            "confidence": conf_val,
            "bbox_px": bbox,
            "source": src_name,
            "needs_human_review": conf_val < 0.78,
        }
        dup_idx = next(
            (i for i, existing in enumerate(deduped) if box_iou(existing["bbox_px"], bbox) > 0.65),
            None,
        )
        if dup_idx is None:
            deduped.append(token)
        elif token["confidence"] > deduped[dup_idx]["confidence"]:
            deduped[dup_idx] = token

    scale_labels = [tok for tok in deduped if SCALE_PATTERN.search(tok["text"])]
    return {
        "ocr_engine": "RapidOCR PP-OCRv4 (ONNX, offline)",
        "full_text": " ".join(tok["text"] for tok in deduped),
        "ocr_tokens": deduped,
        "scale_labels": scale_labels,
    }


def batch_precompute_ocr(intakes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Run in-memory RapidOCR across a batch of images."""
    return {
        rec["file_path"]: run_pass1_ocr(rec["file_path"], rec["width_px"], rec["height_px"])
        for rec in intakes
    }


def parse_field_slate_context(ocr_tokens: list[dict[str, Any]]) -> dict[str, Any]:
    """Parse site, trench, layer, and sector identifiers from RapidOCR slate & soil tags."""
    full_text = " | ".join(tok["text"] for tok in ocr_tokens)
    parsed_site = None
    parsed_trench = None
    parsed_layer = None
    parsed_sector = None

    site_match = re.search(
        r"\b(Site\s+\w+|PDA\s+PG\s*\d+|SDW[\s-]+[A-Za-z]+[\s-]+\d+)\b", full_text, re.I
    )
    if site_match:
        parsed_site = re.sub(r"\s+", " ", site_match.group(1)).strip()

    tr_match = re.search(r"\b(?:Tr|Trench)\s*([A-Za-z0-9-]+)\b|\b(T\s*\d+)\b", full_text, re.I)
    if tr_match:
        parsed_trench = (tr_match.group(1) or tr_match.group(2)).strip()

    us_matches = re.findall(r"\bUS\s*(\d{2,4})\b", full_text, re.I)
    if us_matches:
        parsed_layer = ", ".join(f"US {m}" for m in us_matches)
    else:
        layer_match = re.search(r"\b(?:L|Layer)\s*([A-Za-z0-9-]+)\b", full_text, re.I)
        if layer_match:
            parsed_layer = layer_match.group(1).strip()

    sector_match = re.search(r"\b(SETT\s*\d+)\b", full_text, re.I)
    if sector_match:
        parsed_sector = sector_match.group(1).strip()

    avg_conf = (
        round(sum(tok["confidence"] for tok in ocr_tokens) / len(ocr_tokens), 4)
        if ocr_tokens
        else 0.0
    )

    return {
        "raw_text": full_text,
        "parsed_site": parsed_site,
        "parsed_trench": parsed_trench,
        "parsed_layer": parsed_layer,
        "parsed_sector": parsed_sector,
        "ocr_confidence": avg_conf,
        "ocr_coordinates": [
            {"text": tok["text"], "bbox_px": tok["bbox_px"], "confidence": tok["confidence"]}
            for tok in ocr_tokens
        ],
    }
