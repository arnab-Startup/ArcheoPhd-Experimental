#pragma once

#include <string>
#include <vector>
#include <algorithm>
#include <cmath>
#include <map>
#include "memory_consolidation.hpp"

namespace archaeophd {

// =============================================================================
// PRIMITIVE 3: Systematic Material Bias & Asymmetric Offset Kernels
// Solves: Old-Wood and Marine Reservoir offsets where physical materials have
// systematic asymmetric age differences (e.g. 300-year tree heartwood vs annual grain)
// =============================================================================
struct MaterialOffsetResult {
    std::string sample_a_id;
    std::string sample_b_id;
    double raw_gap_years = 0.0;
    double expected_offset_min = 0.0;
    double expected_offset_max = 0.0;
    double effective_violation_years = 0.0;
    bool is_contradiction = false;
    double conflict_mass = 0.0;
    double tension = 0.0;
    std::string diagnosis;
};

class MaterialOffsetKernel {
public:
    // Sample A is the biased/older-prone material (e.g., long-lived wood beam).
    // Sample B is the short-lived baseline material (e.g., annual charred cereal grain).
    // In uncalibrated/calibrated BP or BCE, wood is expected to date older than grain
    // by [offset_min, offset_max] (e.g., [0, 300] years).
    static MaterialOffsetResult evaluate_offset(
        const std::string& sample_a_id,
        double date_a,
        const std::string& sample_b_id,
        double date_b,
        double expected_offset_min = 0.0,
        double expected_offset_max = 300.0,
        bool date_is_bce_or_bp = true // older = larger numeric value
    ) {
        MaterialOffsetResult res;
        res.sample_a_id = sample_a_id;
        res.sample_b_id = sample_b_id;
        res.expected_offset_min = expected_offset_min;
        res.expected_offset_max = expected_offset_max;

        // Fuzz Guard: Reject NaN and Inf date values immediately
        if (std::isnan(date_a) || std::isnan(date_b) || std::isinf(date_a) || std::isinf(date_b)) {
            res.is_contradiction = true;
            res.conflict_mass = 1.0;
            res.tension = 1.0;
            res.diagnosis = "MALFORMED INPUT: NaN or Inf date detected";
            return res;
        }

        // In BP/BCE, older means larger value: delta = date_wood - date_grain
        double raw_diff = date_is_bce_or_bp ? (date_a - date_b) : (date_b - date_a);
        res.raw_gap_years = std::abs(raw_diff);

        if (raw_diff < expected_offset_min) {
            // Wood appears YOUNGER than grain in same sealed context (stratigraphic violation)
            res.effective_violation_years = expected_offset_min - raw_diff;
            res.is_contradiction = true;
            res.conflict_mass = std::min(1.0, 0.40 + (res.effective_violation_years / 200.0));
            res.tension = 0.90 * res.conflict_mass;
            res.diagnosis = "Inverted Material Offset: long-lived material dates younger than short-lived grain";
        } else if (raw_diff > expected_offset_max) {
            // Wood exceeds maximum biological tree-ring span (e.g., gap > 300y)
            res.effective_violation_years = raw_diff - expected_offset_max;
            res.is_contradiction = true;
            res.conflict_mass = std::min(1.0, 0.30 + (res.effective_violation_years / 200.0));
            res.tension = 0.88 * res.conflict_mass;
            res.diagnosis = "Excessive Offset: gap (" + std::to_string(static_cast<int>(res.raw_gap_years)) +
                            "y) exceeds maximum biological material lifespan (" +
                            std::to_string(static_cast<int>(expected_offset_max)) + "y)";
        } else {
            // Raw gap is within biological expectations (e.g. 220 years within [0, 300])
            // Standard naive math would flag a 220-year clash; asymmetric kernel yields ZERO contradiction!
            res.effective_violation_years = 0.0;
            res.is_contradiction = false;
            res.conflict_mass = 0.0;
            res.tension = 0.04;
            res.diagnosis = "Consistent: age difference explained by systematic material offset";
        }
        return res;
    }

