#pragma once

#include <iostream>
#include <vector>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <map>
#include <set>
#include <cmath>
#include <algorithm>
#include <numeric>
#include <memory>
#include <array>
#include "analysis/epistemic_logic.hpp"

namespace archaeophd {

enum class MemoryNodeState {
    ACTIVE_WORKING,
    INCUBATING_ANOMALY,
    COMPRESSED_EXPLAINED,
    ORPHANED_ANOMALY
};

enum class HypothesisFalsificationType {
    NONE,
    MUTABLE_DEFEATER,       // Defeated by mutable assumption/defeater (kappa_hyp = 1.0)
    IMMUTABLE_OBSERVATION   // Settled history directly refuted by physical fact (kappa_hyp = 0.0)
};

struct AttributeTagSet {
    std::unordered_set<std::string> tags;

    static double jaccard(const AttributeTagSet& a, const AttributeTagSet& b) {
        if (a.tags.empty() && b.tags.empty()) return 1.0;
        if (a.tags.empty() || b.tags.empty()) return 0.0;
        size_t inter = 0;
        for (const auto& t : a.tags) {
            if (b.tags.count(t)) inter++;
        }
        size_t un = a.tags.size() + b.tags.size() - inter;
        return (un > 0) ? (static_cast<double>(inter) / un) : 0.0;
    }
};

struct StructuralFingerprint {
    static constexpr size_t BINS = 16;
    std::array<double, BINS> hist{};

    void normalize() {
        double norm = 0.0;
        for (double v : hist) norm += v * v;
        norm = std::sqrt(norm);
        if (norm > 1e-9) {
            for (double& v : hist) v /= norm;
        }
    }

    static double cosine(const StructuralFingerprint& a, const StructuralFingerprint& b) {
        double dot = 0.0;
        for (size_t i = 0; i < BINS; ++i) dot += a.hist[i] * b.hist[i];
        return std::clamp(dot, -1.0, 1.0);
    }
};

struct CompressedSuperNode {
    std::string id;
    std::string parent_warrant_id;
    std::vector<std::string> root_ids; // Preserves Problem 1 Eq. 2A idempotency
    double mean_belief = 0.0;
    double mean_uncertainty = 1.0;
    int leaf_count = 0;
    MemoryNodeState state = MemoryNodeState::COMPRESSED_EXPLAINED;
    bool rehydration_signaled = false;
};

struct ConsolidationNode {
    std::string id;
    std::string label;
    MemoryNodeState state = MemoryNodeState::ACTIVE_WORKING;
    double belief = 0.5;
    double disbelief = 0.0;
    double uncertainty = 0.5;
    double conflict_mass = 0.0;
    double max_explanatory_phi = 0.0;
    double surprisal_s = 0.0; // Contract 1: Pure-core surprisal in [0, 1], defaults to 0.0
    bool is_hypothesis = false;
    HypothesisFalsificationType falsification_type = HypothesisFalsificationType::NONE; // Contract 2
    int deg_defeat = 0;
    int deg_conflict = 0;
    int total_degree = 0;
    double last_active_time = 0.0;
    double birth_event_time = 0.0;
    AttributeTagSet attributes;
    StructuralFingerprint wl_fingerprint;
    std::vector<float> embedding; // Optional opaque semantic vector
    std::string parent_warrant_id;
    std::string super_node_id;

    // Patched Equation 1: Bounded Tension with Pure-Core Surprisal & Guarded Defeaters
    double compute_tension() const {
        double kappa_hyp = 0.0;
        if (is_hypothesis) {
            if (falsification_type == HypothesisFalsificationType::MUTABLE_DEFEATER) {
                kappa_hyp = 1.0;
            } else if (falsification_type == HypothesisFalsificationType::IMMUTABLE_OBSERVATION) {
                kappa_hyp = 0.0;
            }
        }
        double effective_mass = belief + kappa_hyp * disbelief;
        double gap = std::clamp(1.0 - max_explanatory_phi, 0.0, 1.0);
        double bounded_gap = surprisal_s * gap;
        double tension = effective_mass * std::max(bounded_gap, conflict_mass);
        return std::clamp(tension, 0.0, 1.0);
    }
};

struct ProbeCandidateLink {
    std::string query_node_id;
    std::string target_anomaly_id;
    double candidate_score = 0.0;
};

class MemoryConsolidationEngine {
private:
    std::unordered_map<std::string, ConsolidationNode> nodes_;
    std::unordered_map<std::string, CompressedSuperNode> super_nodes_;
    std::set<std::string> incubation_buffer_; // M_incub
    std::vector<std::string> rehydration_signals_;

