"use client";

import { useCallback, useEffect, useState } from "react";
import { ArchiveSidebar } from "@/components/ArchiveSidebar";
import { GroundedCanvas, type ImageVariant } from "@/components/GroundedCanvas";
import { InspectorPanel } from "@/components/InspectorPanel";
import { SearchDrawer } from "@/components/SearchDrawer";
import type {
  CategoryKey,
  PipelineDetail,
  RecordCounts,
  RecordSummary,
  SearchHit,
} from "@/types/pipeline";

export default function HomePage() {
  const [records, setRecords] = useState<RecordSummary[]>([]);
  const [counts, setCounts] = useState<RecordCounts>({ total: 0, needs_human_review: 0 });
  const [activeFilter, setActiveFilter] = useState("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<PipelineDetail | null>(null);
  const [showBoxes, setShowBoxes] = useState(true);
  const [imageVariant, setImageVariant] = useState<ImageVariant>("original");
  const [highlightedBoxKey, setHighlightedBoxKey] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchCategory, setSearchCategory] = useState("");
  const [searchUseImage, setSearchUseImage] = useState(false);
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [drawerVisible, setDrawerVisible] = useState(false);

  const selectRecord = useCallback(async (imageId: string) => {
    setSelectedId(imageId);
    setHighlightedBoxKey(null);
    setImageVariant("original");
    const res = await fetch(`/api/records/${encodeURIComponent(imageId)}`);
    if (res.ok) {
      const detail = (await res.json()) as PipelineDetail;
      setSelectedDetail(detail);
    }
  }, []);

  const loadRecords = useCallback(
    async (preferId: string | null = null) => {
      const res = await fetch("/api/records");
      if (!res.ok) return;
      const data = (await res.json()) as {
        counts: RecordCounts;
        records: RecordSummary[];
      };
      setRecords(data.records || []);
      setCounts(data.counts || { total: 0, needs_human_review: 0 });

      const target =
        preferId ||
        (selectedId && data.records.some((r) => r.image_id === selectedId)
          ? selectedId
          : data.records[0]?.image_id) ||
        null;
      if (target) {
        await selectRecord(target);
      }
    },
    [selectedId, selectRecord]
  );

  useEffect(() => {
    void loadRecords();
  }, []);

  const handleUpload = async (file: File, vlmProvider: string, fieldReportText: string) => {
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(new Error("Failed to read file"));
      reader.readAsDataURL(file);
    });

    const res = await fetch("/api/ingest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: file.name,
        image_base64: dataUrl,
        field_report_text: fieldReportText.trim() || null,
        vlm_provider: vlmProvider,
      }),
    });
    const body = (await res.json()) as PipelineDetail & { error?: string };
    if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
    await loadRecords(body.intake.image_id);
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim() && !searchUseImage) return;
    const res = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: searchQuery.trim(),
        category: searchCategory || null,
        query_image_id: searchUseImage ? selectedId : null,
        top_k: 6,
      }),
    });
    if (!res.ok) return;
    const data = (await res.json()) as { hits: SearchHit[] };
    setSearchHits(data.hits || []);
    setDrawerVisible(true);
  };

  const handleSubmitCorrection = async (
    imageId: string,
    correctedCategory: CategoryKey,
    notes: string
  ) => {
    const res = await fetch("/api/correct", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        image_id: imageId,
        corrected_category: correctedCategory,
        notes,
        rerun: true,
      }),
    });
    const body = (await res.json()) as { error?: string };
    if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
    await loadRecords(imageId);
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">A</div>
          <div>
            <h1>ArchaeoPipeline</h1>
            <p className="subtitle">7-Stage Category-Aware Ingestion &amp; Visual Grounding</p>
          </div>
        </div>

        <form className="search-bar" onSubmit={(e) => void handleSearch(e)}>
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search archive (e.g. PDA PG 04, refuse pit cuts Layer 5-b, terracotta red)..."
            autoComplete="off"
          />
          <select value={searchCategory} onChange={(e) => setSearchCategory(e.target.value)}>
            <option value="">Auto Category</option>
            <option value="evidence_image">Evidence</option>
            <option value="field_photo">Field Photo</option>
            <option value="stratigraphic_section">Stratigraphy</option>
            <option value="wall_drawing">Rock Art</option>
          </select>
          <label className="checkbox-pill">
            <input
              type="checkbox"
              checked={searchUseImage}
              onChange={(e) => setSearchUseImage(e.target.checked)}
            />
            <span>+ Visual Match</span>
          </label>
          <button type="submit" className="btn primary">
            Search
          </button>
        </form>

        <div className="header-stats">
          <span className="stat-pill">{counts.total || 0} Indexed</span>
          <span className={`stat-pill ${counts.needs_human_review ? "warn" : ""}`}>
            {counts.needs_human_review || 0} Review Queue
          </span>
        </div>
      </header>

      <SearchDrawer
        hits={searchHits}
        visible={drawerVisible}
        onSelect={(id) => void selectRecord(id)}
        onClose={() => setDrawerVisible(false)}
      />

      <main className="workspace">
        <ArchiveSidebar
          records={records}
          counts={counts}
          activeFilter={activeFilter}
          selectedId={selectedId}
          onFilterChange={setActiveFilter}
          onSelect={(id) => void selectRecord(id)}
          onUpload={handleUpload}
        />

        <GroundedCanvas
          detail={selectedDetail}
          showBoxes={showBoxes}
          imageVariant={imageVariant}
          highlightedBoxKey={highlightedBoxKey}
          onToggleBoxes={() => setShowBoxes((v) => !v)}
          onChangeVariant={setImageVariant}
          onSelectBox={setHighlightedBoxKey}
        />

        <InspectorPanel
          detail={selectedDetail}
          onHighlightBox={setHighlightedBoxKey}
          onSubmitCorrection={handleSubmitCorrection}
        />
      </main>
    </div>
  );
}
