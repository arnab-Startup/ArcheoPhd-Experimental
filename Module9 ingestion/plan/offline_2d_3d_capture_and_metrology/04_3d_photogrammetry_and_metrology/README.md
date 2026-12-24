# 04 — Offline 3D Photogrammetry, Scaling & 3D Metrology Packages

> **Parent Plan:** [`README.md`](../README.md)  
> **Source of Truth:** [`architecture_source_of_truth_rules.md`](../../../architecture_source_of_truth_rules.md) (Rule 2.2)

---

## 1. Why 3D Reconstruction Is Required for Thick Artifacts & Excavation Trenches

Single-frame 2D homography cannot resolve **3D Z-height parallax** on curved ceramic rims, whole vessels, sculpted bone/lithics, or uneven excavation trenches (Category 2). Multi-view Structure-from-Motion (SfM) + Multi-View Stereo (MVS) eliminates relief displacement by solving camera poses and 3D surface geometry simultaneously across **10–30+ overlapping DSLR photographs**.

**Accuracy Benchmark:** Across academic heritage benchmarks using calibrated targets/scale bars, close-range open-source SfM pipelines routinely achieve **sub-millimeter absolute accuracy (~0.1 mm to 0.8 mm error margins)**, tracking closely with laser scanners and commercial software.

---

## 2. Offline Open-Source 3D Photogrammetry Stack

### Option A — `pycolmap` + `aruco-estimator` (+ OpenMVS) — *Best Programmatic Pipeline*
* **Architecture:**
  1. **COLMAP / `pycolmap`** performs offline SfM sparse/dense reconstruction (handles intricate geometry and low-texture/reflective pottery reliably, especially when paired with **OpenMVS** for sharp dense meshes without over-smoothing).
  2. Native COLMAP outputs have **arbitrary scale**. **`aruco-estimator`** (open-source Python library) bridges that gap automatically: it detects physical ArUco markers across the COLMAP image set, extracts their 3D corners, computes the metric 4×4 rigid similarity transform, scales the reconstruction to true meters/millimeters, and exports a scaled `fused.ply` point cloud.
* **Pros:** 100% offline, scriptable inside Python/C++, automatic metric scaling via `aruco-estimator`, strong tie-point matching and sharp micro-topography.
* **Cons:** Requires 10–30+ overlapping photos per artifact or trench face; dense MVS meshing is compute-intensive without a discrete GPU.

### Option B — MicMac (French IGN) — *Highest Mathematical Rigor*
* **Architecture:** CLI photogrammetry suite (`Tapioca`, `Tapir`, `Apero`, `Malt`) widely used in European cultural heritage documentation. Supports native XML ground-control-point and scale-bar distance constraints plus survey-grade orthophoto generation.
* **Pros:** Fine-grained control over dense matching on low-texture surfaces and sub-pixel precision; **MicMacRoom** initiatives even work on bridging MicMac's rigor into modular pipelines.
* **Cons:** Steep command-line/XML configuration curve; harder to package cleanly for field archaeologists.

### Option C — Meshroom (AliceVision) + CloudCompare / MeshLab — *Best Visual / Node GUI*
* **Architecture:** Visual node-based photogrammetry engine outputting `.obj` / `.glb` meshes (with support for manual anchor points in heritage setups).
* **Scaling Workaround:** Because Meshroom lacks a built-in automated ArUco-scaling node out of the box, export the unscaled mesh to **CloudCompare** (GUI or CLI/PyCC) or **MeshLab**, pick points on a physical scale bar of known length, and apply the metric scale multiplier.
* **Pros:** Accessible visual pipeline; easy `.glb` export for web/desktop viewers.
* **Cons:** Default meshing settings tend to smooth out fine incisions compared to COLMAP+OpenMVS or MicMac unless depth-map parameters are tuned.

### Option D — Post-Reconstruction 3D Analysis: `Artifact3-D` & `CloudCompare`
* **Artifact3-D:** Does **not** perform image-to-3D reconstruction itself; operates on scaled 3D meshes/point clouds (ceramics, lithics) to compute optimal symmetry axes, surface area, volume, curvature, and scar/fracture segmentation objectively.
* **CloudCompare / MeshLab / Open3D:** Extract cross-section profiles, rim diameters, wall thicknesses, and orthoprojections directly in millimeters from the scaled `.ply`/`.obj`.

---

## 3. Why Monocular Neural Depth AI Must Be Excluded From Metrology

Single-image metric depth foundation models — such as **Metric3D (v2)** and **Depth Anything (V2 / Metric variants)** — are **not valid substitutes** for 2D planar calibration or 3D photogrammetry:

1. **Fundamental Scale-Distance Ambiguity:** A single 2D projection cannot separate an object's physical size from its distance without rigid metric constraints in the scene.
2. **Quadratic Depth Error ($O(d^2)$):** Even 1%–2% relative error yields **$\pm 20\text{ mm}$ ($2\text{ cm}$) error at 1 m** and **$\pm 60\text{ mm}$ at 3 m** — far outside millimeter tolerances.
3. **Tokenization Smoothing:** Transformer downsampling blurs crisp sherd edges, rim lips, and tool marks.

**Rule 2.2 Enforcement:** Never compute or publish `mm` claims using monocular neural depth predictions.
