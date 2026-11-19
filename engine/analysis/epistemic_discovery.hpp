#pragma once

#include <string>
#include <vector>
#include <unordered_map>
#include <set>
#include <algorithm>
#include <cmath>
#include <numeric>
#include <random>
#include "memory_consolidation.hpp"

namespace archaeophd {

// =============================================================================
// MODULE 1: Two-Stage Cold Recall Engine (Delta T+)
// Wakes up dormant anomalies in M_incub when new resolving evidence drops their
// conflict mass or resolves an abstention.
// =============================================================================
struct ColdRecallWakeupResult {
    std::string anomaly_id;
    std::string explaining_query_id;
    double initial_tension = 0.0;
    double resolved_tension = 0.0;
    double delta_tension_relief = 0.0;
    bool is_awakened = false;
    std::string rationale;
};

class TwoStageColdRecallEngine {
private:
    double tau_candidate_ = 0.40;
    size_t k_probe_max_ = 5; // Strict anti-spam probe ceiling
    double delta_relief_hurdle_ = 0.50;
    double gamma_exit_ = 0.45;

public:
    TwoStageColdRecallEngine(
        double tau_candidate = 0.40,
        size_t k_probe_max = 5,
        double delta_relief_hurdle = 0.50,
        double gamma_exit = 0.45
    ) : tau_candidate_(tau_candidate),
        k_probe_max_(k_probe_max),
        delta_relief_hurdle_(delta_relief_hurdle),
        gamma_exit_(gamma_exit) {}

    // Stage 1 & Stage 2 Execution
    std::vector<ColdRecallWakeupResult> process_resolving_evidence(
        MemoryConsolidationEngine& memory_engine,
        const std::string& query_id,
        double simulated_phi_given_query,
        double simulated_conflict_given_query = 0.0
    ) {
        std::vector<ColdRecallWakeupResult> results;
        // Stage 1: Candidate Proposal Filter (WL fingerprint cosine + attribute Jaccard)
        auto candidates = memory_engine.propose_candidates(query_id, tau_candidate_);

        // Stage 2: Bounded Explanatory Relief (Delta T+)
        for (const auto& probe : candidates) {
            auto it = memory_engine.mutable_nodes().find(probe.target_anomaly_id);
            if (it == memory_engine.mutable_nodes().end()) continue;
            auto& anom = it->second;

            double old_tension = anom.compute_tension();
            double old_phi = anom.max_explanatory_phi;
            double old_conflict = anom.conflict_mass;

            // Probe explanatory relief
            anom.max_explanatory_phi = std::max(old_phi, simulated_phi_given_query);
            anom.conflict_mass = simulated_conflict_given_query;
            double new_tension = anom.compute_tension();
            double delta_relief = std::max(0.0, old_tension - new_tension);

            ColdRecallWakeupResult r;
            r.anomaly_id = probe.target_anomaly_id;
            r.explaining_query_id = query_id;
            r.initial_tension = old_tension;
            r.resolved_tension = new_tension;
            r.delta_tension_relief = delta_relief;

            if (delta_relief >= delta_relief_hurdle_ && new_tension <= gamma_exit_) {
                // Anomaly successfully awakened and resolved
                r.is_awakened = true;
                r.rationale = "Awakened: explanatory relief Delta T=" +
                              std::to_string(delta_relief).substr(0, 4) +
                              " dropped tension from " + std::to_string(old_tension).substr(0, 4) +
                              " to " + std::to_string(new_tension).substr(0, 4);
                // Transition out of incubation into active working memory
                anom.state = MemoryNodeState::ACTIVE_WORKING;
                memory_engine.update_incubation_status(probe.target_anomaly_id, 0.0);
            } else {
                // Revert if relief hurdle not met
                anom.max_explanatory_phi = old_phi;
                anom.conflict_mass = old_conflict;
                r.is_awakened = false;
                r.rationale = "Insufficient relief: Delta T=" + std::to_string(delta_relief).substr(0, 4) +
                              " (hurdle: " + std::to_string(delta_relief_hurdle_).substr(0, 4) + ")";
            }
            results.push_back(r);
        }
        return results;
    }
};

// =============================================================================
// MODULE 2: Epistemic Blind-Spot Detection (100% Domain-Agnostic)
// Detects unconstrained hypothesis clusters with high consensus but ZERO
// defeater tests and ZERO conflict edges (surviving solely due to lack of testing).
// =============================================================================
struct BlindSpotCluster {
    std::string cluster_id;
    std::string hypothesis_label;
    double belief = 0.5;
    double uncertainty = 0.5;
    int degree_defeater_tests = 0;
    int degree_conflict_edges = 0;
    int degree_empirical_citations = 0;
    double blind_spot_vulnerability_score = 0.0;
    std::string diagnosis;
};

class EpistemicBlindSpotDetector {
public:
    // Pure mathematical calculation of blind-spot vulnerability
    static double compute_vulnerability(
        double belief,
        double uncertainty,
        int deg_defeat,
        int deg_conflict,
        int deg_empirical_tests,
        double alpha_penalty = 1.2
    ) {
        double consensus_strength = belief * (1.0 - uncertainty);
        // Exponential penalty for any existing defeaters or active conflicts
        double lack_of_adversarial_testing = std::exp(-alpha_penalty * static_cast<double>(deg_defeat + deg_conflict));
        // Inverse logarithmic damping on empirical test count
        double empirical_scarcity = 1.0 / (1.0 + std::log(1.0 + std::max(0, deg_empirical_tests)));
        return std::clamp(consensus_strength * lack_of_adversarial_testing * empirical_scarcity, 0.0, 1.0);
    }