    size_t k_max_incub_ = 50;
    size_t overflow_drops_count_ = 0;
    double gamma_enter_ = 0.70; // Schmitt hysteresis enter threshold
    double gamma_exit_ = 0.45;  // Schmitt hysteresis exit threshold
    double theta_collapse_ = 0.30;
    double beta_fast_ = 1.5;
    double beta_slow_ = 0.15;
    double eta_leverage_ = 1.5;
    double rho_redundancy_ = 2.0;
    double time_c_ = 0.05;
    size_t k_probe_max_ = 5;

public:
    explicit MemoryConsolidationEngine(size_t k_max_incub = 50, double gamma_enter = 0.70, double gamma_exit = 0.45)
        : k_max_incub_(k_max_incub), gamma_enter_(gamma_enter), gamma_exit_(gamma_exit) {}

    void set_k_max_incub(size_t k) { k_max_incub_ = k; }
    size_t get_k_max_incub() const { return k_max_incub_; }
    size_t overflow_drops() const { return overflow_drops_count_; }
    void reset_overflow_drops() { overflow_drops_count_ = 0; }
    double get_gamma_enter() const { return gamma_enter_; }
    double get_gamma_exit() const { return gamma_exit_; }
    const std::set<std::string>& incubation_buffer() const { return incubation_buffer_; }
    const std::unordered_map<std::string, ConsolidationNode>& nodes() const { return nodes_; }
    std::unordered_map<std::string, ConsolidationNode>& mutable_nodes() { return nodes_; }
    const std::unordered_map<std::string, CompressedSuperNode>& super_nodes() const { return super_nodes_; }
    const std::vector<std::string>& rehydration_signals() const { return rehydration_signals_; }
    void clear_rehydration_signals() { rehydration_signals_.clear(); }

    void add_node(const ConsolidationNode& n) {
        nodes_[n.id] = n;
        if (nodes_[n.id].state == MemoryNodeState::INCUBATING_ANOMALY) {
            incubation_buffer_.insert(n.id);
            enforce_incubation_capacity(n.birth_event_time);
        } else {
            update_incubation_status(n.id, n.birth_event_time);
        }
    }

    double compute_incubation_priority(const std::string& id, double current_time) const {
        auto it = nodes_.find(id);
        if (it == nodes_.end()) return 0.0;
        const auto& n = it->second;

        double tension = n.compute_tension();
        double leverage = 1.0 + eta_leverage_ * std::log(1.0 + n.deg_defeat + n.deg_conflict);

        double max_cos = 0.0;
        for (const auto& other_id : incubation_buffer_) {
            if (other_id == id) continue;
            auto o_it = nodes_.find(other_id);
            if (o_it != nodes_.end()) {
                double c = StructuralFingerprint::cosine(n.wl_fingerprint, o_it->second.wl_fingerprint);
                if (c > max_cos) max_cos = c;
            }
        }

        double redundancy_discount = 1.0 / (1.0 + rho_redundancy_ * std::max(0.0, max_cos));
        double delta_t = std::max(0.0, current_time - n.birth_event_time);
        double time_factor = std::pow(1.0 + time_c_ * delta_t, -beta_slow_);

        return tension * leverage * redundancy_discount * time_factor;
    }

    // Trap B2: Dual-Threshold Schmitt Trigger Hysteresis Gate
    bool update_incubation_status(const std::string& id, double current_time) {
        auto it = nodes_.find(id);
        if (it == nodes_.end()) return false;
        auto& n = it->second;

        double t = n.compute_tension();
        if (n.state != MemoryNodeState::INCUBATING_ANOMALY) {
            // Must cross higher threshold to enter incubation
            if (t >= gamma_enter_) {
                n.state = MemoryNodeState::INCUBATING_ANOMALY;
                incubation_buffer_.insert(id);
                enforce_incubation_capacity(current_time);
                return true; // State changed
            }
        } else {
            // Must fall below lower threshold to release from incubation
            if (t <= gamma_exit_) {
                n.state = MemoryNodeState::ACTIVE_WORKING;
                incubation_buffer_.erase(id);
                return true; // State changed
            }
        }
        return false; // Hysteresis band (0.45 < t < 0.70): ZERO state transitions!
    }

    void enforce_incubation_capacity(double current_time) {
        if (k_max_incub_ == 0) return; // Unbounded mode: zero silent drops
        while (incubation_buffer_.size() > k_max_incub_) {
            std::string min_id;
            double min_p = 1e18;
            for (const auto& id : incubation_buffer_) {
                double p = compute_incubation_priority(id, current_time);
                if (p < min_p) {
                    min_p = p;
                    min_id = id;
                }
            }
            if (!min_id.empty()) {
                incubation_buffer_.erase(min_id);
                nodes_[min_id].state = MemoryNodeState::ACTIVE_WORKING;
                overflow_drops_count_++;
            } else {
                break;
            }
        }
    }

