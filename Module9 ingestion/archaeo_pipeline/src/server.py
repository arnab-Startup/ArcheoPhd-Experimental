"""Local Web API & Static Frontend Server for ArchaeoPipeline."""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .category_engine import ROUTING_TABLE, record_human_correction
from .guardrails import validate_guardrails
from .intake import ingest_image
from .ocr_engine import run_pass1_ocr
from .pass1_processors import run_pass1_processing
from .pass2_analysis import run_pass2_analysis
from .pipeline import run_single_image
from .standards_export import export_cidoc_crm_jsonld
from .vector_db import LocalVectorDatabase

PIPELINE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = PIPELINE_ROOT / "outputs"
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


class PipelineServerState:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir.resolve()
        self.db_path = self.output_dir / "archaeo_knowledge.db"
        self.uploads_dir = self.output_dir / "uploads"
        self.corrections_log = self.output_dir / "human_corrections.jsonl"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        with LocalVectorDatabase(self.db_path):
            pass

    def open_db(self) -> LocalVectorDatabase:
        return LocalVectorDatabase(self.db_path)


# Add context manager support dynamically if needed via helper
def _with_db(state: PipelineServerState, fn):
    with state.lock:
        vdb = state.open_db()
        try:
            return fn(vdb)
        finally:
            vdb.close()


def _list_records(vdb: LocalVectorDatabase) -> dict[str, Any]:
    rows = vdb.conn.execute(
        """
        SELECT image_id, sha256, file_path, category, category_confidence,
               routing_decision, guardrail_status, needs_human_review,
               spatial_json, payload_json, created_at_utc
        FROM records
        ORDER BY created_at_utc DESC, image_id ASC
        """
    ).fetchall()

    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {
        "total": 0,
        "evidence_image": 0,
        "field_photo": 0,
        "stratigraphic_section": 0,
        "wall_drawing": 0,
        "unknown_or_mixed": 0,
        "needs_human_review": 0,
    }
    for row in rows:
        cat = str(row["category"])
        needs_rev = bool(row["needs_human_review"])
        counts["total"] += 1
        counts[cat] = counts.get(cat, 0) + 1
        if needs_rev:
            counts["needs_human_review"] += 1

        payload = json.loads(row["payload_json"])
        items.append(
            {
                "image_id": row["image_id"],
                "file_name": Path(row["file_path"]).name,
                "sha256": row["sha256"],
                "category": cat,
                "confidence": row["category_confidence"],
                "routing_decision": row["routing_decision"],
                "guardrail_status": row["guardrail_status"],
                "needs_human_review": needs_rev,
                "has_enhanced_image": bool(payload.get("enhanced_working_image_path")),
                "created_at_utc": row["created_at_utc"],
            }
        )
    return {"counts": counts, "records": items}


def _get_record_detail(state: PipelineServerState, vdb: LocalVectorDatabase, image_id: str) -> dict[str, Any] | None:
    row = vdb.conn.execute(
        "SELECT * FROM records WHERE image_id = ? LIMIT 1", (image_id,)
    ).fetchone()
    if row is None:
        return None

    result_json_path = state.output_dir / f"{image_id}.result.json"
    if result_json_path.is_file():
        detail = json.loads(result_json_path.read_text(encoding="utf-8"))
        detail["created_at_utc"] = row["created_at_utc"]
        return detail

    return {
        "intake": {
            "image_id": row["image_id"],
            "file_name": Path(row["file_path"]).name,
            "file_path": row["file_path"],
            "sha256": row["sha256"],
        },
        "category_detection": {
            "predicted_category": row["category"],
            "confidence": row["category_confidence"],
            "routing_decision": row["routing_decision"],
            "needs_human_review": bool(row["needs_human_review"]),
        },
        "guardrail_validation": {
            "status": row["guardrail_status"],
            "needs_human_review": bool(row["needs_human_review"]),
        },
        "payload": json.loads(row["payload_json"]),
        "spatial": json.loads(row["spatial_json"]),
        "created_at_utc": row["created_at_utc"],
    }


