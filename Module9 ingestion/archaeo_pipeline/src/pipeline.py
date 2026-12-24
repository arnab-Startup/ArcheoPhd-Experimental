"""End-to-End 7-Stage Archaeological Multimodal Ingestion & Visual Grounding Pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .category_engine import detect_category_and_route, record_human_correction
from .guardrails import validate_guardrails
from .intake import ingest_image
from .ocr_engine import batch_precompute_ocr, run_pass1_ocr
from .pass1_processors import run_pass1_processing
from .pass2_analysis import run_pass2_analysis
from .standards_export import evaluate_sensitivity
from .vector_db import LocalVectorDatabase

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def run_single_image(
    image_path: str | Path,
    *,
    output_dir: Path | None = None,
    vector_db: LocalVectorDatabase | None = None,
    precomputed_ocr: dict[str, Any] | None = None,
    field_report_text: str | None = None,
    vlm_provider: str = "offline_deterministic",
    vlm_endpoint: str | None = None,
    vlm_model: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    # Stage 1: Image Intake (hash for integrity & duplicate detection)
    dup_lookup = vector_db.lookup_by_sha256 if vector_db else None
    intake = ingest_image(image_path, duplicate_lookup=dup_lookup)
    width_px, height_px = intake["width_px"], intake["height_px"]

    # OCR extraction (shared deterministic sensor input for classifier + Pass 1)
    ocr_result = precomputed_ocr or run_pass1_ocr(intake["file_path"], width_px, height_px)

    # Stage 2 & 3: Category Detection Engine & Category Router
    category_detection = detect_category_and_route(intake["file_path"], ocr_result)
    predicted_cat = category_detection["predicted_category"]
    sensitivity = evaluate_sensitivity(intake, ocr_text=ocr_result.get("full_text", ""))

    # Optional field report file sidecar (<stem>.report.txt) for Stratigraphy comparison
    if field_report_text is None:
        report_sidecar = Path(intake["file_path"]).with_suffix(".report.txt")
        if report_sidecar.is_file():
            field_report_text = report_sidecar.read_text(encoding="utf-8")

    # Stage 4: Pass 1 — Deterministic Processing
    enhanced_dir = (output_dir / "enhanced") if output_dir else None
    harris_dir = (output_dir / "harris") if output_dir else None
    pass1_data = run_pass1_processing(
        intake["file_path"],
        predicted_cat,
        ocr_result,
        width_px,
        height_px,
        enhanced_dir=enhanced_dir,
        harris_dir=harris_dir,
        field_report_text=field_report_text,
    )

    # Stage 5: Pass 2 — Category-Specific Multimodal Analysis
    pass2 = run_pass2_analysis(
        intake["file_path"],
        predicted_cat,
        pass1_data,
        vlm_provider=vlm_provider,
        vlm_endpoint=vlm_endpoint,
        vlm_model=vlm_model,
        sensitivity=sensitivity,
    )

    # Stage 6: Guardrail & Grounding Validation
    guardrail = validate_guardrails(
        pass2["payload"],
        expected_category=predicted_cat,
        width_px=width_px,
        height_px=height_px,
    )

    record = {
        "intake": intake,
        "sensitivity": sensitivity,
        "category_detection": {
            "predicted_category": category_detection["predicted_category"],
            "confidence": category_detection["confidence"],
            "routing_decision": category_detection["routing_decision"],
            "needs_human_review": category_detection["needs_human_review"],
            "category_probabilities": category_detection["category_probabilities"],
            "top_margin": category_detection["top_margin"],
            "route_config": category_detection["route_config"],
        },
        "pass1_summary": {
            "ocr_engine": ocr_result["ocr_engine"],
            "ocr_token_count": len(ocr_result["ocr_tokens"]),
            "full_text": ocr_result["full_text"],
        },
        "pass2_execution": {
            "provider": pass2["provider"],
            "model": pass2["model"],
            "status": pass2["status"],
        },
        "guardrail_validation": {
            "status": guardrail["status"],
            "all_checks_passed": guardrail["all_checks_passed"],
            "needs_human_review": guardrail["needs_human_review"],
            "checks": guardrail["checks"],
            "violations": guardrail["violations"],
            "nullified_or_flagged": guardrail["nullified_or_flagged"],
        },
        "payload": guardrail["payload"],
    }

    # Stage 7: Multi-Vector Indexing in Local Vector Database
    if vector_db is not None:
        record["vector_index"] = vector_db.upsert_record(record)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        out_file = output_dir / f"{intake['image_id']}.result.json"
        out_file.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

    return record


def run_pipeline_batch(
    input_paths: list[Path],
    output_dir: Path,
    *,
    db_path: Path | None = None,
    vlm_provider: str = "offline_deterministic",
    vlm_endpoint: str | None = None,
    vlm_model: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    db_file = db_path or (output_dir / "archaeo_knowledge.db")
    vdb = LocalVectorDatabase(db_file)
    try:
        intakes = [ingest_image(p, duplicate_lookup=vdb.lookup_by_sha256) for p in input_paths]
        ocr_map = batch_precompute_ocr(intakes)

        records = [
            run_single_image(
                rec["file_path"],
                output_dir=output_dir,
                vector_db=vdb,
                precomputed_ocr=ocr_map[rec["file_path"]],
                vlm_provider=vlm_provider,
                vlm_endpoint=vlm_endpoint,
                vlm_model=vlm_model,
            )
            for rec in intakes
        ]
        review_queue = vdb.list_human_review_queue()
    finally:
        vdb.close()

    summary = {
        "total_images": len(records),
        "vector_db_path": str(db_file),
        "all_guardrail_checks_passed": all(r["guardrail_validation"]["all_checks_passed"] for r in records),
        "flagged_for_human_review_count": len(review_queue),
        "results": [
            {
                "file_name": r["intake"]["file_name"],
                "sha256": r["intake"]["sha256"],
                "dimensions": f"{r['intake']['width_px']}x{r['intake']['height_px']}",
                "predicted_category": r["category_detection"]["predicted_category"],
                "confidence": r["category_detection"]["confidence"],
                "routing_decision": r["category_detection"]["routing_decision"],
                "guardrail_status": r["guardrail_validation"]["status"],
                "needs_human_review": r["guardrail_validation"]["needs_human_review"],
            }
            for r in records
        ],
    }
    (output_dir / "pipeline_run_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"summary": summary, "records": records, "review_queue": review_queue}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ArchaeoPhD End-to-End 7-Stage Ingestion Pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest_p = sub.add_parser("ingest", help="Run full 7-stage pipeline on image(s)")
    ingest_p.add_argument("--input", required=True)
    ingest_p.add_argument("--extra", nargs="*", default=[])
    ingest_p.add_argument("--output-dir", default="archaeo_pipeline/outputs")
    ingest_p.add_argument("--vlm-provider", default="offline_deterministic", choices=["offline_deterministic", "local_openai", "gemini"])
    ingest_p.add_argument("--vlm-endpoint", default=None)
    ingest_p.add_argument("--vlm-model", default="gemini-2.5-flash")

    search_p = sub.add_parser("search", help="Category-aware query against local multi-vector DB")
    search_p.add_argument("--query", required=True)
    search_p.add_argument("--category", default=None)
    search_p.add_argument("--image", default=None)
    search_p.add_argument("--db", default="archaeo_pipeline/outputs/archaeo_knowledge.db")
    search_p.add_argument("--top-k", type=int, default=5)

    corr_p = sub.add_parser("correct", help="Record human classification correction for retraining")
    corr_p.add_argument("--image-id", required=True)
    corr_p.add_argument("--file-path", required=True)
    corr_p.add_argument("--predicted", required=True)
    corr_p.add_argument("--corrected", required=True)
    corr_p.add_argument("--notes", default="")
    corr_p.add_argument("--log", default="archaeo_pipeline/outputs/human_corrections.jsonl")

    args = parser.parse_args(argv)

    if args.command == "ingest":
        in_path = Path(args.input)
        files: list[Path] = []
        if in_path.is_dir():
            files.extend(sorted(p for p in in_path.iterdir() if p.suffix.lower() in IMAGE_EXTS))
        elif in_path.is_file():
            files.append(in_path)
        else:
            raise FileNotFoundError(f"Input path not found: {in_path}")
        for extra in args.extra:
            ep = Path(extra)
            if ep.is_file():
                files.append(ep)
        out = run_pipeline_batch(
            files,
            Path(args.output_dir),
            vlm_provider=args.vlm_provider,
            vlm_endpoint=args.vlm_endpoint,
            vlm_model=args.vlm_model,
        )
        print(json.dumps(out["summary"], indent=2))
        return 0

    if args.command == "search":
        vdb = LocalVectorDatabase(Path(args.db))
        try:
            hits = vdb.search(
                args.query,
                category_filter=args.category,
                query_image_path=args.image,
                top_k=args.top_k,
            )
            print(
                json.dumps(
                    [
                        {
                            "image_id": h["image_id"],
                            "category": h["category"],
                            "score": h["score"],
                            "semantic_similarity": h["semantic_similarity"],
                            "visual_similarity": h["visual_similarity"],
                            "token_overlap": h["token_overlap"],
                        }
                        for h in hits
                    ],
                    indent=2,
                )
            )
        finally:
            vdb.close()
        return 0

    if args.command == "correct":
        entry = record_human_correction(
            image_id=args.image_id,
            file_path=args.file_path,
            predicted_category=args.predicted,
            corrected_category=args.corrected,
            notes=args.notes,
            log_path=args.log,
        )
        print(json.dumps(entry, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