    // Patch 2: Skeleton-Preserving Compression
    std::string compress_explained_leaves(const std::string& parent_warrant_id, const std::vector<std::string>& leaf_ids) {
        if (leaf_ids.empty()) return "";

        std::string s_id = "SUPER_" + parent_warrant_id;
        CompressedSuperNode sn;
        sn.id = s_id;
        sn.parent_warrant_id = parent_warrant_id;
        sn.leaf_count = static_cast<int>(leaf_ids.size());

        double sum_b = 0.0, sum_u = 0.0;
        for (const auto& lid : leaf_ids) {
            auto it = nodes_.find(lid);
            if (it != nodes_.end()) {
                sum_b += it->second.belief;
                sum_u += it->second.uncertainty;
                sn.root_ids.push_back(lid);
                it->second.state = MemoryNodeState::COMPRESSED_EXPLAINED;
                it->second.super_node_id = s_id;
                incubation_buffer_.erase(lid);
            }
        }
        sn.mean_belief = sum_b / leaf_ids.size();
        sn.mean_uncertainty = sum_u / leaf_ids.size();
        sn.state = MemoryNodeState::COMPRESSED_EXPLAINED;
        super_nodes_[s_id] = sn;
        return s_id;
    }

    // Retroactive Re-Inflation Hook
    void check_warrant_invalidation(const std::string& warrant_id, double current_warrant_phi) {
        if (current_warrant_phi >= theta_collapse_) return;

        for (auto& kv : super_nodes_) {
            auto& sn = kv.second;
            if (sn.parent_warrant_id == warrant_id && sn.state == MemoryNodeState::COMPRESSED_EXPLAINED) {
                sn.state = MemoryNodeState::ORPHANED_ANOMALY;
                sn.rehydration_signaled = true;
                rehydration_signals_.push_back(sn.id);

                ConsolidationNode orphan;
                orphan.id = sn.id;
                orphan.label = "Orphaned Cluster from " + warrant_id;
                orphan.belief = sn.mean_belief;
                orphan.uncertainty = sn.mean_uncertainty;
                orphan.surprisal_s = 1.0; // High surprisal from sudden collapse
                orphan.max_explanatory_phi = current_warrant_phi;
                orphan.state = MemoryNodeState::INCUBATING_ANOMALY;
                nodes_[orphan.id] = orphan;
                incubation_buffer_.insert(orphan.id);
            }
        }
    }

    // Patch 3: Stage 1 Pure-Topology Candidate Proposal
    std::vector<ProbeCandidateLink> propose_candidates(
        const std::string& query_id,
        double lambda1 = 0.60,
        double lambda2 = 0.40,
        double tau_cand = 0.40
    ) const {
        std::vector<ProbeCandidateLink> probes;
        auto q_it = nodes_.find(query_id);
        if (q_it == nodes_.end()) return probes;
        const auto& q = q_it->second;

        std::vector<std::pair<double, std::string>> scored;
        for (const auto& a_id : incubation_buffer_) {
            if (a_id == query_id) continue;
            auto a_it = nodes_.find(a_id);
            if (a_it == nodes_.end()) continue;
            const auto& a = a_it->second;

            double cos_wl = StructuralFingerprint::cosine(q.wl_fingerprint, a.wl_fingerprint);
            double jacc = AttributeTagSet::jaccard(q.attributes, a.attributes);
            double score = lambda1 * cos_wl + lambda2 * jacc;

            if (score >= tau_cand) {
                scored.push_back({score, a_id});
            }
        }

        std::sort(scored.begin(), scored.end(), [](const auto& x, const auto& y) {
            return x.first > y.first;
        });

        size_t limit = std::min(k_probe_max_, scored.size());
        for (size_t i = 0; i < limit; ++i) {
            probes.push_back(ProbeCandidateLink{query_id, scored[i].second, scored[i].first});
        }
        return probes;
    }

    // Stage 2: Bounded Probe & Explanatory Relief
    bool evaluate_explanatory_relief(
        const std::string& query_id,
        const std::string& anomaly_id,
        double simulated_phi_given_query,
        double delta_relief_hurdle = 0.50
    ) {
        auto it = nodes_.find(anomaly_id);
        if (it == nodes_.end()) return false;
        auto& a = it->second;

        double old_tension = a.compute_tension();
        double old_phi = a.max_explanatory_phi;
        a.max_explanatory_phi = std::max(old_phi, simulated_phi_given_query);
        double new_tension = a.compute_tension();

        double relief = std::max(0.0, old_tension - new_tension);
        if (relief >= delta_relief_hurdle && new_tension <= gamma_exit_) {
            a.state = MemoryNodeState::ACTIVE_WORKING;
            incubation_buffer_.erase(anomaly_id);
            return true;
        }
        if (relief < delta_relief_hurdle) {
            a.max_explanatory_phi = old_phi;
        }
        return false;
    }
};

} // namespace archaeophd
