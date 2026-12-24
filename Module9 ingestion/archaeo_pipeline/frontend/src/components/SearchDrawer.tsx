"use client";

import type { CategoryKey, SearchHit } from "@/types/pipeline";

const CATEGORY_LABELS: Record<CategoryKey, string> = {
  evidence_image: "Evidence",
  field_photo: "Field Photo",
  stratigraphic_section: "Stratigraphy",
  wall_drawing: "Rock Art",
  unknown_or_mixed: "Unknown / Mixed",
};

interface Props {
  hits: SearchHit[];
  visible: boolean;
  onSelect: (imageId: string) => void;
  onClose: () => void;
}

export function SearchDrawer({ hits, visible, onSelect, onClose }: Props) {
  if (!visible) return null;

  return (
    <section className="search-drawer">
      <div className="drawer-header">
        <strong>Search Results ({hits.length})</strong>
        <button type="button" className="btn small" onClick={onClose}>
          Close
        </button>
      </div>
      <div className="search-results-grid">
        {hits.map((h) => (
          <button
            key={h.image_id}
            type="button"
            className="search-hit"
            onClick={() => onSelect(h.image_id)}
          >
            <div className="search-hit-title">{h.image_id}</div>
            <div className="search-hit-meta">
              {CATEGORY_LABELS[h.category] ?? h.category} · Score {h.score} · Sem{" "}
              {h.semantic_similarity} · Vis {h.visual_similarity}
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