def _apply_human_correction(
    state: PipelineServerState,
    vdb: LocalVectorDatabase,
    *,
    image_id: str,
    corrected_category: str,
    notes: str = "",
    rerun: bool = True,
) -> dict[str, Any]:
    row = vdb.conn.execute(
        "SELECT image_id, file_path, category FROM records WHERE image_id = ? LIMIT 1",
        (image_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Record '{image_id}' not found")

    predicted_cat = str(row["category"])
    file_path = str(row["file_path"])
    correction_entry = record_human_correction(
        image_id=image_id,
        file_path=file_path,
        predicted_category=predicted_cat,
        corrected_category=corrected_category,
        notes=notes,
        log_path=state.corrections_log,
    )

    if not rerun:
        return {"correction": correction_entry, "rerun": False}

    intake = ingest_image(file_path)
    width_px, height_px = intake["width_px"], intake["height_px"]
    ocr_result = run_pass1_ocr(file_path, width_px, height_px)
    route_spec = ROUTING_TABLE[corrected_category]

    pass1_data = run_pass1_processing(
        file_path,
        corrected_category,
        ocr_result,
        width_px,
        height_px,
        enhanced_dir=state.output_dir / "enhanced",
        harris_dir=state.output_dir / "harris",
    )
    pass2 = run_pass2_analysis(file_path, corrected_category, pass1_data)
    guardrail = validate_guardrails(
        pass2["payload"],
        expected_category=corrected_category,
        width_px=width_px,
        height_px=height_px,
    )

    updated_record = {
        "intake": intake,
        "category_detection": {
            "predicted_category": corrected_category,
            "confidence": 1.0,
            "routing_decision": route_spec["routing_decision"],
            "needs_human_review": False,
            "human_corrected_from": predicted_cat,
            "human_notes": notes,
            "route_config": route_spec,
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
    updated_record["vector_index"] = vdb.upsert_record(updated_record)
    (state.output_dir / f"{image_id}.result.json").write_text(
        json.dumps(updated_record, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"correction": correction_entry, "rerun": True, "record": updated_record}


def make_handler(state: PipelineServerState) -> type[BaseHTTPRequestHandler]:
    class PipelineHTTPHandler(BaseHTTPRequestHandler):
        server_version = "ArchaeoPipelineHTTP/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep server stdout concise
            return

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _send_file(self, file_path: Path) -> None:
            if not file_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
                return
            mime, _ = mimetypes.guess_type(str(file_path))
            data = file_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 40 * 1024 * 1024:
                raise ValueError("Invalid or oversized request body (max 40 MB)")
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "service": "ArchaeoPipeline Backend API",
                        "frontend": "Next.js app at archaeo_pipeline/frontend (http://127.0.0.1:3000)",
                        "endpoints": [
                            "/api/health",
                            "/api/records",
                            "/api/records/<image_id>",
                            "/api/image/<image_id>",
                            "/api/search",
                            "/api/ingest",
                            "/api/correct",
                        ],
                    },
                )
                return

            if path == "/api/health":
                data = _with_db(state, lambda db: _list_records(db)["counts"])
                self._send_json(HTTPStatus.OK, {"status": "ok", "counts": data})
                return

            if path == "/api/records":
                data = _with_db(state, _list_records)
                self._send_json(HTTPStatus.OK, data)
                return

            if path.startswith("/api/records/") and path.endswith("/cidoc"):
                image_id = unquote(path[len("/api/records/") : -len("/cidoc")])
                detail = _with_db(state, lambda db: _get_record_detail(state, db, image_id))
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown image_id: {image_id}"})
                    return
                self._send_json(HTTPStatus.OK, export_cidoc_crm_jsonld(detail))
                return

            if path.startswith("/api/records/") and path.endswith("/harris"):
                image_id = unquote(path[len("/api/records/") : -len("/harris")])
                detail = _with_db(state, lambda db: _get_record_detail(state, db, image_id))
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown image_id: {image_id}"})
                    return
                gml = detail.get("payload", {}).get("harris_graphml_path")
                if not gml or not Path(gml).is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "No Harris GraphML available"})
                    return
                self._send_file(Path(gml).resolve())
                return

            if path.startswith("/api/records/"):
                image_id = unquote(path[len("/api/records/") :])
                detail = _with_db(state, lambda db: _get_record_detail(state, db, image_id))
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown image_id: {image_id}"})
                    return
                self._send_json(HTTPStatus.OK, detail)
                return

            if path.startswith("/api/image/"):
                image_id = unquote(path[len("/api/image/") :])
                qs = parse_qs(parsed.query)
                variant = (qs.get("variant") or ["original"])[0]
                detail = _with_db(state, lambda db: _get_record_detail(state, db, image_id))
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown image_id: {image_id}"})
                    return
                payload = detail.get("payload", {})
                channels = payload.get("enhanced_channels") or {}
                if variant in {"pca", "yre", "ybk"} and channels.get(variant):
                    self._send_file(Path(channels[variant]).resolve())
                    return
                if variant == "enhanced" and payload.get("enhanced_working_image_path"):
                    self._send_file(Path(payload["enhanced_working_image_path"]).resolve())
                    return
                self._send_file(Path(detail["intake"]["file_path"]).resolve())
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return

            if path == "/api/search":
                query_text = str(body.get("query", "")).strip()
                cat_filter = body.get("category") or None
                query_image_id = body.get("query_image_id") or None
                top_k = int(body.get("top_k", 6))

                def _run_search(vdb: LocalVectorDatabase):
                    q_img_path = None
                    if query_image_id:
                        row = vdb.conn.execute(
                            "SELECT file_path FROM records WHERE image_id = ? LIMIT 1",
                            (query_image_id,),
                        ).fetchone()
                        if row:
                            q_img_path = row["file_path"]
                    return vdb.search(
                        query_text,
                        category_filter=cat_filter,
                        query_image_path=q_img_path,
                        top_k=top_k,
                    )

                hits = _with_db(state, _run_search)
                self._send_json(HTTPStatus.OK, {"query": query_text, "hits": hits})
                return

            if path == "/api/ingest":
                filename = str(body.get("filename", "")).strip()
                b64_data = str(body.get("image_base64", "")).strip()
                field_report_text = body.get("field_report_text") or None
                vlm_provider = str(body.get("vlm_provider", "offline_deterministic"))
                vlm_endpoint = body.get("vlm_endpoint") or None
                vlm_model = str(body.get("vlm_model", "gemini-2.5-flash"))

                if not filename or not b64_data:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Both 'filename' and 'image_base64' are required."},
                    )
                    return

                if "," in b64_data and b64_data.startswith("data:"):
                    b64_data = b64_data.split(",", 1)[1]

                safe_name = SAFE_NAME_RE.sub("_", Path(filename).name) or "upload.jpg"
                target_path = state.uploads_dir / safe_name
                if target_path.exists():
                    stem, suf = target_path.stem, target_path.suffix or ".jpg"
                    idx = 1
                    while (state.uploads_dir / f"{stem}_{idx}{suf}").exists():
                        idx += 1
                    target_path = state.uploads_dir / f"{stem}_{idx}{suf}"

                try:
                    target_path.write_bytes(base64.b64decode(b64_data))
                    result = _with_db(
                        state,
                        lambda vdb: run_single_image(
                            target_path,
                            output_dir=state.output_dir,
                            vector_db=vdb,
                            field_report_text=field_report_text,
                            vlm_provider=vlm_provider,
                            vlm_endpoint=vlm_endpoint,
                            vlm_model=vlm_model,
                        ),
                    )
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Ingestion failed: {exc}"})
                    return

                self._send_json(HTTPStatus.OK, result)
                return

            if path == "/api/correct":
                image_id = str(body.get("image_id", "")).strip()
                corrected = str(body.get("corrected_category", "")).strip()
                notes = str(body.get("notes", "")).strip()
                rerun = bool(body.get("rerun", True))
                if not image_id or corrected not in ROUTING_TABLE:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"Valid 'image_id' and 'corrected_category' in {sorted(ROUTING_TABLE)} required."},
                    )
                    return
                try:
                    res = _with_db(
                        state,
                        lambda vdb: _apply_human_correction(
                            state,
                            vdb,
                            image_id=image_id,
                            corrected_category=corrected,
                            notes=notes,
                            rerun=rerun,
                        ),
                    )
                except KeyError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                    return
                self._send_json(HTTPStatus.OK, res)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

    return PipelineHTTPHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> ThreadingHTTPServer:
    state = PipelineServerState(output_dir=output_dir)
    return ThreadingHTTPServer((host, port), make_handler(state))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ArchaeoPipeline Local Backend API Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    args = parser.parse_args(argv)

    srv = create_server(
        host=args.host,
        port=args.port,
        output_dir=Path(args.output_dir),
    )
    print(f"ArchaeoPipeline API listening on http://{args.host}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