    static std::vector<BlindSpotCluster> scan_for_blind_spots(
        const std::unordered_map<std::string, ConsolidationNode>& nodes,
        double tau_vulnerability_threshold = 0.60
    ) {
        std::vector<BlindSpotCluster> detected;
        for (const auto& kv : nodes) {
            const auto& n = kv.second;
            if (!n.is_hypothesis) continue;

            double vuln = compute_vulnerability(
                n.belief, n.uncertainty, n.deg_defeat, n.deg_conflict, n.total_degree
            );

            if (vuln >= tau_vulnerability_threshold && n.deg_defeat == 0 && n.deg_conflict == 0) {
                BlindSpotCluster c;
                c.cluster_id = n.id;
                c.hypothesis_label = n.label;
                c.belief = n.belief;
                c.uncertainty = n.uncertainty;
                c.degree_defeater_tests = n.deg_defeat;
                c.degree_conflict_edges = n.deg_conflict;
                c.degree_empirical_citations = n.total_degree;
                c.blind_spot_vulnerability_score = vuln;
                c.diagnosis = "CRITICAL BLIND-SPOT: high consensus (b=" +
                              std::to_string(n.belief).substr(0, 4) +
                              ") with 0 defeater tests and 0 conflict challenges";
                detected.push_back(c);
            }
        }

        // Secondary tie-breaker on equal vulnerability score
        std::sort(detected.begin(), detected.end(), [](const auto& a, const auto& b) {
            if (std::abs(a.blind_spot_vulnerability_score - b.blind_spot_vulnerability_score) > 1e-4) {
                return a.blind_spot_vulnerability_score > b.blind_spot_vulnerability_score;
            }
            if (std::abs(a.belief - b.belief) > 1e-4) {
                return a.belief > b.belief;
            }
            return a.cluster_id < b.cluster_id;
        });
        return detected;
    }
};

// =============================================================================
// MODULE 3: Budgeted Value-of-Information (VoI) Intervention Policy (100% Domain-Agnostic)
// Models interventions generically: (action_id, cost, target_cluster_id, modality)
// Computes Expected Epistemic Tension Reduction (E[Delta T]) per unit cost.
// =============================================================================
struct GenericInterventionAction {
    std::string action_id;
    std::string target_cluster_id;
    std::string modality_type;
    double cost = 1.0;                     // Generic cost units
    double expected_tension_reduction = 0.0; // E[Delta T]
    double execution_probability = 1.0;
};

struct VoIPolicyResult {
    std::vector<GenericInterventionAction> selected_actions;
    double total_cost = 0.0;
    double total_expected_tension_reduction = 0.0;
    double tension_reduction_efficiency = 0.0; // E[Delta T] / cost
};

class BudgetedVoIPolicyEngine {
public:
    // Pure domain-agnostic budget knapsack policy (Greedy Fractional / Bounded 0-1)
    static VoIPolicyResult optimize_interventions(
        std::vector<GenericInterventionAction> candidate_actions,
        double budget_limit
    ) {
        VoIPolicyResult result;
        if (candidate_actions.empty() || std::isnan(budget_limit) || budget_limit <= 0.0) return result;

        // Fuzz Guard: Sanitize costs and gains (reject NaN, Inf, and non-positive costs)
        std::vector<GenericInterventionAction> valid_actions;
        for (const auto& a : candidate_actions) {
            if (std::isnan(a.cost) || std::isinf(a.cost) || a.cost <= 0.0) continue;
            if (std::isnan(a.expected_tension_reduction) || a.expected_tension_reduction < 0.0) continue;
            valid_actions.push_back(a);
        }

        // Sort actions by epistemic efficiency: E[Delta T] / cost descending with deterministic tie-breaker
        std::sort(valid_actions.begin(), valid_actions.end(), [](const auto& a, const auto& b) {
            double eff_a = a.expected_tension_reduction / a.cost;
            double eff_b = b.expected_tension_reduction / b.cost;
            if (std::abs(eff_a - eff_b) > 1e-6) return eff_a > eff_b;
            return a.action_id < b.action_id;
        });

        double current_cost = 0.0;
        double current_relief = 0.0;

        for (const auto& act : valid_actions) {
            if (current_cost + act.cost <= budget_limit + 1e-9) {
                result.selected_actions.push_back(act);
                current_cost += act.cost;
                current_relief += act.expected_tension_reduction;
            }
        }

        result.total_cost = current_cost;
        result.total_expected_tension_reduction = current_relief;
        result.tension_reduction_efficiency = (current_cost > 0.0) ? (current_relief / current_cost) : 0.0;
        return result;
    }

