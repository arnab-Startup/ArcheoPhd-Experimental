"""CIDOC CRM / CRMarchaeo / CRMdig JSON-LD Export (rdflib) & Sovereignty Helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from PIL import Image
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, XSD

CRM = Namespace("http://www.cidoc-crm.org/cidoc-crm/")
CRMARCHAEO = Namespace("http://www.cidoc-crm.org/extensions/crmarchaeo/")
CRMDIG = Namespace("http://www.ics.forth.gr/isl/CRMdig/")
ARCHAEO = Namespace("urn:archaeopipeline:")

BURIAL_RE = re.compile(
    r"\b(burial|burials|grave|skeleton|skeletal|human remains|cranium|mandible|nagpra)\b",
    re.IGNORECASE,
)


def evaluate_sensitivity(intake: dict[str, Any], ocr_text: str = "", notes: str = "") -> dict[str, Any]:
    """Deterministic data-sovereignty check for GPS and human remains."""
    has_gps = bool(intake.get("exif", {}).get("has_gps"))
    has_burial = bool(BURIAL_RE.search(f"{ocr_text} {notes}"))
    if has_burial:
        tier = "human_remains_burial"
    elif has_gps:
        tier = "sensitive_gps"
    else:
        tier = "public"
    restricted = tier != "public"
    return {
        "tier": tier,
        "restricted": restricted,
        "cloud_vlm_allowed": not restricted,
        "has_exif_gps": has_gps,
    }


def strip_exif_gps(src_path: str | Path, dst_path: str | Path) -> Path:
    """Write a clean pixel copy without EXIF/GPS tags."""
    src, dst = Path(src_path), Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        clean = Image.new(img.mode, img.size)
        getter = getattr(img, "get_flattened_data", img.getdata)
        clean.putdata(list(getter()))
        clean.save(dst, format=img.format or "JPEG")
    return dst


def export_cidoc_crm_jsonld(record: dict[str, Any]) -> dict[str, Any]:
    """Deterministically map a validated pipeline record into CIDOC CRM / CRMarchaeo / CRMdig JSON-LD."""
    g = Graph()
    g.bind("crm", CRM)
    g.bind("crmarchaeo", CRMARCHAEO)
    g.bind("crmdig", CRMDIG)
    g.bind("archaeo", ARCHAEO)

    intake = record["intake"]
    image_id = intake["image_id"]
    category = record["category_detection"]["predicted_category"]
    payload = record.get("payload", {})

    img_uri = URIRef(f"urn:archaeopipeline:image:{image_id}")
    g.add((img_uri, RDF.type, CRMDIG.D1_Digital_Object))
    g.add((img_uri, RDFS.label, Literal(intake["file_name"])))
    g.add((img_uri, ARCHAEO.sha256, Literal(intake["sha256"])))
    g.add((img_uri, ARCHAEO.category, Literal(category)))

    def _add_d29_annotation(suffix: str, label: str, bbox: list[int]) -> URIRef:
        ann = URIRef(f"urn:archaeopipeline:annotation:{image_id}:{suffix}")
        g.add((ann, RDF.type, CRMDIG.D29_Annotation_Object))
        g.add((ann, CRMDIG.L43_annotates, img_uri))
        g.add((ann, RDFS.label, Literal(label)))
        g.add((ann, ARCHAEO.bboxPx, Literal(json.dumps(bbox))))
        return ann

    if category == "evidence_image":
        for art in payload.get("artifacts", []):
            aid = str(art.get("artifact_id", "art"))
            obj_uri = URIRef(f"urn:archaeopipeline:object:{image_id}:{aid}")
            g.add((obj_uri, RDF.type, CRM.E22_Human_Made_Object))
            g.add((obj_uri, RDFS.label, Literal(f"{image_id}:{aid}")))
            if art.get("estimated_length_mm") is not None:
                dim_uri = URIRef(f"urn:archaeopipeline:dim:{image_id}:{aid}")
                g.add((dim_uri, RDF.type, CRM.E54_Dimension))
                g.add((dim_uri, CRM.P90_has_value, Literal(float(art["estimated_length_mm"]), datatype=XSD.float)))
                g.add((dim_uri, CRM.P91_has_unit, Literal("mm")))
                g.add((obj_uri, CRM.P43_has_dimension, dim_uri))
            if isinstance(art.get("bounding_box_px"), list):
                ann = _add_d29_annotation(aid, f"Artifact {aid}", art["bounding_box_px"])
                g.add((ann, CRM.P67_refers_to, obj_uri))

    elif category == "field_photo":
        ctx = payload.get("ocr_context", {})
        site_lbl = ctx.get("parsed_site") or image_id
        place_uri = URIRef(f"urn:archaeopipeline:excavation:{image_id}")
        g.add((place_uri, RDF.type, CRMARCHAEO.A1_Excavation_Process_Unit))
        g.add((place_uri, RDFS.label, Literal(str(site_lbl))))
        for idx, sb in enumerate(payload.get("signboards", []), start=1):
            ann = _add_d29_annotation(f"slate_{idx}", str(sb.get("raw_text", "")), sb["bbox_px"])
            g.add((ann, CRM.P67_refers_to, place_uri))

    elif category == "stratigraphic_section":
        for idx, ctx in enumerate(payload.get("segmented_polygons", []), start=1):
            cid = str(ctx.get("context_id", f"unit_{idx}"))
            su_uri = URIRef(f"urn:archaeopipeline:su:{image_id}:{idx}")
            su_cls = (
                CRMARCHAEO.A8_Stratigraphic_Unit
                if ctx.get("unit_type") == "intrusive_cut"
                else CRMARCHAEO.A2_Stratigraphic_Volume_Unit
            )
            g.add((su_uri, RDF.type, su_cls))
            g.add((su_uri, RDFS.label, Literal(cid)))
            for p_i, box in enumerate(ctx.get("polygon_bboxes_px", [])):
                ann = _add_d29_annotation(f"su_{idx}_{p_i}", cid, box)
                g.add((ann, CRM.P67_refers_to, su_uri))

    elif category == "wall_drawing":
        for m in payload.get("motifs", []):
            mid = str(m.get("id", "m"))
            vis = URIRef(f"urn:archaeopipeline:motif:{image_id}:{mid}")
            g.add((vis, RDF.type, CRM.E36_Visual_Item))
            g.add((vis, RDFS.label, Literal(f"{mid}:{m.get('category', 'unclassified')}")))
            if isinstance(m.get("bbox_px"), list):
                ann = _add_d29_annotation(mid, str(m.get("category", mid)), m["bbox_px"])
                g.add((ann, CRM.P67_refers_to, vis))

    serialized = g.serialize(format="json-ld", indent=2)
    return json.loads(serialized)