    static ConsolidationNode make_offset_anomaly_node(const MaterialOffsetResult& res) {
        ConsolidationNode anom;
        anom.id = "OFFSET_ANOM_" + res.sample_a_id + "_" + res.sample_b_id;
        anom.label = res.diagnosis;
        anom.belief = 0.90;
        anom.uncertainty = 0.05;
        anom.surprisal_s = 0.92;
        anom.conflict_mass = res.conflict_mass;
        anom.deg_defeat = 1;
        anom.deg_conflict = 1;
        anom.state = MemoryNodeState::INCUBATING_ANOMALY;
        return anom;
    }
};

// =============================================================================
// PRIMITIVE 4: Cross-Modal Categorical Conflict (Identity vs Origin)
// Solves: Clashes between visual/typological classification ("Local Harappan")
// and immutable physical/geochemical provenance (pXRF, 87Sr/86Sr > 1000km away)
// =============================================================================
struct CrossModalConflictResult {
    std::string entity_id;
    std::string visual_typology_claim;
    std::string scientific_provenance_claim;
    double visual_confidence = 0.85;
    double scientific_confidence = 0.95;
    bool is_conflict = false;
    double conflict_mass = 0.0;
    double tension = 0.0;
    std::string diagnosis;
};

class CrossModalIdentityValidator {
public:
    static CrossModalConflictResult evaluate(
        const std::string& entity_id,
        const std::string& visual_type,
        const std::string& visual_provenance_inferred,
        double visual_conf,
        const std::string& geochemical_provenance_actual,
        double geochemical_conf
    ) {
        CrossModalConflictResult res;
        res.entity_id = entity_id;
        res.visual_typology_claim = visual_type + " (" + visual_provenance_inferred + ")";
        res.scientific_provenance_claim = geochemical_provenance_actual;
        res.visual_confidence = visual_conf;
        res.scientific_confidence = geochemical_conf;

        if (visual_provenance_inferred != geochemical_provenance_actual) {
            res.is_conflict = true;
            // Physical geochemical provenance is an immutable observation; visual typology is mutable interpretation
            res.conflict_mass = std::clamp(visual_conf * geochemical_conf, 0.50, 1.0);
            res.tension = geochemical_conf * res.conflict_mass; // High tension >= 0.70
            res.diagnosis = "Cross-Modal Identity Conflict: entity " + entity_id + " visually classified as '" +
                            visual_provenance_inferred + "' but geochemical/isotopic signature establishes origin at '" +
                            geochemical_provenance_actual + "'";
        } else {
            res.is_conflict = false;
            res.conflict_mass = 0.0;
            res.tension = 0.03;
            res.diagnosis = "Typology and geochemical provenance concordant";
        }
        return res;
    }

    static ConsolidationNode make_identity_conflict_node(const CrossModalConflictResult& res) {
        ConsolidationNode anom;
        anom.id = "IDENTITY_CLASH_" + res.entity_id;
        anom.label = res.diagnosis;
        anom.belief = res.scientific_confidence;
        anom.uncertainty = 1.0 - res.scientific_confidence;
        anom.surprisal_s = 0.95;
        anom.conflict_mass = res.conflict_mass;
        anom.is_hypothesis = true;
        anom.falsification_type = HypothesisFalsificationType::MUTABLE_DEFEATER; // Typological hypothesis defeated
        anom.deg_defeat = 1;
        anom.deg_conflict = 1;
        anom.state = MemoryNodeState::INCUBATING_ANOMALY;
        return anom;
    }
};

// =============================================================================
// PRIMITIVE 5: Observability & Detection-Limit Constraints
// Solves: Negative claims ("count == 0") in biased recovery matrices
// (e.g., acidic soil dissolving bone, or absence of flotation sieve)
// Core Action: Forces Conformal Abstention ("Unobservable, not absent")
// =============================================================================
enum class ObservabilityDecision {
    ADMIT_EMPIRICAL_ABSENCE,
    CONFORMAL_ABSTENTION_UNOBSERVABLE
};

struct ObservabilityAuditResult {
    std::string context_id;
    std::string negative_claim;
    double matrix_preservation_prob = 1.0; // e.g. Soil acidity pH
    double recovery_detection_prob = 1.0;  // e.g. Flotation mesh size
    double overall_observability = 1.0;
    ObservabilityDecision decision = ObservabilityDecision::ADMIT_EMPIRICAL_ABSENCE;
    std::string status_message;
};

class ObservabilityConstraintAuditor {
public:
    static ObservabilityAuditResult audit_negative_claim(
        const std::string& context_id,
        const std::string& negative_claim,
        double matrix_preservation_prob,
        double recovery_detection_prob,
        double tau_observability_hurdle = 0.15
    ) {
        ObservabilityAuditResult res;
        res.context_id = context_id;
        res.negative_claim = negative_claim;
        res.matrix_preservation_prob = std::clamp(matrix_preservation_prob, 0.0, 1.0);
        res.recovery_detection_prob = std::clamp(recovery_detection_prob, 0.0, 1.0);
        res.overall_observability = res.matrix_preservation_prob * res.recovery_detection_prob;

        if (res.overall_observability < tau_observability_hurdle) {
            // Context is taphonomically or methodologically blind to this material
            res.decision = ObservabilityDecision::CONFORMAL_ABSTENTION_UNOBSERVABLE;
            res.status_message = "QUARANTINE_UNOBSERVABLE: Negative claim '" + negative_claim +
                                 "' unobservable (Preservation P=" +
                                 std::to_string(res.matrix_preservation_prob).substr(0, 4) +
                                 ", Recovery P=" +
                                 std::to_string(res.recovery_detection_prob).substr(0, 4) +
                                 ", Observability=" +
                                 std::to_string(res.overall_observability).substr(0, 4) +
                                 " < hurdle " + std::to_string(tau_observability_hurdle).substr(0, 4) + ")";
        } else {
            // Context has adequate detection limit; absence is empirically meaningful
            res.decision = ObservabilityDecision::ADMIT_EMPIRICAL_ABSENCE;
            res.status_message = "ADMIT_ABSENCE: Empirical negative claim supported by adequate recovery observability";
        }
        return res;
    }
};

} // namespace archaeophd
