"use client";

import { useEffect, useState } from "react";
import type { CategoryKey, PipelineDetail } from "@/types/pipeline";

const CATEGORY_LABELS: Record<CategoryKey, string> = {
  evidence_image: "Evidence",
  field_photo: "Field Photo",
  stratigraphic_section: "Stratigraphy",
  wall_drawing: "Rock Art",
  unknown_or_mixed: "Unknown / Mixed",
};

interface Props {
  detail: PipelineDetail | null;
  onHighlightBox: (key: string) => void;
  onSubmitCorrection: (imageId: string, correctedCategory: CategoryKey, notes: string) => Promise<void>;
}

export function InspectorPanel({ detail, onHighlightBox, onSubmitCorrection }: Props) {
  const [correctedCat, setCorrectedCat] = useState<CategoryKey>("evidence_image");
  const [notes, setNotes] = useState("");
  const [corrStatus, setCorrStatus] = useState("");

  useEffect(() => {
    if (detail) {
      setCorrectedCat(detail.category_detection.predicted_category);
      setNotes("");
      setCorrStatus("");
    }
  }, [detail]);

  if (!detail) {
    return (
      <aside className="panel inspector">
        <div className="inspector-empty">Pipeline inspection details will appear here.</div>
      </aside>
    );
  }

  const intake = detail.intake;
  const cd = detail.category_detection;
  const gv = detail.guardrail_validation;
  const p = detail.payload as Record<string, unknown>;
  const probs = cd.category_probabilities || {};

  const handleCorrect = async (e: React.FormEvent) => {
    e.preventDefault();
    setCorrStatus("Applying correction and re-running pipeline...");
    try {
      await onSubmitCorrection(intake.image_id, correctedCat, notes);
      setCorrStatus("Correction saved & record re-indexed.");
    } catch (err) {
      setCorrStatus(`Error: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <aside className="panel inspector">
      <div className="inspector-content">
        <div className="card">
          <h3>Stage 1 — Image Intake &amp; Integrity</h3>
          <div className="kv-grid">
            <span className="kv-key">Dimensions</span>
            <span className="kv-val">
              {intake.width_px} × {intake.height_px} px ({intake.format})
            </span>
            <span className="kv-key">SHA-256</span>
            <span className="kv-val">
              <code>{intake.sha256.slice(0, 20)}...</code>
            </span>
            <span className="kv-key">EXIF GPS</span>
            <span className="kv-val">{intake.exif?.has_gps ? "Present" : "None"}</span>
          </div>
        </div>

        <div className="card">
          <h3>Stage 2 &amp; 3 — Category Routing</h3>
          <div className="kv-grid" style={{ marginBottom: 8 }}>
            <span className="kv-key">Predicted</span>
            <span className="kv-val">
              <strong>{cd.predicted_category}</strong> ({Math.round(cd.confidence * 100)}%)
            </span>
            <span className="kv-key">Pipeline</span>
            <span className="kv-val">{cd.routing_decision}</span>
            <span className="kv-key">Pass 2 Engine</span>
            <span className="kv-val">{detail.pass2_execution?.provider || "offline"}</span>
          </div>
          {Object.entries(probs)
            .sort((a, b) => b[1] - a[1])
            .map(([k, v]) => (
              <div key={k} className="prob-row">
                <span>{CATEGORY_LABELS[k as CategoryKey] ?? k}</span>
                <div className="prob-track">
                  <div className="prob-fill" style={{ width: `${Math.round(v * 100)}%` }} />
                </div>
                <span>{(v * 100).toFixed(1)}%</span>
              </div>
            ))}
        </div>

        {cd.predicted_category === "evidence_image" && (
          <div className="card">
            <h3>Evidence Measurements &amp; Scale</h3>
            <div className="kv-grid" style={{ marginBottom: 8 }}>
              <span className="kv-key">Scale Detected</span>
              <span className="kv-val">{p.scale_bar_detected ? "Yes" : "No"}</span>
              <span className="kv-key">Calibrated</span>
              <span className="kv-val">
                {p.scale_calibrated ? `Yes (${String(p.px_per_mm)} px/mm)` : "No"}
              </span>
              <span className="kv-key">Material / Date</span>
              <span className="kv-val">
                material_claim: {String(p.material_claim)} | absolute_date: {String(p.absolute_date)}
              </span>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Pixels</th>
                  <th>Est. Length</th>
                  <th>Color</th>
                </tr>
              </thead>
              <tbody>
                {((p.artifacts as Array<Record<string, unknown>>) || []).map((a) => (
                  <tr
                    key={String(a.artifact_id)}
                    className="clickable"
                    onClick={() => onHighlightBox(String(a.artifact_id))}
                  >
                    <td>{String(a.artifact_id)}</td>
                    <td>
                      {String(a.major_axis_px)} × {String(a.minor_axis_px)} px
                    </td>
                    <td>
                      {a.estimated_length_mm != null
                        ? `${String(a.estimated_length_mm)} mm`
                        : "null (uncalibrated)"}
                    </td>
                    <td>{String(a.dominant_color_profile)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {cd.predicted_category === "field_photo" && (
          <div className="card">
            <h3>Field Context &amp; OCR</h3>
            {(() => {
              const ctx = (p.ocr_context as Record<string, unknown>) || {};
              const tags = (p.context_tags as Array<Record<string, unknown>>) || [];
              return (
                <>
                  <div className="kv-grid" style={{ marginBottom: 8 }}>
                    <span className="kv-key">Site</span>
                    <span className="kv-val">{String(ctx.parsed_site || "—")}</span>
                    <span className="kv-key">Trench / Sector</span>
                    <span className="kv-val">
                      {String(ctx.parsed_trench || "—")} / {String(ctx.parsed_sector || "—")}
                    </span>
                    <span className="kv-key">Layer / Context</span>
                    <span className="kv-val">{String(ctx.parsed_layer || "—")}</span>
                    <span className="kv-key">Ranging Pole</span>
                    <span className="kv-val">{p.ranging_pole_detected ? "Detected" : "Not detected"}</span>
                    <span className="kv-key">North Arrow</span>
                    <span className="kv-val">{p.north_arrow_detected ? "Detected" : "Not detected"}</span>
                  </div>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Context Tag</th>
                        <th>Conf.</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {tags.length === 0 ? (
                        <tr>
                          <td colSpan={3}>No standalone context tags</td>
                        </tr>
                      ) : (
                        tags.map((t, i) => (
                          <tr
                            key={`tag_${i}`}
                            className="clickable"
                            onClick={() => onHighlightBox(`tag_${i}`)}
                          >
                            <td>{String(t.text)}</td>
                            <td>{Math.round(Number(t.confidence || 0) * 100)}%</td>
                            <td>
                              <span className={`badge ${t.needs_human_review ? "warn" : "ok"}`}>
                                {t.needs_human_review ? "Review" : "OK"}
                              </span>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </>
              );
            })()}
          </div>
        )}

        {cd.predicted_category === "stratigraphic_section" && (
          <div className="card">
            <h3>
              Stratigraphic Topology ({((p.segmented_polygons as unknown[]) || []).length} contexts)
            </h3>
            {Boolean(p.contradiction_alert) && (
              <div className="alert-banner">
                <strong>Contradiction Alert:</strong>{" "}
                {JSON.stringify((p.contradiction_alert as Record<string, unknown>).conflicts)}
              </div>
            )}
            {Boolean(p.harris_dag) && (() => {
              const dag = p.harris_dag as Record<string, unknown>;
              return (
                <div className="kv-grid" style={{ marginBottom: 8 }}>
                  <span className="kv-key">Harris DAG</span>
                  <span className="kv-val">
                    {dag.is_acyclic ? "Acyclic (Valid)" : "Cycle Detected"} · {String(dag.node_count)} nodes / {String(dag.edge_count)} edges
                  </span>
                  <span className="kv-key">Export</span>
                  <span className="kv-val">
                    <a
                      href={`/api/records/${encodeURIComponent(intake.image_id)}/harris`}
                      download={`${intake.image_id}_harris.graphml`}
                      style={{ color: "var(--cyan)" }}
                    >
                      Download GraphML
                    </a>
                  </span>
                </div>
              );
            })()}
            <table className="data-table">
              <thead>
                <tr>
                  <th>Subject</th>
                  <th>Rel.</th>
                  <th>Object</th>
                  <th>Border</th>
                </tr>
              </thead>
              <tbody>
                {((p.draft_topology as Array<Record<string, unknown>>) || [])
                  .slice(0, 15)
                  .map((e, i) => (
                    <tr
                      key={`topo_${i}`}
                      className="clickable"
                      onClick={() => onHighlightBox(`topo_${i}`)}
                    >
                      <td>{String(e.subject)}</td>
                      <td>
                        <strong>{String(e.predicate)}</strong>
                      </td>
                      <td>{String(e.object)}</td>
                      <td>{String(e.contact_pixels)} px</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        )}

        {cd.predicted_category === "wall_drawing" && (
          <div className="card">
            <h3>Rock Art Motifs &amp; Mask Overlaps</h3>
            <div className="kv-grid" style={{ marginBottom: 8 }}>
              <span className="kv-key">Total Motifs</span>
              <span className="kv-val">{String(p.total_motifs_detected)}</span>
              <span className="kv-key">Chronology</span>
              <span className="kv-val">null (not inferred from overlap)</span>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Class</th>
                  <th>Area</th>
                  <th>Color</th>
                </tr>
              </thead>
              <tbody>
                {((p.motifs as Array<Record<string, unknown>>) || []).map((m) => (
                  <tr
                    key={String(m.id)}
                    className="clickable"
                    onClick={() => onHighlightBox(String(m.id))}
                  >
                    <td>{String(m.id)}</td>
                    <td>{String(m.category)}</td>
                    <td>{String(m.mask_area_px)} px</td>
                    <td>{String(m.dominant_color_profile)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="card">
          <h3>Stage 6 — Guardrail Validation</h3>
          <div className="checks-list">
            {Object.entries(gv.checks || {}).map(([k, ok]) => (
              <span key={k} className={`badge ${ok ? "ok" : "danger"}`}>
                {ok ? "✓" : "✗"} {k}
              </span>
            ))}
          </div>
          {(gv.nullified_or_flagged || []).length > 0 && (
            <div className="muted" style={{ marginTop: 6 }}>
              Actions: {(gv.nullified_or_flagged || []).join(", ")}
            </div>
          )}
        </div>

        <div className="card">
          <h3>Human Review &amp; Category Correction</h3>
          <form className="review-form" onSubmit={(e) => void handleCorrect(e)}>
            <select
              value={correctedCat}
              onChange={(e) => setCorrectedCat(e.target.value as CategoryKey)}
            >
              {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl} ({k})
                </option>
              ))}
            </select>
            <input
              type="text"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional review notes..."
            />
            <button type="submit" className="btn primary small">
              Save Correction &amp; Re-run Pipeline
            </button>
          </form>
          {corrStatus && (
            <div className="muted" style={{ marginTop: 6 }}>
              {corrStatus}
            </div>
          )}
        </div>

        <div className="card">
          <h3>Standards Export &amp; Raw Payload</h3>
          <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
            <a
              className="btn small"
              href={`/api/records/${encodeURIComponent(intake.image_id)}/cidoc`}
              download={`${intake.image_id}_cidoc_crm.jsonld`}
              style={{ textDecoration: "none" }}
            >
              Export CIDOC CRM (JSON-LD)
            </a>
          </div>
          <details>
            <summary style={{ cursor: "pointer", fontSize: 12 }}>
              Inspect Raw Payload JSON
            </summary>
            <pre className="raw-json">{JSON.stringify(p, null, 2)}</pre>
          </details>
        </div>
      </div>
    </aside>
  );
}
