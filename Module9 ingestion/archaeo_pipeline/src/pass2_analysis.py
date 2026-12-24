"""Stage 5 — Pass 2: Category-Specific Multimodal Analysis (google-genai / Local VLM / Offline)."""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CATEGORY_PROMPTS = {
    "evidence_image": (
        "Analyze this physical archaeological artifact photograph along with Pass 1 CV/OCR data. "
        "Identify observable morphology (vessel_part, surface_treatment, dominant_color_profile) "
        "and visible damage (taphonomy_flags). Do NOT claim provenance, chemical composition "
        "(material_claim=null), or absolute dates (absolute_date=null). Return strict JSON."
    ),
    "field_photo": (
        "Analyze this excavation trench/feature photograph along with Pass 1 slate OCR and scale/pole data. "
        "Identify visible structural or archaeological features (e.g., corner_balk, ash_lens, wall, cut, hearth). "
        "Avoid unsupported feature interpretations and preserve OCR uncertainty. Return strict JSON."
    ),
    "stratigraphic_section": (
        "Analyze this stratigraphic section drawing along with Pass 1 segmented polygons and OCR labels. "
        "Draft ABOVE, BELOW, and CUTS relationships based on segmented boundaries and archaeological context. "
        "Do NOT make soil-mineralogy claims (soil_composition=null). Return strict JSON."
    ),
    "wall_drawing": (
        "Analyze this rock-art/cave-wall photograph (and enhanced decorrelation view) with Pass 1 motif regions. "
        "Classify visible motifs using closed vocabulary: zoomorphic, anthropomorphic, geometric_or_hand, tool_like. "
        "Do NOT claim cultural periods or chronological order (chronological_sequence=null). Return strict JSON."
    ),
}


def _encode_image_b64(image_path: Path) -> tuple[str, str]:
    suffix = image_path.suffix.lower().lstrip(".") or "jpeg"
    mime = "image/png" if suffix == "png" else "image/jpeg"
    return mime, base64.b64encode(image_path.read_bytes()).decode("ascii")


def _build_pass2_prompt(category: str, pass1_data: dict[str, Any]) -> str:
    instruction = CATEGORY_PROMPTS.get(category, "Flag ambiguous archaeological image for human review.")
    return f"{instruction}\n\nPass 1 Deterministic Observations:\n{json.dumps(pass1_data, ensure_ascii=False)}"


def _call_gemini_sdk(
    image_path: Path,
    prompt: str,
    model_name: str,
    api_key: str,
) -> dict[str, Any]:
    from google import genai
    from google.genai import types

    mime, _ = _encode_image_b64(image_path)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=image_path.read_bytes(), mime_type=mime),
            prompt,
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
        ),
    )
    return json.loads(response.text)


def _call_local_openai_vlm(
    endpoint_url: str,
    model_name: str,
    image_path: Path,
    prompt: str,
    timeout_sec: int = 30,
) -> dict[str, Any]:
    mime, b64 = _encode_image_b64(image_path)
    url = endpoint_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"

    body = {
        "model": model_name,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            }
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    return json.loads(raw["choices"][0]["message"]["content"])


