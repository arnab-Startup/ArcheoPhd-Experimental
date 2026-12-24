export type CategoryKey =
  | "evidence_image"
  | "field_photo"
  | "stratigraphic_section"
  | "wall_drawing"
  | "unknown_or_mixed";

export interface RecordSummary {
  image_id: string;
  file_name: string;
  sha256: string;
  category: CategoryKey;
  confidence: number;
  routing_decision: string;
  guardrail_status: string;
  needs_human_review: boolean;
  has_enhanced_image: boolean;
  created_at_utc: string;
}

export interface RecordCounts {
  total: number;
  evidence_image?: number;
  field_photo?: number;
  stratigraphic_section?: number;
  wall_drawing?: number;
  unknown_or_mixed?: number;
  needs_human_review: number;
}

export interface SearchHit {
  image_id: string;
  category: CategoryKey;
  score: number;
  semantic_similarity: number;
  visual_similarity: number;
  token_overlap: number;
  guardrail_status: string;
  needs_human_review: boolean;
}

export interface OverlayBox {
  key: string;
  label: string;
  bbox: [number, number, number, number];
  color: string;
  kind: string;
  dashed?: boolean;
}

export interface PipelineDetail {
  intake: {
    image_id: string;
    file_name: string;
    file_path: string;
    sha256: string;
    is_duplicate?: boolean;
    duplicate_of_image_id?: string | null;
    width_px: number;
    height_px: number;
    format: string;
    exif?: {
      has_exif?: boolean;
      has_gps?: boolean;
    };
  };
  category_detection: {
    predicted_category: CategoryKey;
    confidence: number;
    routing_decision: string;
    needs_human_review: boolean;
    category_probabilities?: Record<string, number>;
    top_margin?: number;
  };
  pass2_execution?: {
    provider?: string;
    model?: string | null;
    status?: string;
  };
  guardrail_validation: {
    status: string;
    all_checks_passed?: boolean;
    needs_human_review: boolean;
    checks?: Record<string, boolean>;
    violations?: string[];
    nullified_or_flagged?: string[];
  };
  payload: Record<string, unknown>;
}
