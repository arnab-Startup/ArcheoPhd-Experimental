# Multimodal Ingestion & Visual Grounding Pipeline

> **Specification Followed:** [`Archaeological Pipeline Architecture.pdf`](../Archaeological%20Pipeline%20Architecture.pdf) (All 7 Stages, Unified Non-Phased Implementation)  
> **Location:** `experimental/Module9 ingestion/archaeo_pipeline/`

---

## End-to-End 7-Stage Pipeline

1. **Stage 1 — Image Intake ([`src/intake.py`](./src/intake.py)):**
   Accepts uploaded images, computes SHA-256 hashes for duplicate detection and file integrity (without using hashes for category classification), checks the local database for matching hashes, and extracts dimensions and EXIF metadata.
2. **Stage 2 — Category Detection Engine ([`src/category_engine.py`](./src/category_engine.py)):**
   Classifies images into `evidence_image`, `field_photo`, `stratigraphic_section`, `wall_drawing`, or `unknown_or_mixed` (routing low-confidence/ambiguous inputs to human review), with `record_human_correction()` logging corrections to JSONL.
3. **Stage 3 — Category Router ([`src/category_engine.py`](./src/category_engine.py)):**
   Activates category-specific Pass 1 tools, Pass 2 analysis prompts, output schema requirements, and guardrail rules.
4. **Stage 4 — Pass 1: Deterministic Processing ([`src/ocr_engine.py`](./src/ocr_engine.py), [`src/pass1_processors.py`](./src/pass1_processors.py), [`tools/win_ocr.ps1`](./tools/win_ocr.ps1)):**
   * **Evidence Images:** Foreground masking, multi-artifact segmentation, bounding-box extraction, scale-bar detection, and uniform alternating block scale calibration (emitting `estimated_length_mm` only when reliable calibration succeeds, otherwise `null`).
   * **Field Photos:** Native offline `Windows.Media.Ocr` on field slates & context tags (`ocr_context` retaining coordinates and confidence), red/white ranging-pole detection, and north-arrow flag.
   * **Stratigraphic Sections:** Boundary-based polygon segmentation, OCR label matching, disjoint same-label context resolution, pixel-border `draft_topology` (`ABOVE`, `BELOW`, `CUTS`), and optional written field report comparison raising `contradiction_alert`.
   * **Wall Drawings & Rock Art:** 3×3 RGB PCA Decorrelation Stretch saved to [`outputs/enhanced/`](./outputs/enhanced/), motif mask segmentation, and segmented-mask overlap calculation (`superimpositions[]` without assigning chronology).
5. **Stage 5 — Pass 2: Category-Specific Multimodal Analysis ([`src/pass2_analysis.py`](./src/pass2_analysis.py)):**
   Constructs category-specific multimodal prompts pairing the image with Pass 1 results; supports `offline_deterministic` (default offline mode), `local_openai` (local loopback VLM), and opt-in `gemini` (when `GEMINI_API_KEY` is provided).
6. **Stage 6 — Guardrail & Grounding Validation Layer ([`src/guardrails.py`](./src/guardrails.py)):**
   Independently enforces the 5-step validation chain (JSON Schema, Category Consistency, Bounding Box Bounds, Claim & Evidence Grounding, Forbidden Inference Check) before routing to `accepted` or `flagged_for_review`.
7. **Stage 7 — Multi-Vector Indexing & Category-Aware Retrieval ([`src/vector_db.py`](./src/vector_db.py)):**
   Stores **visual embeddings** (`64-D`), **semantic embeddings** (`256-D`), and **spatial/geometric data** inside [`outputs/archaeo_knowledge.db`](./outputs/archaeo_knowledge.db) with category-aware query weighting (prioritizing OCR context for field photos, morphology/visual similarity for artifacts, topology for stratigraphy, and motif regions/overlaps for rock art).

---

## CLI Usage

