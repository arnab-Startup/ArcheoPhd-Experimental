"use client";

import type { CategoryKey, OverlayBox, PipelineDetail } from "@/types/pipeline";

const CATEGORY_LABELS: Record<CategoryKey, string> = {
  evidence_image: "Evidence",
  field_photo: "Field Photo",
  stratigraphic_section: "Stratigraphy",
  wall_drawing: "Rock Art",
  unknown_or_mixed: "Unknown / Mixed",
};

const LAYER_COLORS = {
  artifact: "#e09f3e",
  scale: "#4ea8de",
  signboard: "#5c7cfa",
  context_tag: "#3ea873",
  polygon: "#b178e8",
  topology: "#d46a3e",
  motif: "#e86aa8",
  superimposition: "#d9534f",
};

function collectOverlayBoxes(detail: PipelineDetail): OverlayBox[] {
  const payload = detail.payload as Record<string, unknown>;
  const cat = detail.category_detection.predicted_category;
  const boxes: OverlayBox[] = [];

  if (cat === "evidence_image") {
    const artifacts = (payload.artifacts as Array<Record<string, unknown>>) || [];
    for (const a of artifacts) {
      if (Array.isArray(a.bounding_box_px)) {
        const mm =
          a.estimated_length_mm != null
            ? ` (${a.estimated_length_mm} mm)`
            : " (uncalibrated)";
        boxes.push({
          key: String(a.artifact_id),
          label: `${a.artifact_id}${mm}`,
          bbox: a.bounding_box_px as [number, number, number, number],
          color: LAYER_COLORS.artifact,
          kind: "Artifact",
        });
      }
    }
    const scales = (payload.scale_references as Array<Record<string, unknown>>) || [];
    for (const s of scales) {
      if (Array.isArray(s.bbox_px)) {
        const cal = s.calibration as Record<string, unknown> | undefined;
        boxes.push({
          key: String(s.scale_id),
          label: `${s.scale_id} (${cal?.calibrated ? `${cal.px_per_mm} px/mm` : "uncalibrated"})`,
          bbox: s.bbox_px as [number, number, number, number],
          color: LAYER_COLORS.scale,
          kind: "Scale Bar",
        });
      }
    }
  } else if (cat === "field_photo") {
    const signboards = (payload.signboards as Array<Record<string, unknown>>) || [];
    for (const s of signboards) {
      boxes.push({
        key: String(s.signboard_id),
        label: `${s.signboard_id}: ${s.raw_text}`,
        bbox: s.bbox_px as [number, number, number, number],
        color: LAYER_COLORS.signboard,
        kind: "Field Slate",
      });
    }
    const tags = (payload.context_tags as Array<Record<string, unknown>>) || [];
    tags.forEach((t, i) => {
      boxes.push({
        key: `tag_${i}`,
        label: `${t.text} (${Math.round(Number(t.confidence || 0) * 100)}%)`,
        bbox: t.bbox_px as [number, number, number, number],
        color: LAYER_COLORS.context_tag,
        kind: "Context Tag",
      });
    });
    const poles = (payload.ranging_poles as Array<Record<string, unknown>>) || [];
    for (const p of poles) {
      boxes.push({
        key: String(p.pole_id),
        label: String(p.pole_id),
        bbox: p.bbox_px as [number, number, number, number],
        color: LAYER_COLORS.scale,
        kind: "Ranging Pole",
      });
    }
  } else if (cat === "stratigraphic_section") {
    const polys = (payload.segmented_polygons as Array<Record<string, unknown>>) || [];
    for (const ctx of polys) {
      const bboxes = (ctx.polygon_bboxes_px as Array<[number, number, number, number]>) || [];
      bboxes.forEach((b, idx) => {
        boxes.push({
          key: `${ctx.context_id}_${idx}`,
          label: `${ctx.context_id} (${ctx.unit_type})`,
          bbox: b,
          color: LAYER_COLORS.polygon,
          kind: "Unit Polygon",
        });
      });
    }
    const edges = (payload.draft_topology as Array<Record<string, unknown>>) || [];
    edges.slice(0, 12).forEach((edge, i) => {
      if (Array.isArray(edge.interface_bbox_px)) {
        boxes.push({
          key: `topo_${i}`,
          label: `${edge.subject} ${edge.predicate} ${edge.object}`,
          bbox: edge.interface_bbox_px as [number, number, number, number],
          color: LAYER_COLORS.topology,
          kind: "Interface",
          dashed: true,
        });
      }
    });
  } else if (cat === "wall_drawing") {
    const motifs = (payload.motifs as Array<Record<string, unknown>>) || [];
    for (const m of motifs) {
      boxes.push({
        key: String(m.id),
        label: `${m.id} (${m.category}, ${m.mask_area_px} px)`,
        bbox: m.bbox_px as [number, number, number, number],
        color: LAYER_COLORS.motif,
        kind: "Motif",
      });
    }
    const sups = (payload.superimpositions as Array<Record<string, unknown>>) || [];
    sups.forEach((s, i) => {
      if (Array.isArray(s.interface_bbox_px)) {
        const pair = (s.pair as string[]) || [];
        boxes.push({
          key: `sup_${i}`,
          label: `${pair.join(" ∩ ")} (mask IoU ${s.mask_iou})`,
          bbox: s.interface_bbox_px as [number, number, number, number],
          color: LAYER_COLORS.superimposition,
          kind: "Mask Overlap",
          dashed: true,
        });
      }
    });
  }
  return boxes;
}