def _offline_synthesize_payload(category: str, pass1_data: dict[str, Any]) -> dict[str, Any]:
    if category == "evidence_image":
        artifacts = pass1_data.get("artifacts", [])
        primary = artifacts[0] if artifacts else None
        enriched_artifacts = [
            {
                **art,
                "morphology": {
                    "vessel_part": "requires_vlm_or_human_review",
                    "surface_treatment": "requires_vlm_or_human_review",
                    "dominant_color_profile": art.get("dominant_color_profile", "unknown"),
                },
                "taphonomy_flags": [],
            }
            for art in artifacts
        ]
        return {
            "category": "evidence_image",
            "bounding_box_px": primary["bounding_box_px"] if primary else [0, 0, 0, 0],
            "artifacts": enriched_artifacts,
            "scale_bar_detected": bool(pass1_data.get("scale_bar_detected")),
            "scale_calibrated": bool(pass1_data.get("scale_calibrated")),
            "px_per_mm": pass1_data.get("px_per_mm"),
            "estimated_length_mm": primary.get("estimated_length_mm") if primary else None,
            "scale_references": pass1_data.get("scale_references", []),
            "morphology": {
                "vessel_part": "requires_vlm_or_human_review",
                "surface_treatment": "requires_vlm_or_human_review",
                "dominant_color_profile": (
                    primary.get("dominant_color_profile", "unknown") if primary else "unknown"
                ),
            },
            "taphonomy_flags": [],
            "material_claim": None,
            "absolute_date": None,
        }

    if category == "field_photo":
        tokens = pass1_data.get("ocr_tokens", [])
        low_conf_ocr = any(tok.get("needs_human_review") for tok in tokens) or len(tokens) == 0
        return {
            "category": "field_photo",
            "ocr_context": pass1_data.get("ocr_context", {}),
            "signboards": pass1_data.get("signboards", []),
            "context_tags": pass1_data.get("context_tags", []),
            "ranging_pole_detected": bool(pass1_data.get("ranging_pole_detected")),
            "ranging_poles": pass1_data.get("ranging_poles", []),
            "north_arrow_detected": bool(pass1_data.get("north_arrow_detected", False)),
            "visible_features": [],
            "needs_human_review": low_conf_ocr,
        }

    if category == "stratigraphic_section":
        return {
            "category": "stratigraphic_section",
            "ocr_labels": pass1_data.get("ocr_labels", []),
            "segmented_polygons": pass1_data.get("segmented_polygons", []),
            "draft_topology": pass1_data.get("draft_topology", []),
            "harris_dag": pass1_data.get("harris_dag", {}),
            "harris_graphml_path": pass1_data.get("harris_graphml_path"),
            "contradiction_alert": pass1_data.get("contradiction_alert"),
            "soil_composition": None,
        }

    if category == "wall_drawing":
        return {
            "category": "wall_drawing",
            "enhanced_working_image_path": pass1_data.get("enhanced_working_image_path"),
            "enhanced_channels": pass1_data.get("enhanced_channels", {}),
            "total_motifs_detected": int(pass1_data.get("total_motifs_detected", 0)),
            "motifs": pass1_data.get("motifs", []),
            "superimpositions": pass1_data.get("superimpositions", []),
            "chronological_sequence": None,
        }

    return {
        "category": "unknown_or_mixed",
        "needs_human_review": True,
        "ocr_tokens": pass1_data.get("ocr_tokens", []),
    }


def run_pass2_analysis(
    image_path: str | Path,
    category: str,
    pass1_data: dict[str, Any],
    *,
    vlm_provider: str = "offline_deterministic",
    vlm_endpoint: str | None = None,
    vlm_model: str = "gemini-2.5-flash",
    sensitivity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = Path(image_path)
    prompt = _build_pass2_prompt(category, pass1_data)

    if category == "unknown_or_mixed":
        return {
            "provider": "category_router_abstained",
            "model": None,
            "status": "routed_to_human_review",
            "prompt": prompt,
            "payload": _offline_synthesize_payload(category, pass1_data),
        }

    if vlm_provider == "gemini":
        if sensitivity and not sensitivity.get("cloud_vlm_allowed", True):
            raise PermissionError(
                f"Cloud Gemini blocked by data sovereignty gate ({sensitivity.get('tier')})."
            )
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if api_key:
            try:
                gemini_payload = _call_gemini_sdk(path, prompt, vlm_model, api_key)
                return {
                    "provider": "gemini_sdk",
                    "model": vlm_model,
                    "status": "ok",
                    "prompt": prompt,
                    "payload": gemini_payload,
                }
            except Exception as exc:
                status = f"gemini_unavailable:{type(exc).__name__}"
        else:
            status = "gemini_api_key_not_set_fallback"

        return {
            "provider": "offline_deterministic",
            "model": None,
            "status": status,
            "prompt": prompt,
            "payload": _offline_synthesize_payload(category, pass1_data),
        }

    if vlm_provider == "local_openai" and vlm_endpoint:
        try:
            local_payload = _call_local_openai_vlm(vlm_endpoint, vlm_model, path, prompt)
            return {
                "provider": "local_openai",
                "model": vlm_model,
                "status": "ok",
                "prompt": prompt,
                "payload": local_payload,
            }
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, OSError) as exc:
            return {
                "provider": "offline_deterministic",
                "model": None,
                "status": f"local_vlm_unavailable:{type(exc).__name__}",
                "prompt": prompt,
                "payload": _offline_synthesize_payload(category, pass1_data),
            }

    return {
        "provider": "offline_deterministic",
        "model": None,
        "status": "ok_offline_synthesis",
        "prompt": prompt,
        "payload": _offline_synthesize_payload(category, pass1_data),
    }