```powershell
# Run full 7-stage verification tests
python -m unittest archaeo_pipeline.tests.test_pipeline -v

# Ingest images into JSON payloads + local SQLite multi-vector database
python -m archaeo_pipeline.src.pipeline ingest --input "archaeo_pipeline\test_images" --extra "download (1).png" --output-dir "archaeo_pipeline\outputs"

# Optional Pass 2 with Gemini (requires GEMINI_API_KEY env var) or local OpenAI-compatible VLM
python -m archaeo_pipeline.src.pipeline ingest --input "archaeo_pipeline\test_images" --vlm-provider gemini --vlm-model "gemini-2.5-flash"

# Category-aware search
python -m archaeo_pipeline.src.pipeline search --query "PDA PG 04 SETT 2 RR 41"
python -m archaeo_pipeline.src.pipeline search --query "refuse pit cuts Layer 5-b"
python -m archaeo_pipeline.src.pipeline search --query "terracotta red" --image "archaeo_pipeline\test_images\02_evidence_two_sherds_scale.jpg"

# Record a human classification correction
python -m archaeo_pipeline.src.pipeline correct --image-id "download (1)" --file-path "download (1).png" --predicted "unknown_or_mixed" --corrected "unknown_or_mixed" --notes "Diagram asset"
```

### Web Frontend (Next.js App Router + TypeScript)

The Next.js UI lives in [`frontend/`](./frontend/) and proxies `/api/*` to the Python backend (`http://127.0.0.1:8765` via [`next.config.mjs`](./frontend/next.config.mjs)):

```powershell
# Terminal 1: Start Python 7-stage backend API
python -m archaeo_pipeline.src.server --port 8765

# Terminal 2: Start Next.js frontend (from archaeo_pipeline/frontend)
.\node_modules\.bin\next.cmd start -p 3000
# (or .\node_modules\.bin\next.cmd dev -p 3000 for hot reload)
```

Open `http://127.0.0.1:3000` in your browser.

---

## Verified Output Summary (`outputs/pipeline_run_summary.json`)

Ran `python -m unittest archaeo_pipeline.tests.test_pipeline -v` (**2/2 passed in `14.520s`**) and ingested all 9 real test assets (`all_guardrail_checks_passed: true`, `flagged_for_human_review_count: 2`):

| Image | Predicted Category | Conf. | Guardrail Status | Key Output Highlight |
| :--- | :--- | :---: | :--- | :--- |
| `01_evidence_sherd_ruler.jpg` | `evidence_image` | `0.9803` | `accepted` | 1 sherd + vertical ruler (`scale_calibrated: false`, `estimated_length_mm: null`) |
| `02_evidence_two_sherds_scale.jpg` | `evidence_image` | `0.9983` | `accepted` | **2 sherds** (`art_001`: `90.05 mm`, `art_002`: `54.13 mm`) calibrated against 5-cm alternating scale bar (`7.4 px/mm`, CV `0.0226`) |
| `03_field_sdw_poo_20_trench.jpg` | `field_photo` | `0.9829` | `accepted` | Slate OCR `"SDW- poo- 20 \| 2020G25 277"` |
| `04_field_pda_pg04_tags.jpg` | `field_photo` | `0.9881` | `flagged_for_review` | `PDA PG 04 \| SETT 2 \| T Io`, ranging poles detected, low-conf OCR flagged for review |
| `05_stratigraphy_west_face.jpg` | `stratigraphic_section` | `0.9400` | `accepted` | Segmented layer & cut polygons, `CUTS`/`ABOVE` topology, `soil_composition: null` |
| `06_stratigraphy_east_wall_levels.jpg` | `stratigraphic_section` | `0.9400` | `accepted` | 10 interior polygons (`Channel`, `Pit feature`, `= rock`), `soil_composition: null` |
| `07_rockart_animals_hands.jpg` | `wall_drawing` | `0.9415` | `accepted` | PCA decorrelation stretch PNG + motif masks + `chronological_sequence: null` |
| `08_rockart_deer_hands.jpg` | `wall_drawing` | `0.9552` | `accepted` | 5 motifs (including deer `142,483 px`) + decorrelation stretch PNG + `chronological_sequence: null` |
| `download (1).png` | `unknown_or_mixed` | `0.4900` | `flagged_for_review` | Diagram abstained safely into human review queue |
