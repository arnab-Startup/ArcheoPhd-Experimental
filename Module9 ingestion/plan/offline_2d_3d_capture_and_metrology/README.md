# Offline 2D/3D Calibrated Capture & Metrology Plan (Module 9 Ingestion)

> **Location:** `experimental/Module9 ingestion/plan/offline_2d_3d_capture_and_metrology/`  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../architecture_source_of_truth_rules.md)  
> **Reviewed Specification:** [`Archaeological Pipeline Architecture.pdf`](../../Archaeological%20Pipeline%20Architecture.pdf)  
> **Status:** Planning & Reference Architecture (Phase-Gated)

---

## Executive Summary

This plan consolidates our critical evaluation of [`Archaeological Pipeline Architecture.pdf`](../../Archaeological%20Pipeline%20Architecture.pdf), hardware capture realities (DSLR/mirrorless vs. smartphones), physics-grounded 2D and 3D computer vision packages, real accuracy bounds, and a tiered integration path aligned strictly with [`architecture_source_of_truth_rules.md`](../../architecture_source_of_truth_rules.md).

Core conclusions:
1. **The underlying gap is real** in legacy/"dark" archive rescue and post-excavation photo triage, **but** the original PDF design fails under real-world archaeological, legal, and metrological scrutiny (cloud-only Gemini on burials/embargoed sites, single-view 2D millimeter claims on 3D objects, bounding-box IoU rock-art superimposition, missing archival categories, and non-standard JSON without provenance).
2. **Professionals shoot with DSLRs/mirrorless cameras, not phones**, and these cameras **can** be integrated offline with OpenCV via **digiCamControl** (Windows USB tethering + watch folder), **`libgphoto2`** (Linux/macOS), or **SD-card batch ingestion** with EXIF-linked lens calibration profiles.
3. **One method cannot cover both speed and 3D accuracy.** A scientifically honest system needs **two calibrated modes** on top of the Phase 0 uncalibrated baseline:
   * **Tier A — Fast 2D Planar Mode (OpenCV + Rigid ChArUco Mat):** Sub-millimeter planar accuracy for flat, low-relief lab finds, gated by tilt and reprojection checks plus explicit Z-parallax warnings.
   * **Tier B — Exact 3D Mode (`pycolmap` + `aruco-estimator` / MicMac / Meshroom + CloudCompare):** True `~0.1–0.8 mm` 3D metric reconstruction for curved ceramic rims, whole vessels, and excavation trenches.

---

## Plan Modules (Separate READMEs)

| # | Module Folder | Focus | Link |
| :--- | :--- | :--- | :--- |
| 01 | `01_archaeological_gap_and_pdf_critique` | Critical review of the 24-page PDF, real vs. illusory gaps, internal inconsistencies, and verdict | [README](./01_archaeological_gap_and_pdf_critique/README.md) |
| 02 | `02_camera_hardware_and_tethering` | DSLR/mirrorless vs. smartphone standards (Historic England, CIfA, ADS) and offline USB/SD-card camera integration | [README](./02_camera_hardware_and_tethering/README.md) |
| 03 | `03_2d_planar_metrology_and_ceramics` | OpenCV camera calibration, ChArUco/ArUco/AprilTag homography, Z-parallax physics, and 2D/ceramic tools (`ImageJ`, `PlantCV`, `PyPottery`, `Ostrakia`) | [README](./03_2d_planar_metrology_and_ceramics/README.md) |
| 04 | `04_3d_photogrammetry_and_metrology` | Offline 3D SfM/MVS (`pycolmap` + `aruco-estimator`, `MicMac`, `Meshroom` + `CloudCompare`, `Artifact3-D`) and why monocular depth AI fails mm metrology | [README](./04_3d_photogrammetry_and_metrology/README.md) |
| 05 | `05_package_comparison_and_accuracy_matrix` | Complete pros/cons, accuracy bounds, and Rule 2.2 compliance comparison across all packages | [README](./05_package_comparison_and_accuracy_matrix/README.md) |
| 06 | `06_tiered_integration_roadmap` | JSON calibration-tier contract (`uncalibrated`, `calibrated_planar_2d`, `calibrated_3d_sfm`) and strict Phase 0 vs. Phase 1/2 scoping | [README](./06_tiered_integration_roadmap/README.md) |
