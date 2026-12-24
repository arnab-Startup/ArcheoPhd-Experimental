# 06 — Tiered 2D + 3D Integration Plan & Phase Scope Boundary

> **Parent Plan:** [`README.md`](../README.md)  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md)

---

## 1. Strict Phase Alignment (Respecting Section 3 & 4 Scope Lock)

Per Section 3 and Section 4 of [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md), **Phase 0 MUST remain narrowly locked** to the offline static-image vertical slice (5–10 real test images). Live DSLR tethering and multi-view 3D SfM plug in cleanly in subsequent phases without rewriting the JSON schema.

| Phase | Scope | Metrology Behavior |
| :--- | :--- | :--- |
| **Phase 0 (Current MVP Lock)** | Offline Pass 1 (OpenCV/OCR) + Pass 2 (local GGUF VLM) on 5–10 static test images; sensitivity gate; array-native pixel-locked JSON | Arbitrary/legacy photos emit `"calibration_status": "uncalibrated"` with pixel dimensions only (`estimated_length_mm: null`). Optional ChArUco/scale test only if rigid calibration parameters exist. |
| **Phase 1 (Core Expansion & 2D Guided Capture)** | Two-axis router (**Modality × Subject**), Pass 1.5 crop for bulk trays/plates, plus **Studio 2D OpenCV + ChArUco Calibration Mode** (`digiCamControl` watch folder / SD-card import) | Calibrated copy-stand images passing tilt (`< 3°`) & homography (`< 1.0 px`) emit `"calibration_status": "calibrated_planar_2d"` with pixel-locked boxes and explicit planar thickness caveat. |
| **Phase 2 (3D SfM Integration & Standards Export)** | **`pycolmap` + `aruco-estimator`** (or MicMac/Meshroom) worker for curved ceramics and trenches; **CIDOC CRM / CRMarchaeo v2.0 / CRMdig (`D29`)** export; batch HITL review UI | Multi-view reconstructions emit `"calibration_status": "calibrated_3d_sfm"` with metric mesh/orthophoto provenance (`±` error estimate) mapped deterministically to CRMdig/CRMarchaeo measurement nodes. |

---

## 2. Rule-Compliant Calibration Schema Contract (Rule 2.2 & Rule 2.3)

Every artifact entry in `artifacts[]` carries pixel-locked provenance and honest calibration state so **no downstream module can confuse an uncalibrated pixel crop with a calibrated millimeter measurement**:

### Case A — Uncalibrated Legacy Photo (Phase 0 Default)
```json
{
  "artifacts": [
    {
      "artifact_id": "art_001",
      "bbox_px": {
        "value": [120, 45, 510, 480],
        "confidence": 0.94,
        "bbox_px": [120, 45, 510, 480],
        "source": "pass1_seg_local",
        "review_required": false
      },
      "calibration_status": "uncalibrated",
      "pixel_dimensions": {
        "major_axis_px": 412.5,
        "minor_axis_px": 284.0
      },
      "metric_dimensions_mm": null,
      "calibration_diagnostics": {
        "reason": "no_verified_planar_target_or_camera_profile"
      }
    }
  ]
}
```

### Case B — Calibrated 2D Planar Studio Capture (OpenCV + Rigid ChArUco Mat)
```json
{
  "artifacts": [
    {
      "artifact_id": "art_001",
      "bbox_px": {
        "value": [310, 220, 740, 610],
        "confidence": 0.98,
        "bbox_px": [310, 220, 740, 610],
        "source": "pass1_opencv_charuco_rectified",
        "review_required": false
      },
      "calibration_status": "calibrated_planar_2d",
      "pixel_dimensions": {
        "major_axis_px": 542.0,
        "minor_axis_px": 310.0
      },
      "metric_dimensions_mm": {
        "major_axis_mm": 54.2,
        "minor_axis_mm": 31.0,
        "px_per_mm": 10.0,
        "planar_only_parallax_caveat": true
      },
      "calibration_diagnostics": {
        "camera_profile_id": "canon_r7_50mm_f8",
        "calibration_rms_px": 0.34,
        "homography_reprojection_err_px": 0.42,
        "tilt_deg": 1.4
      }
    }
  ]
}
```

### Case C — Calibrated 3D SfM Capture (`pycolmap` + `aruco-estimator`)
```json
{
  "calibration_status": "calibrated_3d_sfm",
  "source_engine": "pycolmap_aruco_estimator",
  "input_frame_count": 24,
  "mesh_path": "local://reconstructions/art_001/fused_metric.ply",
  "metric_dimensions_mm": {
    "max_length_mm": 54.4,
    "max_width_mm": 31.2,
    "max_thickness_mm": 11.8,
    "estimated_scale_error_mm": 0.35
  }
}
```

---

## 3. Immediate Next Action (Staying Within Phase 0)

1. Implement the **Phase 0** static pipeline first (`Pass 1 local CV/OCR` + `Sensitivity Gate` + `Pass 2 local Qwen/VLM` + `Rule 2.2/2.3 validator`) using real test photos, defaulting uncalibrated shots strictly to `calibration_status: "uncalibrated"`.
2. Prepare one rigid, caliper-measured **ChArUco studio board** and run `cv::aruco::calibrateCameraCharuco` on your DSLR + prime lens so you have real calibrated test images ready for **Phase 1** without changing the pipeline schema.
