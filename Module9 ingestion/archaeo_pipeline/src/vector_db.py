"""Stage 7 — Multi-Vector Indexing & Category-Aware Local Vector Database (FastEmbed 384-D ONNX)."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from fastembed import TextEmbedding
from PIL import Image
from scipy import ndimage

VISUAL_DIM = 64
SEMANTIC_DIM = 384
TOKEN_RE = re.compile(r"[a-z0-9-]+")

_EMBED_MODEL: TextEmbedding | None = None


def _get_text_embedder() -> TextEmbedding:
    global _EMBED_MODEL
    if _EMBED_MODEL is None:
        _EMBED_MODEL = TextEmbedding("BAAI/bge-small-en-v1.5", local_files_only=True)
    return _EMBED_MODEL


def compute_visual_embedding(image_path: str | Path) -> np.ndarray:
    with Image.open(image_path) as img:
        small = img.convert("RGB").resize((128, 128), Image.BILINEAR)
    arr = np.asarray(small, dtype=np.float32) / 255.0

    grid_feats: list[float] = []
    for gy in (0, 64):
        for gx in (0, 64):
            patch = arr[gy : gy + 64, gx : gx + 64]
            grid_feats.extend(patch.mean(axis=(0, 1)).tolist())
            grid_feats.extend(patch.std(axis=(0, 1)).tolist())

    hist_feats: list[float] = []
    for c in range(3):
        h, _ = np.histogram(arr[:, :, c], bins=8, range=(0.0, 1.0))
        hist_feats.extend((h.astype(np.float32) / max(1, h.sum())).tolist())

    gray = arr.mean(axis=2)
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    mag = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) + np.pi) / (2.0 * np.pi)
    ang_hist, _ = np.histogram(ang, bins=16, range=(0.0, 1.0), weights=mag)
    ang_sum = float(ang_hist.sum()) or 1.0
    grad_feats = (ang_hist.astype(np.float32) / ang_sum).tolist()

    vec = np.array(grid_feats + hist_feats + grad_feats, dtype=np.float32)
    norm = float(np.linalg.norm(vec)) or 1.0
    return (vec / norm).astype(np.float32)


def _extract_semantic_text(category: str, payload: dict[str, Any]) -> str:
    parts = [category.replace("_", " ")]
    if category == "evidence_image":
        morph = payload.get("morphology", {})
        parts.extend(
            [
                str(morph.get("vessel_part", "")),
                str(morph.get("surface_treatment", "")),
                str(morph.get("dominant_color_profile", "")),
            ]
        )
        for art in payload.get("artifacts", []):
            parts.append(str(art.get("dominant_color_profile", "")))
        for tok in payload.get("scale_references", []):
            for lbl in tok.get("ocr_labels", []):
                parts.append(str(lbl.get("text", "")))
    elif category == "field_photo":
        ctx = payload.get("ocr_context", {})
        parts.extend(
            [
                str(ctx.get("raw_text", "")),
                str(ctx.get("parsed_site") or ""),
                str(ctx.get("parsed_trench") or ""),
                str(ctx.get("parsed_layer") or ""),
                str(ctx.get("parsed_sector") or ""),
            ]
        )
        for feat in payload.get("visible_features", []):
            parts.append(str(feat))
        if payload.get("ranging_pole_detected"):
            parts.append("ranging pole scale")
    elif category == "stratigraphic_section":
        for lbl in payload.get("ocr_labels", []):
            parts.append(str(lbl.get("label", "")))
        for edge in payload.get("draft_topology", []):
            parts.append(f"{edge.get('subject', '')} {edge.get('predicate', '')} {edge.get('object', '')}")
    elif category == "wall_drawing":
        for motif in payload.get("motifs", []):
            parts.append(str(motif.get("category", "")))
            parts.append(str(motif.get("dominant_color_profile", "")))
        if payload.get("superimpositions"):
            parts.append("overlapping motifs superimposition")
    else:
        for tok in payload.get("ocr_tokens", []):
            parts.append(str(tok.get("text", "")))
    return " ".join(p for p in parts if p).lower()


def compute_semantic_embedding(text: str) -> np.ndarray:
    """Compute a 384-D L2-normalized neural semantic embedding via offline FastEmbed ONNX."""
    embedder = _get_text_embedder()
    vec = next(embedder.embed([text or "archaeological record"])).astype(np.float32)
    norm = float(np.linalg.norm(vec)) or 1.0
    return (vec / norm).astype(np.float32)


def _extract_spatial_geometry(category: str, payload: dict[str, Any]) -> dict[str, Any]:
    if category == "evidence_image":
        return {
            "primary_bbox_px": payload.get("bounding_box_px"),
            "artifact_bboxes_px": [a.get("bounding_box_px") for a in payload.get("artifacts", [])],
            "scale_bboxes_px": [s.get("bbox_px") for s in payload.get("scale_references", [])],
            "scale_calibrated": payload.get("scale_calibrated", False),
        }
    if category == "field_photo":
        return {
            "signboard_bboxes_px": [s.get("bbox_px") for s in payload.get("signboards", [])],
            "ocr_coordinates": payload.get("ocr_context", {}).get("ocr_coordinates", []),
            "ranging_pole_bboxes_px": [p.get("bbox_px") for p in payload.get("ranging_poles", [])],
        }
    if category == "stratigraphic_section":
        return {
            "polygon_bboxes_px": [
                box
                for ctx in payload.get("segmented_polygons", [])
                for box in ctx.get("polygon_bboxes_px", [])
            ],
            "topology_edges": payload.get("draft_topology", []),
        }
    if category == "wall_drawing":
        return {
            "motif_bboxes_px": [m.get("bbox_px") for m in payload.get("motifs", [])],
            "superimpositions": payload.get("superimpositions", []),
        }
    return {"ocr_tokens": payload.get("ocr_tokens", [])}


def _infer_query_category_hint(query_text: str) -> str | None:
    q = query_text.lower()
    if any(k in q for k in ("sherd", "pottery", "rim", "ceramic", "lithic", "jewellery", "vessel", "painted band")):
        return "evidence_image"
    if any(k in q for k in ("trench", "sett", "slate", "us ", "sdw", "pda", "layer 2", "excavation photo")):
        return "field_photo"
    if any(k in q for k in ("cut", "cuts", "pit", "channel", "stratigraph", "above", "below", "layer 5", "layer 3", "oven")):
        return "stratigraphic_section"
    if any(k in q for k in ("rock art", "rock-art", "motif", "hand", "deer", "zoomorphic", "overlap", "cave")):
        return "wall_drawing"
    return None


class LocalVectorDatabase:
    """SQLite-backed Multi-Vector + Spatial + Category-Aware Retrieval Store."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS records (
                image_id TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                file_path TEXT NOT NULL,
                category TEXT NOT NULL,
                category_confidence REAL NOT NULL,
                routing_decision TEXT NOT NULL,
                guardrail_status TEXT NOT NULL,
                needs_human_review INTEGER NOT NULL,
                semantic_text TEXT NOT NULL,
                visual_embedding BLOB NOT NULL,
                semantic_embedding BLOB NOT NULL,
                spatial_json TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at_utc TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_records_sha256 ON records(sha256);
            CREATE INDEX IF NOT EXISTS idx_records_category ON records(category);
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "LocalVectorDatabase":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def lookup_by_sha256(self, sha256: str) -> str | None:
        row = self.conn.execute("SELECT image_id FROM records WHERE sha256 = ? LIMIT 1", (sha256,)).fetchone()
        return str(row["image_id"]) if row else None

    def upsert_record(self, pipeline_record: dict[str, Any]) -> dict[str, Any]:
        intake = pipeline_record["intake"]
        cat_info = pipeline_record["category_detection"]
        guardrail = pipeline_record["guardrail_validation"]
        payload = pipeline_record["payload"]
        category = str(cat_info["predicted_category"])

        vis_vec = compute_visual_embedding(intake["file_path"])
        sem_text = _extract_semantic_text(category, payload)
        sem_vec = compute_semantic_embedding(sem_text)
        spatial = _extract_spatial_geometry(category, payload)

        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            """
            INSERT OR REPLACE INTO records (
                image_id, sha256, file_path, category, category_confidence,
                routing_decision, guardrail_status, needs_human_review,
                semantic_text, visual_embedding, semantic_embedding,
                spatial_json, payload_json, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                intake["image_id"],
                intake["sha256"],
                intake["file_path"],
                category,
                float(cat_info["confidence"]),
                cat_info["routing_decision"],
                guardrail["status"],
                1 if guardrail["needs_human_review"] else 0,
                sem_text,
                vis_vec.tobytes(),
                sem_vec.tobytes(),
                json.dumps(spatial, ensure_ascii=False),
                json.dumps(payload, ensure_ascii=False),
                now,
            ),
        )
        self.conn.commit()
        return {
            "indexed_image_id": intake["image_id"],
            "visual_dim": VISUAL_DIM,
            "semantic_dim": SEMANTIC_DIM,
            "semantic_text_preview": sem_text[:160],
        }

    def list_human_review_queue(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT image_id, category, category_confidence, guardrail_status, file_path FROM records WHERE needs_human_review = 1"
        ).fetchall()
        return [dict(r) for r in rows]

    def search(
        self,
        query_text: str,
        *,
        category_filter: str | None = None,
        query_image_path: str | Path | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        inferred_cat = category_filter or _infer_query_category_hint(query_text)
        q_sem = compute_semantic_embedding(query_text)
        q_vis = compute_visual_embedding(query_image_path) if query_image_path else None
        q_tokens = set(TOKEN_RE.findall(query_text.lower()))

        sql = "SELECT * FROM records"
        params: list[Any] = []
        if category_filter:
            sql += " WHERE category = ?"
            params.append(category_filter)
        rows = self.conn.execute(sql, params).fetchall()

        scored: list[dict[str, Any]] = []
        for row in rows:
            cat = str(row["category"])
            sem_vec = np.frombuffer(row["semantic_embedding"], dtype=np.float32)
            vis_vec = np.frombuffer(row["visual_embedding"], dtype=np.float32)
            sem_text = str(row["semantic_text"])

            sem_sim = float(np.dot(q_sem, sem_vec)) if len(sem_vec) == len(q_sem) else 0.0
            vis_sim = float(np.dot(q_vis, vis_vec)) if q_vis is not None else 0.0

            doc_tokens = set(TOKEN_RE.findall(sem_text))
            overlap_ratio = len(q_tokens & doc_tokens) / max(1, len(q_tokens))

            if cat == "field_photo":
                base_score = 0.50 * sem_sim + 0.45 * overlap_ratio + 0.05 * vis_sim
            elif cat in {"evidence_image", "wall_drawing"} and q_vis is not None:
                base_score = 0.40 * sem_sim + 0.25 * overlap_ratio + 0.35 * vis_sim
            else:
                base_score = 0.55 * sem_sim + 0.45 * overlap_ratio

            if inferred_cat and cat == inferred_cat:
                base_score += 0.25

            scored.append(
                {
                    "image_id": row["image_id"],
                    "category": cat,
                    "score": round(base_score, 4),
                    "semantic_similarity": round(sem_sim, 4),
                    "visual_similarity": round(vis_sim, 4),
                    "token_overlap": round(overlap_ratio, 4),
                    "guardrail_status": row["guardrail_status"],
                    "needs_human_review": bool(row["needs_human_review"]),
                    "file_path": row["file_path"],
                    "spatial": json.loads(row["spatial_json"]),
                    "payload": json.loads(row["payload_json"]),
                }
            )

        scored.sort(key=lambda r: r["score"], reverse=True)
        return scored[:top_k]
