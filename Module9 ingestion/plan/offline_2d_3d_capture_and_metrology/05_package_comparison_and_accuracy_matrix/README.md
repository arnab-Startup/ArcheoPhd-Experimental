# 05 — Complete Package Comparison, Accuracy & Rule 2.2 Compliance Matrix

> **Parent Plan:** [`README.md`](../README.md)  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md)

---

## 1. Unified 2D, 3D & Capture Package Matrix

| Category | Package / Tool | Offline? | Language / Runtime | Observed / Expected Accuracy | Pros | Cons | Rule 2.2 Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **2D Calibration & Homography** | **OpenCV + ChArUco (`cv::aruco`)** | Yes | C++20 / Python | **Sub-mm (~0.2–1.0 mm)** on flat coplanar items (`< 0.5 px` calibration RMS) | Sub-pixel internal chessboard corners (`cornerSubPix`), partial occlusion resilience, native C++20 match | Breaks down under Z-height parallax on thick/curved rims; printed sheets shrink/warp `0.5%–2%` unless caliper-verified on rigid backing | **Allowed** (`calibrated_planar_2d` with tilt & parallax check) |
| **2D Fiducial (Fast)** | **OpenCV + ArUco (alone)** | Yes | C++20 / Python | **mm-level pixel jitter** | Ultra-fast, simple square tags | Outer binary edges less repeatable than ChArUco corners | **Allowed** (with conservative error margin) |
| **2D Fiducial (Robust)** | **AprilTag (`pupil-apriltags`)** | Yes | C / Python | Sub-mm planar when rigid & calibrated | Better resistance to uneven lighting and false positives | Extra dependency outside core OpenCV; still 2D planar | **Allowed** (`calibrated_planar_2d`) |
| **2D Lab Morphometry** | **ImageJ / Fiji + ObjectJ** | Yes | Java desktop / `.ijm` | Sub-mm to mm *if* strictly orthogonal & coplanar | Museum/archaeology standard (*ArchaeoScale*), batch particle metrics | Assumes orthogonal setup; no automatic tilt rectification out of the box | **Allowed** (coplanar orthogonal inputs only) |
| **2D Tray Segmentation** | **PlantCV** | Yes | Python + OpenCV | ~mm planar on standardized trays | Clean background removal & marker-scaled morphometry | Built for botany; requires custom archaeological adapters | **Allowed** (planar tray mode) |
| **Ceramic Plates / Docs** | **PyPottery** (`Lens`, `Scan`, `Ink`, `Trace`) | Yes | Python / PyTorch / SAM 2 / OpenCV | **>97% P/R** detection on drawings; **6.2% OCR CER** (<1.5% w/ LoRA) | Purpose-built for archaeology; SVG rim profiles & diameter curves | Built for clean ≥300 DPI drawings/plates, not raw oblique field shots; CUDA/env friction | **Allowed** (for PDF plates / drawings in Phase 1) |
| **Bulk Sherd Counting** | **Ostrakia** | Yes | CV + OCR | High-throughput tray counting/triage | Built for field pottery tray workflows | Counting/cataloguing focus rather than metric 3D geometry | **Allowed** (counting & triage) |
| **3D SfM + Auto-Scale** | **`pycolmap` + `aruco-estimator` (+ OpenMVS)** | Yes | Python / C++ | **Sub-mm (~0.1–0.8 mm)** on close-range artifacts | True 3D (no Z-parallax), automatic metric scaling via 3D ArUco corners, sharp dense geometry | Needs 10–30+ overlapping DSLR photos; dense MVS slow without GPU | **Allowed** (`calibrated_3d_sfm` — gold standard) |
| **3D Heritage Engine** | **MicMac** (IGN) | Yes | CLI / XML | **Sub-mm (~0.1–0.8 mm)**; survey-grade orthophotos | Top mathematical precision on low-texture surfaces; native XML scale constraints | Steep CLI/XML configuration complexity | **Allowed** (`calibrated_3d_sfm`) |
| **3D GUI / Node Engine** | **Meshroom (AliceVision) + CloudCompare** | Yes | GUI / Python / CLI | **Sub-mm (~0.1–0.8 mm)** after dense tuning & scaling | Visual node graph, `.obj`/`.glb` export | Default meshing over-smooths fine incisions; requires CloudCompare/MeshLab to apply scale | **Allowed** (`calibrated_3d_sfm`) |
| **3D Mesh Metrology** | **Artifact3-D** | Yes | Desktop / 3D math | High repeatability matching input mesh | Objective symmetry axis, curvature, volume, scar segmentation | Requires pre-built scaled 3D mesh; does not reconstruct from photos | **Allowed** (downstream 3D analysis) |
| **Camera Tether (Win)** | **digiCamControl** | Yes | Windows app + CLI/API | N/A (bridges 24+ MP DSLR to disk/OpenCV) | Free, broad Canon/Nikon/Sony USB support on Windows | Windows-only; USB RAW transfer latency | **Allowed** (capture companion) |
| **Camera Tether (Unix)** | **`libgphoto2` (`gphoto2`)** | Yes | C / Python (Linux/macOS) | N/A (USB/PTP preview + full capture) | Cross-vendor open-source standard | Driver conflicts on native Windows; live-view capped at ~720p/1080p | **Allowed** (capture companion) |
| **Monocular Neural Depth** | **Metric3D v2 / Depth Anything V2** | Yes | PyTorch | **cm-level errors** ($O(d^2)$; e.g. ±20 mm @ 1 m for 2% rel. error) | Works on any single RGB frame | Fundamental scale-distance ambiguity and smoothed edges | **FORBIDDEN for `mm` claims** (violates Rule 2.2) |

---

## 2. Recommended Pairing Summary

* **Minimalist Offline C++20 / Python Stack:**
  1. **Capture:** DSLR/mirrorless (`digiCamControl` watch folder on Windows, or SD-card batch import in trenches).
  2. **Fast 2D Mode:** **OpenCV + rigid caliper-verified ChArUco mat** (for flat finds).
  3. **Exact 3D Mode:** **`pycolmap` + `aruco-estimator`** (+ **CloudCompare** / **Artifact3-D** for cross-sections and rim profiles).
