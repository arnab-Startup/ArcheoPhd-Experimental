"""Stage 4 — Pass 1 Deterministic Processing (OpenCV, scikit-image, NetworkX)."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

import cv2
import networkx as nx
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.feature import peak_local_max
from skimage.segmentation import watershed

from .ocr_engine import clamp_bbox, parse_field_slate_context


def _bbox_from_mask(mask: np.ndarray) -> list[int]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return [0, 0, 0, 0]
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def _boxes_overlap(a: list[int], b: list[int], pad: int = 4) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _point_in_bbox(px: float, py: float, bbox: list[int], pad: int = 0) -> bool:
    return (bbox[0] - pad) <= px <= (bbox[2] + pad) and (bbox[1] - pad) <= py <= (bbox[3] + pad)


def _principal_axes_px(mask: np.ndarray) -> tuple[float, float]:
    ys, xs = np.nonzero(mask)
    if len(xs) < 4:
        return 0.0, 0.0
    pts = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])
    centered = pts - pts.mean(axis=0, keepdims=True)
    cov = np.cov(centered, rowvar=False)
    _, eigvecs = np.linalg.eigh(cov)
    proj = centered @ eigvecs
    spans = proj.max(axis=0) - proj.min(axis=0)
    return round(float(max(spans)), 2), round(float(min(spans)), 2)


def _dominant_color_profile(rgb_arr: np.ndarray, mask: np.ndarray) -> str:
    pixels = rgb_arr[mask]
    if len(pixels) == 0:
        return "unknown"
    r, g, b = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    dark_frac = float(np.mean((r < 65) & (g < 65) & (b < 65)))
    red_frac = float(np.mean((r > b + 35) & (r > 105) & (g < r * 0.85)))
    brown_frac = float(np.mean((r > b + 15) & (r >= 70) & (r <= 170) & (g >= 45)))
    pale_frac = float(np.mean((r > 175) & (g > 170) & (b > 165)))

    if red_frac > 0.25 and (dark_frac > 0.12 or pale_frac > 0.18):
        return "red_and_black" if dark_frac > 0.12 else "red_and_pale"
    if red_frac > 0.30:
        return "terracotta_red"
    if brown_frac > 0.35:
        return "brown_earthenware"
    if dark_frac > 0.50:
        return "dark_charcoal_or_greyware"
    if pale_frac > 0.50:
        return "pale_buff_or_limestone"
    return "mixed_earthen_tones"


# ---------------------------------------------------------------------------
# Category 1 — Evidence Images (OpenCV + ArUco/Scale-Bar Gate)
# ---------------------------------------------------------------------------
def _detect_aruco_markers(gray_u8: np.ndarray) -> list[dict[str, Any]]:
    """Detect optional ArUco calibration markers via OpenCV."""
    try:
        aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        detector = cv2.aruco.ArucoDetector(aruco_dict, cv2.aruco.DetectorParameters())
        corners, ids, _ = detector.detectMarkers(gray_u8)
    except Exception:
        return []
    found = []
    if ids is not None:
        for i, marker_id in enumerate(ids.flatten()):
            pts = corners[i][0]
            found.append(
                {
                    "marker_id": int(marker_id),
                    "bbox_px": [
                        int(pts[:, 0].min()),
                        int(pts[:, 1].min()),
                        int(pts[:, 0].max()),
                        int(pts[:, 1].max()),
                    ],
                }
            )
    return found


def _try_calibrate_alternating_scale_bar(
    arr: np.ndarray,
    scale_bbox: list[int],
    ocr_tokens: list[dict[str, Any]],
) -> dict[str, Any]:
    x1, y1, x2, y2 = scale_bbox
    crop = arr[y1:y2, x1:x2].mean(axis=2)
    ch, cw = crop.shape
    if ch < 20 or cw < 60:
        return {"calibrated": False, "px_per_mm": None, "reason": "scale_crop_too_small"}

    has_cm_label = any(
        _boxes_overlap(scale_bbox, tok["bbox_px"], pad=14) and "cm" in tok["text"].lower()
        for tok in ocr_tokens
    )
    if not has_cm_label:
        return {"calibrated": False, "px_per_mm": None, "reason": "no_confirmed_cm_unit_label"}

    best_blocks: list[float] | None = None
    best_cv = float("inf")
    margin_x = min(10, cw // 10)
    for y0 in range(max(4, ch // 10), max(8, int(ch * 0.7)), 4):
        band = crop[y0 : min(ch, y0 + 5), margin_x : cw - margin_x]
        if band.size == 0:
            continue
        binary = (band.mean(axis=0) > 128.0).astype(int)
        transitions = np.where(np.diff(binary) != 0)[0]
        if len(transitions) < 5:
            continue
        diffs = np.diff(transitions).astype(float)
        major_bars = diffs[diffs >= max(20.0, cw * 0.08)]
        if len(major_bars) == 5:
            cv = float(major_bars.std() / max(1e-6, major_bars.mean()))
            if cv < 0.08 and cv < best_cv:
                best_cv = cv
                best_blocks = major_bars.tolist()

    if best_blocks is None:
        return {"calibrated": False, "px_per_mm": None, "reason": "alternating_blocks_not_verified"}

    px_per_mm = sum(best_blocks) / 50.0
    return {
        "calibrated": True,
        "px_per_mm": round(px_per_mm, 4),
        "block_widths_px": [round(b, 1) for b in best_blocks],
        "block_width_cv": round(best_cv, 4),
        "assumed_bar_length_mm": 50.0,
    }


def _process_evidence_pass1(
    arr: np.ndarray,
    ocr_result: dict[str, Any],
    width_px: int,
    height_px: int,
) -> dict[str, Any]:
    border = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
    bg_rgb = np.median(border, axis=0)
    border_std = float(np.linalg.norm(border - bg_rgb, axis=1).std())
    dist = np.linalg.norm(arr - bg_rgb, axis=2)

    thresh = max(30.0, min(68.0, border_std * 2.2 + 24.0))
    fg_u8 = ((dist > thresh).astype(np.uint8)) * 255
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_u8 = cv2.morphologyEx(fg_u8, cv2.MORPH_CLOSE, k5)
    fg = ndimage.binary_fill_holes(fg_u8 > 0)
    fg = cv2.morphologyEx((fg.astype(np.uint8) * 255), cv2.MORPH_OPEN, k3) > 0

    labeled, num = ndimage.label(fg)
    min_area = max(350, int(0.004 * width_px * height_px))
    scale_ocr_boxes = [tok["bbox_px"] for tok in ocr_result.get("scale_labels", [])]
    all_ocr = ocr_result.get("ocr_tokens", [])

    raw_components = []
    for cid in range(1, num + 1):
        m = labeled == cid
        area = int(m.sum())
        if area < min_area:
            continue
        raw_components.append((area, clamp_bbox(_bbox_from_mask(m), width_px, height_px), m))
    raw_components.sort(key=lambda item: item[1][0])

    artifacts: list[dict[str, Any]] = []
    scale_references: list[dict[str, Any]] = []
    calibrated_px_per_mm: float | None = None

    for area, bbox, comp_mask in raw_components:
        bw, bh = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        aspect = max(bw / bh, bh / bw)
        fill_ratio = area / float(bw * bh)

        overlaps_scale_ocr = any(_boxes_overlap(bbox, sb, pad=12) for sb in scale_ocr_boxes)
        overlaps_any_ocr = any(_boxes_overlap(bbox, tok["bbox_px"], pad=6) for tok in all_ocr)
        crop_gray = arr[bbox[1] : bbox[3], bbox[0] : bbox[2]].mean(axis=2)
        sat_crop = (
            arr[bbox[1] : bbox[3], bbox[0] : bbox[2]].max(axis=2)
            - arr[bbox[1] : bbox[3], bbox[0] : bbox[2]].min(axis=2)
        )
        is_scale = (
            overlaps_scale_ocr
            or (overlaps_any_ocr and aspect >= 3.0 and fill_ratio > 0.65)
            or (
                aspect >= 2.8
                and fill_ratio > 0.72
                and float(np.mean(sat_crop < 35.0)) > 0.75
                and float(np.mean((crop_gray < 45) | (crop_gray > 205))) > 0.45
            )
        )

        if is_scale:
            cal = _try_calibrate_alternating_scale_bar(arr, bbox, all_ocr)
            if cal["calibrated"] and calibrated_px_per_mm is None:
                calibrated_px_per_mm = float(cal["px_per_mm"])
            scale_references.append(
                {
                    "scale_id": f"scale_{len(scale_references) + 1:03d}",
                    "bbox_px": bbox,
                    "calibration": cal,
                    "ocr_labels": [tok for tok in all_ocr if _boxes_overlap(bbox, tok["bbox_px"], pad=12)],
                }
            )
        else:
            major_px, minor_px = _principal_axes_px(comp_mask)
            artifacts.append(
                {
                    "artifact_id": f"art_{len(artifacts) + 1:03d}",
                    "bounding_box_px": bbox,
                    "mask_area_px": area,
                    "major_axis_px": major_px,
                    "minor_axis_px": minor_px,
                    "dominant_color_profile": _dominant_color_profile(arr, comp_mask),
                    "confidence": 0.90 if area > 0.02 * width_px * height_px else 0.75,
                }
            )

    for art in artifacts:
        if calibrated_px_per_mm:
            art["estimated_length_mm"] = round(art["major_axis_px"] / calibrated_px_per_mm, 2)
            art["estimated_width_mm"] = round(art["minor_axis_px"] / calibrated_px_per_mm, 2)
        else:
            art["estimated_length_mm"] = None
            art["estimated_width_mm"] = None

    gray_u8 = np.clip(arr.mean(axis=2), 0, 255).astype(np.uint8)
    aruco_markers = _detect_aruco_markers(gray_u8)

    return {
        "scale_bar_detected": len(scale_references) > 0,
        "scale_calibrated": calibrated_px_per_mm is not None,
        "px_per_mm": calibrated_px_per_mm,
        "aruco_markers": aruco_markers,
        "artifacts": artifacts,
        "scale_references": scale_references,
        "ocr_tokens": all_ocr,
    }


# ---------------------------------------------------------------------------
# Category 2 — Field Excavation Photos (OpenCV HSV Ranging Poles + RapidOCR)
# ---------------------------------------------------------------------------
FIELD_SLATE_RE = re.compile(
    r"\b(?:PDA|SDW|SETT|20\d{2}|230904|2777|52005AB|T\d+)\b", re.IGNORECASE
)


def _detect_ranging_poles_hsv(arr: np.ndarray, width_px: int, height_px: int) -> list[dict[str, Any]]:
    rgb_u8 = np.clip(arr, 0, 255).astype(np.uint8)
    hsv = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2HSV)
    red1 = cv2.inRange(hsv, np.array([0, 90, 70]), np.array([12, 255, 255]))
    red2 = cv2.inRange(hsv, np.array([165, 90, 70]), np.array([180, 255, 255]))
    red_mask = (red1 | red2) > 0
    white_mask = (hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 190)

    red_dil = ndimage.binary_dilation(red_mask, structure=np.ones((7, 7)))
    combined = red_mask | (white_mask & ndimage.binary_dilation(red_dil, iterations=6))
    combined = ndimage.binary_closing(combined, structure=np.ones((5, 5)))
    labeled, n = ndimage.label(combined)

    poles: list[dict[str, Any]] = []
    min_area = max(400, int(0.0005 * width_px * height_px))
    for cid in range(1, n + 1):
        m = labeled == cid
        if int(m.sum()) < min_area:
            continue
        if int((m & red_mask).sum()) < 100 or int((m & white_mask).sum()) < 100:
            continue
        bbox = clamp_bbox(_bbox_from_mask(m), width_px, height_px)
        bw, bh = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
        if max(bw / bh, bh / bw) < 3.5:
            continue
        poles.append({"pole_id": f"pole_{len(poles) + 1:03d}", "bbox_px": bbox, "confidence": 0.78})
    return poles


def _process_field_photo_pass1(
    arr: np.ndarray,
    ocr_result: dict[str, Any],
    width_px: int,
    height_px: int,
) -> dict[str, Any]:
    tokens = ocr_result.get("ocr_tokens", [])
    signboard_lines = [tok for tok in tokens if FIELD_SLATE_RE.search(tok["text"])]
    context_tags = [tok for tok in tokens if not FIELD_SLATE_RE.search(tok["text"])]

    signboards: list[dict[str, Any]] = []
    if signboard_lines:
        clusters: list[list[dict[str, Any]]] = []
        for line in sorted(signboard_lines, key=lambda x: (x["bbox_px"][1], x["bbox_px"][0])):
            lx1, ly1, lx2, ly2 = line["bbox_px"]
            placed = False
            for cl in clusters:
                cx1 = min(i["bbox_px"][0] for i in cl)
                cy1 = min(i["bbox_px"][1] for i in cl)
                cx2 = max(i["bbox_px"][2] for i in cl)
                cy2 = max(i["bbox_px"][3] for i in cl)
                if not (lx2 + 80 < cx1 or cx2 + 80 < lx1 or ly2 + 80 < cy1 or cy2 + 80 < ly1):
                    cl.append(line)
                    placed = True
                    break
            if not placed:
                clusters.append([line])

        rem_tags: list[dict[str, Any]] = []
        for tag in context_tags:
            tx1, ty1, tx2, ty2 = tag["bbox_px"]
            absorbed = False
            for cl in clusters:
                cx1 = min(i["bbox_px"][0] for i in cl)
                cy1 = min(i["bbox_px"][1] for i in cl)
                cx2 = max(i["bbox_px"][2] for i in cl)
                cy2 = max(i["bbox_px"][3] for i in cl)
                if not (tx2 + 35 < cx1 or cx2 + 35 < tx1 or ty2 + 45 < cy1 or cy2 + 45 < ty1):
                    cl.append(tag)
                    absorbed = True
                    break
            if not absorbed:
                rem_tags.append(tag)
        context_tags = rem_tags

        for idx, cl in enumerate(clusters, start=1):
            cl.sort(key=lambda item: (item["bbox_px"][1], item["bbox_px"][0]))
            bbox = clamp_bbox(
                [
                    min(i["bbox_px"][0] for i in cl),
                    min(i["bbox_px"][1] for i in cl),
                    max(i["bbox_px"][2] for i in cl),
                    max(i["bbox_px"][3] for i in cl),
                ],
                width_px,
                height_px,
            )
            signboards.append(
                {
                    "signboard_id": f"slate_{idx:03d}",
                    "raw_text": " | ".join(i["text"] for i in cl),
                    "bbox_px": bbox,
                    "confidence": round(sum(i["confidence"] for i in cl) / len(cl), 4),
                    "needs_human_review": any(i["needs_human_review"] for i in cl),
                    "lines": cl,
                }
            )

    poles = _detect_ranging_poles_hsv(arr, width_px, height_px)
    ocr_context = parse_field_slate_context(tokens)

    return {
        "ocr_context": ocr_context,
        "signboards": signboards,
        "context_tags": context_tags,
        "ranging_pole_detected": len(poles) > 0,
        "ranging_poles": poles,
        "north_arrow_detected": False,
        "ocr_tokens": tokens,
    }


# ---------------------------------------------------------------------------
# Category 3 — Stratigraphic Section Drawings + NetworkX Harris Matrix DAG
# ---------------------------------------------------------------------------
SECTION_HEADER_RE = re.compile(
    r"^(?:Figure\s+\d+|Profile\b.*|East\s+Wall\b.*|N\d+\s*E\d+|\d*\s*cm|\d+\s*m|M\d+|Bottom\b.*)$",
    re.IGNORECASE,
)
CUT_KEYWORD_RE = re.compile(r"\b(?:pit|cut|channel|scoop|oven|trench|intrus)\b", re.IGNORECASE)
REPORT_REL_RE = re.compile(
    r"\b([A-Za-z0-9_ -]{2,30}?)\s+(cuts|is\s+above|lies\s+above|overlies|is\s+below|lies\s+below|underlies)\s+([A-Za-z0-9_ -]{2,30})",
    re.IGNORECASE,
)


def _normalize_unit_label(raw: str) -> str:
    txt = re.sub(r"\s+", " ", raw.strip())
    txt = re.sub(r"^La\s*er\b", "Layer", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\bLayer\s+I-", "Layer 1-", txt, flags=re.IGNORECASE)
    return txt


def build_harris_matrix_dag(
    contexts: list[dict[str, Any]],
    draft_topology: list[dict[str, Any]],
    graphml_path: Path | None = None,
) -> dict[str, Any]:
    """Construct a NetworkX Directed Acyclic Graph (Harris Matrix) and export GraphML."""
    g = nx.DiGraph()
    for ctx in contexts:
        g.add_node(ctx["context_id"], unit_type=ctx["unit_type"])

    for edge in draft_topology:
        subj, pred, obj = edge["subject"], edge["predicate"], edge["object"]
        # Directed chronological flow: earlier/lower -> later/upper or cut
        if pred in {"ABOVE", "CUTS"}:
            g.add_edge(obj, subj, relation=pred, contact_pixels=edge.get("contact_pixels", 0))
        elif pred == "BELOW":
            g.add_edge(subj, obj, relation=pred, contact_pixels=edge.get("contact_pixels", 0))

    is_acyclic = nx.is_directed_acyclic_graph(g)
    cycles = [list(c) for c in nx.simple_cycles(g)] if not is_acyclic else []
    topo_order = list(nx.topological_sort(g)) if is_acyclic else []

    out_path_str = None
    if graphml_path is not None:
        graphml_path.parent.mkdir(parents=True, exist_ok=True)
        nx.write_graphml(g, str(graphml_path))
        out_path_str = str(graphml_path)

    return {
        "node_count": g.number_of_nodes(),
        "edge_count": g.number_of_edges(),
        "is_acyclic": is_acyclic,
        "cycles": cycles,
        "topological_order_early_to_late": topo_order,
        "graphml_path": out_path_str,
    }


def compare_topology_with_field_report(
    draft_topology: list[dict[str, Any]],
    field_report_text: str | None,
) -> dict[str, Any] | None:
    if not field_report_text or not field_report_text.strip():
        return None

    report_claims: list[tuple[str, str, str]] = []
    for match in REPORT_REL_RE.finditer(field_report_text):
        subj = _normalize_unit_label(match.group(1))
        rel_raw = match.group(2).lower()
        obj = _normalize_unit_label(match.group(3))
        pred = "CUTS" if "cuts" in rel_raw else ("ABOVE" if ("above" in rel_raw or "overlies" in rel_raw) else "BELOW")
        report_claims.append((subj, pred, obj))

    if not report_claims:
        return None

    conflicts: list[dict[str, Any]] = []
    for r_subj, r_pred, r_obj in report_claims:
        rs = re.sub(r"[\s-]+", "", r_subj.lower())
        ro = re.sub(r"[\s-]+", "", r_obj.lower())
        for edge in draft_topology:
            ds = re.sub(r"[\s-]+", "", str(edge["subject"]).lower())
            dp = str(edge["predicate"]).upper()
            do = re.sub(r"[\s-]+", "", str(edge["object"]).lower())
            same_pair = (rs in ds or ds in rs) and (ro in do or do in ro)
            swapped_pair = (rs in do or do in rs) and (ro in ds or ds in ro)
            if (same_pair and r_pred != dp) or (
                swapped_pair
                and (
                    (r_pred == "ABOVE" and dp == "ABOVE")
                    or (r_pred == "BELOW" and dp == "BELOW")
                    or (r_pred == "CUTS" and dp == "CUTS")
                )
            ):
                conflicts.append(
                    {
                        "drawing_relation": f"{edge['subject']} {dp} {edge['object']}",
                        "report_relation": f"{r_subj} {r_pred} {r_obj}",
                        "interface_bbox_px": edge["interface_bbox_px"],
                    }
                )

    if not conflicts:
        return None

    return {
        "flag": True,
        "status": "disagreement_detected_requires_human_review",
        "conflicts": conflicts,
    }


def _process_stratigraphy_pass1(
    image_path: Path,
    arr: np.ndarray,
    ocr_result: dict[str, Any],
    width_px: int,
    height_px: int,
    *,
    harris_dir: Path | None = None,
    field_report_text: str | None = None,
) -> dict[str, Any]:
    gray = arr.mean(axis=2)
    sx = ndimage.sobel(gray, axis=1)
    sy = ndimage.sobel(gray, axis=0)
    grad = np.hypot(sx, sy)
    blur = ndimage.gaussian_filter(gray, sigma=5.0)
    boundaries = (grad > 110.0) | ((blur - gray) > 25.0)
    boundaries = ndimage.binary_closing(boundaries, structure=np.ones((3, 3)))
    interiors = ~boundaries

    labeled, num = ndimage.label(interiors)
    border_labels = (
        set(np.unique(labeled[0, :]))
        | set(np.unique(labeled[-1, :]))
        | set(np.unique(labeled[:, 0]))
        | set(np.unique(labeled[:, -1]))
    )

    min_area = max(200, int(0.0015 * width_px * height_px))
    polygons: list[dict[str, Any]] = []
    poly_masks: dict[str, np.ndarray] = {}

    for cid in range(1, num + 1):
        if cid in border_labels:
            continue
        m = labeled == cid
        area = int(m.sum())
        if area < min_area:
            continue
        bbox = clamp_bbox(_bbox_from_mask(m), width_px, height_px)
        ys, xs = np.nonzero(m)
        pid = f"poly_{len(polygons) + 1:03d}"
        poly_masks[pid] = m
        polygons.append(
            {
                "polygon_id": pid,
                "bbox_px": bbox,
                "area_px": area,
                "centroid_px": [round(float(xs.mean()), 1), round(float(ys.mean()), 1)],
                "matched_labels": [],
            }
        )

    unit_tokens = [
        tok for tok in ocr_result.get("ocr_tokens", []) if not SECTION_HEADER_RE.search(tok["text"])
    ]
    for tok in unit_tokens:
        bx1, by1, bx2, by2 = tok["bbox_px"]
        tcx, tcy = (bx1 + bx2) / 2.0, (by1 + by2) / 2.0
        best_poly = None
        best_dist = float("inf")
        for poly in polygons:
            if _point_in_bbox(tcx, tcy, poly["bbox_px"], pad=2):
                px = int(min(width_px - 1, max(0, round(tcx))))
                py = int(min(height_px - 1, max(0, round(tcy))))
                if poly_masks[poly["polygon_id"]][py, px]:
                    best_poly = poly
                    break
                d = math.hypot(tcx - poly["centroid_px"][0], tcy - poly["centroid_px"][1])
                if d < best_dist:
                    best_dist = d
                    best_poly = poly
        if best_poly is None:
            for poly in polygons:
                d = math.hypot(tcx - poly["centroid_px"][0], tcy - poly["centroid_px"][1])
                if d < max(45.0, 0.06 * width_px) and d < best_dist:
                    best_dist = d
                    best_poly = poly
        if best_poly is not None:
            best_poly["matched_labels"].append(tok)

    contexts_by_key: dict[str, dict[str, Any]] = {}
    for idx, poly in enumerate(polygons, start=1):
        if poly["matched_labels"]:
            best_tok = max(poly["matched_labels"], key=lambda t: t["confidence"])
            norm = _normalize_unit_label(best_tok["text"])
            label_bbox = best_tok["bbox_px"]
            label_conf = best_tok["confidence"]
        else:
            norm = f"UNLABELLED_REGION_{idx:02d}"
            label_bbox = poly["bbox_px"]
            label_conf = 0.45

        key = norm.lower()
        entry = contexts_by_key.setdefault(
            key,
            {
                "context_id": norm,
                "unit_type": "intrusive_cut" if CUT_KEYWORD_RE.search(norm) else "layer_deposit",
                "polygon_ids": [],
                "polygon_bboxes_px": [],
                "label_bbox_px": label_bbox,
                "label_confidence": label_conf,
            },
        )
        entry["polygon_ids"].append(poly["polygon_id"])
        entry["polygon_bboxes_px"].append(poly["bbox_px"])

    dilated = {
        pid: ndimage.binary_dilation(mask, structure=np.ones((7, 7))) for pid, mask in poly_masks.items()
    }
    poly_lookup = {p["polygon_id"]: p for p in polygons}
    poly_to_ctx = {pid: c["context_id"] for c in contexts_by_key.values() for pid in c["polygon_ids"]}

    seen_edges: set[tuple[str, str, str]] = set()
    draft_topology: list[dict[str, Any]] = []
    pids = list(poly_masks.keys())
    for i in range(len(pids)):
        for j in range(i + 1, len(pids)):
            pa_id, pb_id = pids[i], pids[j]
            ca, cb = poly_to_ctx[pa_id], poly_to_ctx[pb_id]
            if ca == cb:
                continue
            touch_px = int((dilated[pa_id] & poly_masks[pb_id]).sum())
            if touch_px < 12:
                continue
            pa, pb = poly_lookup[pa_id], poly_lookup[pb_id]
            dy = pb["centroid_px"][1] - pa["centroid_px"][1]
            if CUT_KEYWORD_RE.search(ca):
                subj, pred, obj = ca, "CUTS", cb
            elif CUT_KEYWORD_RE.search(cb):
                subj, pred, obj = cb, "CUTS", ca
            elif dy > 10:
                subj, pred, obj = ca, "ABOVE", cb
            elif dy < -10:
                subj, pred, obj = cb, "ABOVE", ca
            else:
                subj, pred, obj = ca, "BELOW" if dy < 0 else "ABOVE", cb

            edge_key = (subj, pred, obj)
            if edge_key in seen_edges:
                continue
            seen_edges.add(edge_key)
            inter_box = clamp_bbox(
                _bbox_from_mask(dilated[pa_id] & dilated[pb_id]), width_px, height_px
            )
            draft_topology.append(
                {
                    "subject": subj,
                    "predicate": pred,
                    "object": obj,
                    "interface_bbox_px": inter_box,
                    "contact_pixels": touch_px,
                }
            )

    contexts_list = list(contexts_by_key.values())
    graphml_out = (harris_dir / f"{image_path.stem}_harris.graphml") if harris_dir else None
    harris_dag = build_harris_matrix_dag(contexts_list, draft_topology, graphml_out)

    ocr_labels = [
        {"label": ctx["context_id"], "bbox_px": ctx["label_bbox_px"], "confidence": ctx["label_confidence"]}
        for ctx in contexts_list
        if not ctx["context_id"].startswith("UNLABELLED_")
    ]
    contradiction_alert = compare_topology_with_field_report(draft_topology, field_report_text)
    if not harris_dag["is_acyclic"]:
        contradiction_alert = contradiction_alert or {
            "flag": True,
            "status": "stratigraphic_cycle_detected_in_harris_dag",
            "cycles": harris_dag["cycles"],
        }

    return {
        "ocr_labels": ocr_labels,
        "segmented_polygons": contexts_list,
        "draft_topology": draft_topology,
        "harris_dag": harris_dag,
        "harris_graphml_path": harris_dag["graphml_path"],
        "contradiction_alert": contradiction_alert,
        "ocr_tokens": ocr_result.get("ocr_tokens", []),
    }


# ---------------------------------------------------------------------------
# Category 4 — Rock Art (Multi-Channel DStretch + Watershed Instance Splitting)
# ---------------------------------------------------------------------------
def _pca_stretch(arr_3ch: np.ndarray, scale_std: float = 55.0) -> np.ndarray:
    flat = arr_3ch.reshape(-1, 3).astype(np.float64)
    centered = flat - flat.mean(axis=0, keepdims=True)
    cov = np.cov(centered, rowvar=False)
    eigvals, eigvecs = np.linalg.eigh(cov)
    inv_sqrt = np.diag(1.0 / np.sqrt(np.maximum(eigvals, 1e-6)))
    stretched = centered @ (eigvecs @ inv_sqrt @ eigvecs.T * scale_std) + 128.0
    return np.clip(stretched, 0, 255).astype(np.uint8).reshape(arr_3ch.shape)


def compute_dstretch_channels(arr: np.ndarray) -> dict[str, np.ndarray]:
    """Compute PCA, YRE (red ochre), and YBK (dark/charcoal) decorrelation stretch channels."""
    rgb_u8 = np.clip(arr, 0, 255).astype(np.uint8)
    pca = _pca_stretch(rgb_u8)

    yuv = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2YUV).astype(np.float32)
    yuv_stretched = _pca_stretch(yuv, scale_std=58.0)
    yre = cv2.cvtColor(yuv_stretched, cv2.COLOR_YUV2RGB)

    lab = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_stretched = _pca_stretch(lab, scale_std=52.0)
    ybk = cv2.cvtColor(lab_stretched, cv2.COLOR_LAB2RGB)

    return {"pca": pca, "yre": yre, "ybk": ybk}


def _process_wall_drawing_pass1(
    image_path: Path,
    arr: np.ndarray,
    width_px: int,
    height_px: int,
    enhanced_dir: Path | None = None,
) -> dict[str, Any]:
    channels = compute_dstretch_channels(arr)
    enhanced_channels: dict[str, str] = {}
    enhanced_path_str: str | None = None
    if enhanced_dir is not None:
        enhanced_dir.mkdir(parents=True, exist_ok=True)
        for ch_name, ch_img in channels.items():
            out_img = enhanced_dir / f"{image_path.stem}_decorr_{ch_name}.png"
            Image.fromarray(ch_img).save(out_img)
            enhanced_channels[ch_name] = str(out_img)
        enhanced_path_str = enhanced_channels.get("pca")

    decorr_f = channels["pca"].astype(np.float32)
    rock_med = np.median(arr.reshape(-1, 3), axis=0)
    orig_red = np.maximum(
        0.0,
        (arr[:, :, 0] - rock_med[0]) - 0.5 * ((arr[:, :, 1] - rock_med[1]) + (arr[:, :, 2] - rock_med[2])),
    )
    dec_red = np.maximum(0.0, decorr_f[:, :, 0] - 0.5 * (decorr_f[:, :, 1] + decorr_f[:, :, 2]))

    gray = arr.mean(axis=2)
    ds_w, ds_h = max(32, width_px // 4), max(32, height_px // 4)
    gray_ds = cv2.resize(np.clip(gray, 0, 255).astype(np.uint8), (ds_w, ds_h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    coarse_ds = ndimage.gaussian_filter(gray_ds, sigma=max(ds_w, ds_h) / 3.0)
    coarse_bg = cv2.resize(np.clip(coarse_ds, 0, 255).astype(np.uint8), (width_px, height_px), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    dark_motif = np.maximum(0.0, coarse_bg - gray)
    pigment_score = np.maximum(dec_red * 0.65 + orig_red * 0.8, dark_motif * 1.1)

    thresh = max(45.0, float(np.percentile(pigment_score, 80.0)))
    raw_mask = pigment_score > thresh
    raw_mask = ndimage.binary_opening(raw_mask, structure=np.ones((3, 3)))
    raw_mask = ndimage.binary_closing(raw_mask, structure=np.ones((9, 9)))
    raw_mask = ndimage.binary_fill_holes(raw_mask)

    # Use scikit-image watershed on distance transform to split clustered handprints/motifs
    dist = ndimage.distance_transform_edt(raw_mask)
    min_dist = max(25, int(min(width_px, height_px) * 0.08))
    coords = peak_local_max(dist, min_distance=min_dist, labels=raw_mask.astype(np.int32))
    if len(coords) > 0:
        markers = np.zeros(raw_mask.shape, dtype=np.int32)
        for idx, (r_pt, c_pt) in enumerate(coords, start=1):
            markers[r_pt, c_pt] = idx
        labeled = watershed(-dist, markers, mask=raw_mask)
        num = len(coords)
    else:
        labeled, num = ndimage.label(raw_mask)

    min_area = max(350, int(0.0025 * width_px * height_px))
    candidates = []
    for cid in range(1, num + 1):
        m = labeled == cid
        area = int(m.sum())
        if area < min_area:
            continue
        candidates.append((area, clamp_bbox(_bbox_from_mask(m), width_px, height_px), m))

    candidates.sort(key=lambda x: x[0], reverse=True)
    candidates = candidates[:16]

    motifs: list[dict[str, Any]] = []
    motif_masks: list[tuple[str, np.ndarray, list[int]]] = []
    for idx, (area, bbox, mask) in enumerate(candidates, start=1):
        mid = f"m{idx}"
        motif_masks.append((mid, mask, bbox))
        motifs.append(
            {
                "id": mid,
                "category": "unclassified",
                "bbox_px": bbox,
                "mask_area_px": area,
                "dominant_color_profile": _dominant_color_profile(arr, mask),
            }
        )

    superimpositions: list[dict[str, Any]] = []
    for i in range(len(motif_masks)):
        for j in range(i + 1, len(motif_masks)):
            id_a, mask_a, box_a = motif_masks[i]
            id_b, mask_b, box_b = motif_masks[j]
            if not _boxes_overlap(box_a, box_b, pad=2):
                continue
            inter_px = int((mask_a & mask_b).sum())
            dil_a = ndimage.binary_dilation(mask_a, structure=np.ones((5, 5)))
            touch_px = int((dil_a & mask_b).sum())
            if inter_px == 0 and touch_px == 0:
                continue
            union_px = int((mask_a | mask_b).sum())
            mask_iou = round(inter_px / max(1, union_px), 4)
            ix1, iy1 = max(box_a[0], box_b[0]), max(box_a[1], box_b[1])
            ix2, iy2 = min(box_a[2], box_b[2]), min(box_a[3], box_b[3])
            b_inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
            b_union = (
                (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
                + (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
                - b_inter
            )
            superimpositions.append(
                {
                    "pair": [id_a, id_b],
                    "mask_iou": mask_iou,
                    "bbox_iou": round(b_inter / max(1, b_union), 4),
                    "pixel_intersection_px": inter_px,
                    "near_boundary_contact_px": touch_px,
                    "overlap_method": "segmented_motif_masks",
                    "interface_bbox_px": clamp_bbox(
                        _bbox_from_mask((mask_a & mask_b) if inter_px > 0 else (dil_a & mask_b)),
                        width_px,
                        height_px,
                    ),
                }
            )

    return {
        "enhanced_working_image_path": enhanced_path_str,
        "enhanced_channels": enhanced_channels,
        "total_motifs_detected": len(motifs),
        "motifs": motifs,
        "superimpositions": superimpositions,
        "chronological_sequence": None,
    }


def run_pass1_processing(
    image_path: str | Path,
    category: str,
    ocr_result: dict[str, Any],
    width_px: int,
    height_px: int,
    *,
    enhanced_dir: Path | None = None,
    harris_dir: Path | None = None,
    field_report_text: str | None = None,
) -> dict[str, Any]:
    path = Path(image_path)
    with Image.open(path) as img:
        arr = np.asarray(img.convert("RGB"), dtype=np.float32)

    if category == "evidence_image":
        return _process_evidence_pass1(arr, ocr_result, width_px, height_px)
    if category == "field_photo":
        return _process_field_photo_pass1(arr, ocr_result, width_px, height_px)
    if category == "stratigraphic_section":
        return _process_stratigraphy_pass1(
            path, arr, ocr_result, width_px, height_px, harris_dir=harris_dir, field_report_text=field_report_text
        )
    if category == "wall_drawing":
        return _process_wall_drawing_pass1(path, arr, width_px, height_px, enhanced_dir)

    return {
        "status": "flagged_for_human_review",
        "ocr_tokens": ocr_result.get("ocr_tokens", []),
    }
