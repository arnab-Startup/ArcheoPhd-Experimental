# 02 — Camera Hardware Standards & Offline DSLR/Mirrorless Integration

> **Parent Plan:** [`README.md`](../README.md)  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md)

---

## 1. How Archaeologists Actually Capture: DSLR/Mirrorless vs. Smartphones

| Dimension | DSLR / Mirrorless (APS-C or Full-Frame) | Smartphone Cameras |
| :--- | :--- | :--- |
| **Archival Status (Historic England / CIfA / ADS)** | **Primary / Standard Compliant** (typically 24+ MP, uncompressed `.TIFF` / `.RAW` workflows) | **Supplementary / Field Notes Only** — generally not accepted for primary statutory archiving |
| **Optics & Distortion** | Interchangeable prime or macro lenses (`35 mm`, `50 mm`, macro) with minimal, well-behaved distortion | Tiny sensors + wide-angle optics introducing significant barrel distortion corrected silently in software |
| **Color & Texture Fidelity** | Full manual control (Aperture, Shutter, ISO, custom white balance, RAW dynamic range) | Aggressive computational stacking, AI sharpening, and auto-HDR that can falsify ceramic fabric/color and micro-surfaces |
| **Photogrammetry (SfM)** | High point-cloud density and crisp feature matching compliant with Historic England SfM specs | Prone to scaling drift, focal/EIS instability, and noisy surfaces on low-contrast artifacts |
| **Metadata Integrity** | Clean, predictable EXIF and manual register linkage | Proprietary manufacturer tags and silent OS processing changes across updates |

**Conclusion:** Serious archaeology runs on **DSLR and mirrorless cameras** in both field labs and trenches. Any ingestion or calibration pipeline must natively support DSLR/mirrorless workflows rather than assuming smartphone/webcam capture.

---

## 2. How to Integrate High-Resolution DSLR/Mirrorless Cameras Offline

Contrary to the misconception that OpenCV only reads webcams (`cv::VideoCapture(0)`), DSLR and mirrorless cameras (Canon, Nikon, Sony) integrate cleanly into offline desktop pipelines using **three practical patterns**:

### Pattern A — Windows USB Tethered Capture + Watch Folder (`digiCamControl`) — *Best for Windows Lab Workstations*
* **Tool:** **digiCamControl** (free, open-source Windows software supporting wide DSLR/mirrorless camera lines).
* **Integration Mechanisms:**
  1. CLI trigger via `CameraControlCmd.exe` (e.g., `/capture /filename ...`) or local HTTP/TCP API.
  2. Live-view stream into OpenCV for interactive framing/ChArUco alignment feedback, **followed by** full-resolution JPEG/RAW transfer to disk.
  3. **Watch-folder mode (lowest friction):** The archaeologist triggers the physical camera shutter normally; `digiCamControl` saves the full 24+ MP image directly into a local monitored directory, and the OpenCV Pass 1 worker immediately undistorts, detects ChArUco/ArUco targets, checks sharpness/tilt, and flags issues within ~1–2 seconds.
* **Pros:** Works reliably on Windows without USB driver conflicts; decouples OpenCV from vendor-specific C SDKs.
* **Cons:** Windows-only; full-res RAW (`CR2`, `NEF`, `ARW`) transfer over USB introduces noticeable latency compared to JPEG-only or dual JPEG+RAW capture.

### Pattern B — Native USB/PTP Control (`libgphoto2` / `gphoto2`) — *Best for Linux / macOS*
* **Tool:** **`libgphoto2`** (open-source PTP/USB camera library) with Python (`gphoto2`) or C/C++ bindings (also powers desktop apps like **Entangle** on Linux).
* **Integration Mechanisms:**
  * `camera.capture_preview()` fetches live-view JPEG buffers straight into memory (`cv2.imdecode`) for OpenCV HUD overlays.
  * `camera.capture()` triggers and downloads full-resolution images for disk processing.
* **Pros:** Open-source cross-vendor standard; direct memory buffer access without intermediate GUI apps.
* **Cons:** Live-view streams are resolution-capped (~720p/1080p) and subject to sensor heating during long sessions; running `libgphoto2` natively on Windows often triggers driver conflicts (requiring WinUSB/MSYS2 workarounds).

### Pattern C — Zero-Tether SD-Card Batch Ingestion — *Best for Outdoor Field Trenches*
* **Workflow:** In muddy, sun-lit outdoor excavations, USB tethering to a laptop is fragile and impractical. Field crews photograph normally to SD card with a calibrated ChArUco/ArUco board or scale targets placed in-frame.
* **Integration Mechanisms:**
  1. Back in camp/lab, the SD-card directory is ingested offline into ArchaeoPhD.
  2. Pipeline reads EXIF camera body + lens focal length to look up the saved calibration matrix $(K, D)$ for that camera/lens pair.
  3. OpenCV checks target visibility, sharpness, and reprojection error, routing planar calibrated frames to **2D Metric Extraction** and multi-view overlapping sets to **3D SfM (`pycolmap` + `aruco-estimator`)**.
* **Pros:** Zero change to field crew hardware reliability; preserves full 24+ MP RAW/TIFF archival workflow; 100% offline.
* **Cons:** No real-time framing feedback in the trench (errors are caught on camp/lab import).

---

## 3. Practical Capture Hygiene Rules for DSLR Integration

1. **Fixed Focal Length for Calibrated Lenses:** Calibrate per `(Camera Body, Prime Lens)` — or tape zoom rings at a locked focal mark (e.g., `50 mm`) because changing focal length alters camera intrinsics $(f_x, f_y, k_1, k_2)$.
2. **Shoot JPEG + RAW in Tethered Lab Mode:** Point OpenCV/OCR at the fast-transferring full-res JPEG while archiving the RAW/TIFF file as the sovereign master record.
3. **Disable In-Camera Distortion/Crop Auto-Corrections (or Keep Identical Settings):** Calibration $(K, D)$ must match the exact JPEG/RAW pipeline settings used during capture.
4. **EXIF Privacy Gate:** Before any cleared external export (Rule 2.1), strip EXIF GPS tags and site identifiers from all `public`-cleared derivatives while keeping full sovereign originals offline.
