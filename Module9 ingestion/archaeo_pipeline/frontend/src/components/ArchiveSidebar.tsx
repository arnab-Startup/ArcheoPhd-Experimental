"use client";

import { useRef, useState } from "react";
import type { CategoryKey, RecordCounts, RecordSummary } from "@/types/pipeline";

const CATEGORY_LABELS: Record<CategoryKey, string> = {
  evidence_image: "Evidence",
  field_photo: "Field Photo",
  stratigraphic_section: "Stratigraphy",
  wall_drawing: "Rock Art",
  unknown_or_mixed: "Unknown / Mixed",
};

interface Props {
  records: RecordSummary[];
  counts: RecordCounts;
  activeFilter: string;
  selectedId: string | null;
  onFilterChange: (filter: string) => void;
  onSelect: (imageId: string) => void;
  onUpload: (file: File, vlmProvider: string, fieldReportText: string) => Promise<void>;
}

export function ArchiveSidebar({
  records,
  counts,
  activeFilter,
  selectedId,
  onFilterChange,
  onSelect,
  onUpload,
}: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [vlmProvider, setVlmProvider] = useState("offline_deterministic");
  const [fieldReport, setFieldReport] = useState("");
  const [uploadStatus, setUploadStatus] = useState("");
  const [dragOver, setDragOver] = useState(false);

  const handleFile = async (file: File | undefined) => {
    if (!file) return;
    setUploadStatus(`Ingesting ${file.name} (Stages 1–7)...`);
    try {
      await onUpload(file, vlmProvider, fieldReport);
      setUploadStatus(`Indexed ${file.name}`);
    } catch (err) {
      setUploadStatus(`Failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const filters = [
    { key: "all", label: `All (${counts.total || 0})` },
    { key: "evidence_image", label: `Evidence (${counts.evidence_image || 0})` },
    { key: "field_photo", label: `Field (${counts.field_photo || 0})` },
    { key: "stratigraphic_section", label: `Stratigraphy (${counts.stratigraphic_section || 0})` },
    { key: "wall_drawing", label: `Rock Art (${counts.wall_drawing || 0})` },
    { key: "review", label: `Review (${counts.needs_human_review || 0})` },
  ];

  const filtered = records.filter((r) => {
    if (activeFilter === "all") return true;
    if (activeFilter === "review") return r.needs_human_review;
    return r.category === activeFilter;
  });

  return (
    <aside className="panel sidebar">
      <div
        className={`upload-card ${dragOver ? "dragover" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          void handleFile(e.dataTransfer.files?.[0]);
        }}
      >
        <div className="upload-title">Ingest Archaeological Image</div>
        <p className="muted">Drop JPG/PNG here or choose a file to run Stages 1–7.</p>
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          hidden
          onChange={(e) => void handleFile(e.target.files?.[0])}
        />
        <div className="upload-controls">
          <button
            type="button"
            className="btn primary small"
            onClick={() => fileRef.current?.click()}
          >
            Choose Image
          </button>
          <select value={vlmProvider} onChange={(e) => setVlmProvider(e.target.value)}>
            <option value="offline_deterministic">Pass 2: Offline Deterministic</option>
            <option value="local_openai">Pass 2: Local VLM (127.0.0.1)</option>
            <option value="gemini">Pass 2: Gemini (API Key)</option>
          </select>
        </div>
        <details className="report-details">
          <summary>Optional Field Report (Stratigraphy Check)</summary>
          <textarea
            rows={2}
            value={fieldReport}
            onChange={(e) => setFieldReport(e.target.value)}
            placeholder="e.g. Field notes state Layer 5-b cuts refuse pit..."
          />
        </details>
        {uploadStatus && <div className="upload-status">{uploadStatus}</div>}
      </div>

      <div className="filter-pills">
        {filters.map((f) => (
          <button
            key={f.key}
            type="button"
            className={`filter-pill ${activeFilter === f.key ? "active" : ""}`}
            onClick={() => onFilterChange(f.key)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="record-list">
        {filtered.length === 0 ? (
          <div className="muted" style={{ padding: 12 }}>
            No records in this filter.
          </div>
        ) : (
          filtered.map((r) => (
            <button
              key={r.image_id}
              type="button"
              className={`record-item ${r.image_id === selectedId ? "active" : ""}`}
              onClick={() => onSelect(r.image_id)}
            >
              <img
                className="record-thumb"
                src={`/api/image/${encodeURIComponent(r.image_id)}`}
                alt={r.file_name}
                loading="lazy"
              />
              <div className="record-info">
                <div className="record-name">{r.file_name}</div>
                <div className="record-sub">
                  <span>{CATEGORY_LABELS[r.category] ?? r.category}</span>
                  <span>{Math.round(r.confidence * 100)}%</span>
                  <span className={`badge ${r.needs_human_review ? "warn" : "ok"}`}>
                    {r.needs_human_review ? "Review" : "Accepted"}
                  </span>
                </div>
              </div>
            </button>
          ))
        )}
      </div>
    </aside>
  );
}