    // Benchmark baseline: Cost-unaware greedy sampling policy
    static VoIPolicyResult run_cost_unaware_greedy_baseline(
        std::vector<GenericInterventionAction> candidate_actions,
        double budget_limit
    ) {
        VoIPolicyResult result;
        if (candidate_actions.empty() || budget_limit <= 0.0) return result;

        // Sort actions purely by expected tension reduction, ignoring cost
        std::sort(candidate_actions.begin(), candidate_actions.end(), [](const auto& a, const auto& b) {
            return a.expected_tension_reduction > b.expected_tension_reduction;
        });

        double current_cost = 0.0;
        double current_relief = 0.0;

        for (const auto& act : candidate_actions) {
            if (current_cost + act.cost <= budget_limit + 1e-9) {
                result.selected_actions.push_back(act);
                current_cost += act.cost;
                current_relief += act.expected_tension_reduction;
            }
        }

        result.total_cost = current_cost;
        result.total_expected_tension_reduction = current_relief;
        result.tension_reduction_efficiency = (current_cost > 0.0) ? (current_relief / current_cost) : 0.0;
        return result;
    }

    // Benchmark baseline: Random sampling policy (averaged over trials)
    static VoIPolicyResult run_random_baseline(
        std::vector<GenericInterventionAction> candidate_actions,
        double budget_limit,
        unsigned int seed = 42
    ) {
        VoIPolicyResult result;
        std::mt19937 rng(seed);
        double sum_relief = 0.0, sum_cost = 0.0;
        int trials = 50;

        for (int t = 0; t < trials; ++t) {
            std::shuffle(candidate_actions.begin(), candidate_actions.end(), rng);
            double current_cost = 0.0;
            double current_relief = 0.0;

            for (const auto& act : candidate_actions) {
                if (current_cost + act.cost <= budget_limit + 1e-9) {
                    current_cost += act.cost;
                    current_relief += act.expected_tension_reduction;
                }
            }
            sum_relief += current_relief;
            sum_cost += current_cost;
        }

        result.total_cost = sum_cost / trials;
        result.total_expected_tension_reduction = sum_relief / trials;
        result.tension_reduction_efficiency = (result.total_cost > 0.0) ? (result.total_expected_tension_reduction / result.total_cost) : 0.0;
        return result;
    }
};

} // namespace archaeophd
