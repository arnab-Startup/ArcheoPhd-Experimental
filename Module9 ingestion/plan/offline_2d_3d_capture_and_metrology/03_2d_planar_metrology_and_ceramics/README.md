# 03 — 2D Planar Metrology, Z-Parallax Physics & Ceramic Vision Tools

> **Parent Plan:** [`README.md`](../README.md)  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md) (Rule 2.2)

---

## 1. How OpenCV 2D Guided Calibration Works

For flat or low-relief studio finds (coins, thin lithic flakes, flat ostraca, flat body sherds), a single calibrated top-down OpenCV workflow can convert raw camera pixels into metric coordinates **100% offline** in C++20 or Python:

1. **Intrinsic Camera Calibration (`cv::calibrateCamera` / `cv::aruco::calibrateCameraCharuco`):**
   * Capture 15–20 angled images of a ChArUco board covering image center, edges, and corners.
   * Solve intrinsic camera matrix $K$ and distortion coefficients $D = (k_1, k_2, p_1, p_2, k_3)$, targeting RMS reprojection error $< 0.5\text{ px}$.
   * Call `cv::undistort()` before any geometric measurement.
2. **Fiducial Target Detection & Pose/Tilt Check:**
   * Place artifacts on a rigid calibration mat printed with known metric coordinates.
   * Estimate camera pose (`cv::solvePnP`) or homography fit (`cv::findHomography`).
   * In live preview or import validation, gate capture/acceptance on tilt angle (e.g., `< 3°`), focus sharpness (Laplacian variance), and homography reprojection residual (`< 1.0 px`).
3. **Metric Rectification (`cv::warpPerspective`):**
   * Warp the undistorted image onto the mat's metric coordinate frame (e.g., fixed `10 px/mm` = `0.1 mm/px`).

---

## 2. Fiducial Marker Choice: ChArUco vs. ArUco vs. AprilTag

| Target Type | Mechanism | Accuracy & Behavior |
| :--- | :--- | :--- |
| **ChArUco (`cv::aruco::CharucoBoard`)** | Combines chessboard interior corners with embedded ArUco IDs | **Best for 2D millimeter precision:** interior chessboard corners allow true sub-pixel refinement (`cornerSubPix`), while ArUco IDs survive partial occlusion by artifacts |
| **ArUco (standalone)** | Square binary fiducial markers detected via thresholding | **Lower corner stability:** outer binary edges suffer threshold/lighting jitter, producing millimeter-level pixel fluctuations compared to ChArUco |
| **AprilTag (`pupil-apriltags` / `apriltag`)** | High-robustness square fiducial library paired with OpenCV | More resilient to harsh/uneven lighting and false positives than basic ArUco; requires an external dependency outside core OpenCV |

### Physical Target Pitfalls (Silent Millimeter Errors)
* **Printer Scaling Drift:** Office printers routinely stretch or shrink prints by **$0.5\%\text{ to }2\%$**. Never trust nominal PDF sizes; measure the printed `squareLength` and `markerLength` with digital calipers before coding them into `CharucoBoard`.
* **Board Warping:** Curled paper or thin PVC destroys planar homography assumptions. Mount targets on rigid aluminum composite, glass, or thick cast acrylic.

---

## 3. The Hard Physics Limit: Z-Height Parallax (Relief Displacement)

Even with **zero lens distortion** and **0° camera tilt**, any 3D thickness $h$ sitting above the calibration mat ($Z = 0$) projects radially outward from the optical center:

$$\Delta r = r \cdot \frac{h}{Z - h}$$

where:
* $Z$ = distance from camera lens to the calibration mat
* $h$ = height of the measured artifact edge (e.g., curved rim) above the mat
* $r$ = true radial distance of that edge from the image center (optical axis)

### Numerical Example
* Camera at $Z = 300\text{ mm}$, sherd rim height $h = 20\text{ mm}$, edge at $r = 100\text{ mm}$ off-center:
  $$\Delta r = 100 \cdot \frac{20}{280} \approx 7.14\text{ mm}$$
  A $200\text{ mm}$ wide object appears **$214.3\text{ mm}$ wide (~7.1% error)** despite perfect flat homography.
* **Copy-stand mitigation:** Raise the camera to $Z \ge 600\text{ mm}$ and keep the find centered within $r \le 40\text{ mm}$. For $h = 10\text{ mm}$, $\Delta r = 40 \cdot \frac{10}{590} \approx 0.68\text{ mm}$.
* **Elevated-scale-bar mitigation:** Prop thick/curved sherds cleanly on sand/plasticine and raise a small calibrated target onto the exact measurement plane ($Z_{\text{obj}}$), or compensate scale by $\frac{Z - h}{Z}$ when $h$ is known.

---

## 4. Existing Open-Source 2D & Pottery Vision Packages

| Tool / Suite | Stack | Primary Use Case | Observed Accuracy / Strengths | Key Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **ImageJ / Fiji + ObjectJ** | Java desktop + `.ijm` macros | Museum/lab batch 2D morphometry (*ArchaeoScale* protocol: length, Feret diameter, area, circularity) | Sub-mm to mm *when* orthogonal and coplanar | Assumes manual/orthogonal alignment; no built-in tilt homography correction without custom macros |
| **PlantCV** | Python + OpenCV | High-throughput standardized tray background segmentation & scaled shape metrics | ~mm planar on rigid trays | Designed for plant phenotyping; requires custom vocabulary & archaeological adapters |
| **PyPottery** (`Lens`, `Scan`, `Ink`, `Trace`) | Python, PyTorch, YOLO, **SAM 2**, OpenCV | Mining PDF ceramic plates, OCRing context labels, vectorizing/tracing vessel profiles & rim diameter arcs | Evaluated on 240 drawings (Terramara di Montale): **>97% P/R** pottery detection; **6.2% OCR CER** (<1.5% with LoRA) | Geared toward clean ≥300 DPI scans/drawings, not oblique 3D field/trench photos; local GPU/CUDA setup friction |
| **Ostrakia** | Computer vision + OCR | Field tray sherd counting and context slate OCR | Targets high-throughput counting & triage vs. manual tallying | Counting/cataloguing focus rather than metric 3D reconstruction |

---

## 5. Rule 2.2 Compliance Rule for 2D Outputs

Under [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md) Section 2.2:
* **Never** emit `estimated_length_mm` from an uncalibrated single photo (`"calibration_status": "uncalibrated"` $\rightarrow$ pixel dimensions only).
* **Only** emit `mm` in 2D mode when both camera intrinsics and rigid target homography pass verification (`"calibration_status": "calibrated_planar_2d"`), and always preserve `"reprojection_err_px"`, `"tilt_deg"`, and a planar parallax warning for non-flat objects.