export type ImageVariant = "original" | "pca" | "yre" | "ybk";

interface Props {
  detail: PipelineDetail | null;
  showBoxes: boolean;
  imageVariant: ImageVariant;
  highlightedBoxKey: string | null;
  onToggleBoxes: () => void;
  onChangeVariant: (variant: ImageVariant) => void;
  onSelectBox: (key: string) => void;
}

export function GroundedCanvas({
  detail,
  showBoxes,
  imageVariant,
  highlightedBoxKey,
  onToggleBoxes,
  onChangeVariant,
  onSelectBox,
}: Props) {
  if (!detail) {
    return (
      <section className="panel canvas-panel">
        <div className="viewport">
          <div className="stage-empty">
            Select an indexed asset from the left panel or upload a new image.
          </div>
        </div>
      </section>
    );
  }

  const intake = detail.intake;
  const cat = detail.category_detection.predicted_category;
  const gStatus = detail.guardrail_validation?.status || "accepted";
  const hasChannels = Boolean(detail.payload?.enhanced_channels);
  const boxes = showBoxes ? collectOverlayBoxes(detail) : [];

  const legendMap = new Map<string, string>();
  for (const b of boxes) {
    if (!legendMap.has(b.kind)) legendMap.set(b.kind, b.color);
  }

  return (
    <section className="panel canvas-panel">
      <div className="canvas-toolbar">
        <div className="canvas-title-wrap">
          <h2>{intake.file_name}</h2>
          <span className="badge-row">
            <span className="badge">{CATEGORY_LABELS[cat] ?? cat}</span>
            <span className={`badge ${gStatus === "accepted" ? "ok" : "warn"}`}>
              {gStatus}
            </span>
            {intake.is_duplicate && <span className="badge danger">Duplicate Hash</span>}
          </span>
        </div>
        <div className="canvas-actions">
          <button
            type="button"
            className={`btn small ${showBoxes ? "active" : ""}`}
            onClick={onToggleBoxes}
          >
            {showBoxes ? "Boxes: On" : "Boxes: Off"}
          </button>
          {hasChannels &&
            (["original", "pca", "yre", "ybk"] as ImageVariant[]).map((v) => (
              <button
                key={v}
                type="button"
                className={`btn small ${imageVariant === v ? "active" : ""}`}
                onClick={() => onChangeVariant(v)}
              >
                {v.toUpperCase()}
              </button>
            ))}
        </div>
      </div>

      <div className="viewport">
        <div className="image-stage">
          <img
            src={`/api/image/${encodeURIComponent(intake.image_id)}?variant=${imageVariant}`}
            alt={intake.file_name}
          />
          <svg
            className="bbox-overlay"
            viewBox={`0 0 ${intake.width_px} ${intake.height_px}`}
            preserveAspectRatio="none"
          >
            {boxes.map((b) => {
              const [x1, y1, x2, y2] = b.bbox;
              const w = Math.max(1, x2 - x1);
              const h = Math.max(1, y2 - y1);
              const hl = highlightedBoxKey === b.key ? "highlighted" : "";
              return (
                <rect
                  key={b.key}
                  className={`bbox-rect ${hl}`}
                  x={x1}
                  y={y1}
                  width={w}
                  height={h}
                  stroke={b.color}
                  fill={b.color}
                  strokeDasharray={b.dashed ? "8 5" : undefined}
                  onClick={() => onSelectBox(b.key)}
                >
                  <title>{b.label}</title>
                </rect>
              );
            })}
          </svg>
        </div>
      </div>

      <div className="canvas-legend">
        {Array.from(legendMap.entries()).map(([kind, color]) => (
          <span key={kind} className="legend-item">
            <span className="legend-swatch" style={{ background: color }} />
            {kind}
          </span>
        ))}
      </div>
    </section>
  );
}
