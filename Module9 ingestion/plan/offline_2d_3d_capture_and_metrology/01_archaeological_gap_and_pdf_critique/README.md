# 01 — Archaeological Research Gap & Critical Review of the Original PDF

> **Reviewed Document:** [`Archaeological Pipeline Architecture.pdf`](../../../Archaeological%20Pipeline%20Architecture.pdf) (24 pages)  
> **Superseded By / Rules Reference:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md)

---

## 1. Is This a Real Gap in Archaeological Research?

**Yes — specifically for legacy/"dark" archive ingestion and post-excavation photo triage**, though not uniformly across all fieldwork.

### Where the Gap Is Genuine
* **Post-Excavation Mechanical Bottleneck:** Commercial CRM projects and research digs generate 5,000–25,000+ raw photographs per campaign (`DSC_0042.JPG`) alongside paper registers, field slates, find trays, and scanned section drawings. Reconciling images to contexts and conforming to FAIR archive standards (ADS, tDAR, Open Context, Arches) routinely consumes hundreds of specialist hours.
* **Context-Blind Multimodal RAG Failure:** Generic vision-language retrieval treats excavation trench photos, isolated sherd shots, and section drawings identically inside one embedding space. The PDF's insight that field photos must prioritize **site, trench, layer, and feature context** over visual similarity (p. 12) is fundamentally correct.
* **VLM Hallucination Control:** General-purpose VLMs frequently hallucinate cultures, dynasties, chemical composition, and absolute dates from visual appearance alone. Explicit backend nullification of unsupported claims addresses a major trust barrier.

### Where the Need Is Less Universal
* Modern born-digital excavations using field GIS/data-capture tools (e.g., QField, Esri Survey123, FAIMS, KoboToolbox) already bind photo IDs to context numbers and coordinates at capture time. Consequently, field-slate OCR primarily serves **legacy archives, mixed paper/digital teams, and under-resourced expeditions**.

---

## 2. Critical Weaknesses in the Original PDF Design

### A. Cloud-Only Processing Violates Data Sovereignty & Heritage Law
* Pass 2 hardwires **cloud Gemini** across all four pipelines (pp. 2, 3, 6, 8, 10, 13, 17, 20), while Category 2 explicitly includes **Burials** (p. 4).
* Uploading unpublished excavation photos, embedded GPS coordinates, or ancestral burial records to third-party cloud APIs conflicts with **NAGPRA**, the **CARE Principles**, national heritage legislation (e.g., Italy's *Codice dei Beni Culturali*, Egypt's Law 117/1983), looting prevention, and PhD pre-defense embargoes.

### B. "Fake Precision" & Flawed Computer Vision Assumptions
1. **Uncalibrated Single-View 2D Millimeter Claims (Category 1, p. 9):** Reporting `"estimated_length_mm": 54.2` from an arbitrary photograph without camera calibration, lens-distortion removal, or coplanarity verification creates false metrological precision. Oblique trench shots (pp. 10–11) and curved ceramic rims introduce millimeter-to-centimeter parallax errors.
2. **Bbox IoU Used as Rock-Art Superimposition (Category 4, pp. 18–19):** Page 19 acknowledges that *"Bounding-box IoU measures geometric overlap, not definitive superimposition,"* yet page 18's schema still outputs `"superimpositions": [{"pair": ["m1", "m2"], "iou_overlap_score": 0.45}]`. Non-touching diagonal or L-shaped motifs routinely exhibit high bbox IoU without physical pigment overlap.
3. **2D Section Polygon Segmentation ≠ Harris Matrix (Category 3, pp. 13–15):** Real section drawings contain layers split into disconnected polygons by intrusive cuts (e.g., `B`, `C`, `D`, `E` split across left/right sides of the channel/pit on p. 14), unlabelled fills, geological hatching conventions, and arbitrary vs. natural levels. Moreover, a single 2D trench wall cannot determine 3D site-wide stratigraphic matrices.

### C. Incomplete 4-Category Archive Taxonomy
Real archives contain large volumes of image classes outside `{evidence_image, field_photo, stratigraphic_section, wall_drawing}`:
* Top-down excavation **plan drawings & site GIS maps**
* Inked **ceramic/lithic profile plates** (such as *"PDF Plates"* shown in [`download (1).png`](../../../download%20(1).png))
* **Multi-object bulk find trays** (10–50 sherds in one frame)
* **Harris Matrix diagrams**, **handwritten context sheets/registers**, **aerial/LiDAR rasters**, and **osteology/microscopy**

Routing all of these into `unknown_or_mixed` forces an unacceptably large fraction of an archive back into manual triage.

### D. Missing JSON Provenance, Standards Export, & Internal Spec Consistency
* **Prose vs. Schema Gap:** Page 21 states that claims should link to valid boxes/segments and retain OCR coordinates and extraction confidence, yet none of the example JSON payloads (pp. 8–18) contain OCR bboxes, confidence scores, or field provenance.
* **Dead-End Schemas:** Output fields lack deterministic mapping to **CIDOC CRM / CRMarchaeo / CRMdig**, **Getty AAT / PeriodO**, **GraphML / Extended Matrix**, or repository manifest templates (ADS, tDAR, Open Context).
* **Toy Examples Contradicting Embedded Photos Inside the PDF:**
  * **Page 8:** Photo depicts **two** painted sherds, while the expected JSON handles only **one** `bounding_box_px` and one `morphology` block.
  * **Page 11:** Photo contains tilted slate `PDA PG 04 / 23 09 04 / SETT 2 / T 10`, marker `RR 41`, and four soil tags (`US 205`, `US 206`, `US 212`, `US 222`), while the JSON simplifies to `"Site 4, Tr B3, L2"`.
  * **Page 14:** Drawing shows `Level A..F`, `Channel Feature`, and `Pit feature`, whereas caption/JSON cites `"Pit A"` and `"Layer 3"`.
  * **Page 17:** Handprints lie mostly below the deer's belly, whereas caption states *"painted over its hindquarters"* and cites `0.45` bbox IoU.

### E. Missing Fast Human-in-the-Loop (HITL) Triage UX
Flagging uncertain OCR, low classifier confidence, and stratigraphic contradictions without a keyboard-first batch review interface turns a 10,000-photo review queue into more work than existing Lightroom/Excel workflows.

---

## 3. Final Verdict

| Question | Judgment |
| :--- | :--- |
| **Is the problem real?** | **Yes** — legacy dark-archive ingestion, contextual retrieval, and find/photo triage are major operational bottlenecks. |
| **Would the original PDF design succeed as-is?** | **No** — cloud-only processing, uncalibrated 2D mm claims, missing multi-instance/provenance schemas, narrow categories, and missing batch review UI block real adoption. |
| **How to make it genuinely useful?** | Lock down **local-first sovereignty, honest 2D/3D metrology, pixel-locked array-native provenance, CIDOC CRM interoperability, and fast HITL triage** — which [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md) now enforces. |
