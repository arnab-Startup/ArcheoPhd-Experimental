#pragma once

#include <string>
#include <vector>
#include <unordered_map>
#include <unordered_set>
#include <algorithm>
#include <cmath>
#include "memory_consolidation.hpp"

namespace archaeophd {

// =============================================================================
// PRIMITIVE 1: Directed Cycle Detection in Partial-Order Graphs
// Domain Application: Harris Matrix Recording Paradoxes (e.g. Pit cuts Wall,
// Wall rests on Floor, Floor seals Pit)
// =============================================================================
struct StratigraphicRelation {
    std::string older_unit;
    std::string younger_unit;
    std::string source_note;
};

struct DirectedCycleContradiction {
    std::string cycle_id;
    std::vector<std::string> path; // e.g., ["Pit 101", "Floor 103", "Wall 102", "Pit 101"]
    size_t length = 0;
    double conflict_mass = 1.0;    // Hard structural contradiction
    double tension = 1.0;
};

class DirectedStratigraphicGraph {
private:
    std::unordered_map<std::string, std::vector<std::string>> adj_;
    std::unordered_map<std::string, std::string> edge_evidence_;
    std::unordered_set<std::string> vertices_;

    // Heap-safe Iterative DFS for cycle detection (Safely handles 10,000+ node cycles without stack overflow)
    void iterative_find_cycles(
        const std::string& start_node,
        std::unordered_map<std::string, int>& color,
        std::vector<DirectedCycleContradiction>& detected_cycles
    ) const {
        struct DfsFrame {
            std::string u;
            size_t edge_idx = 0;
        };
        std::vector<DfsFrame> stack;
        std::vector<std::string> path;

        color[start_node] = 1; // Mark as visiting on recursion stack
        stack.push_back({start_node, 0});
        path.push_back(start_node);

        while (!stack.empty()) {
            auto& top = stack.back();
            auto it = adj_.find(top.u);
            if (it != adj_.end() && top.edge_idx < it->second.size()) {
                const std::string& v = it->second[top.edge_idx++];
                if (color[v] == 1) {
                    // Back-edge detected! Directed cycle found: v -> ... -> top.u -> v
                    DirectedCycleContradiction cycle;
                    auto start_it = std::find(path.begin(), path.end(), v);
                    for (auto p = start_it; p != path.end(); ++p) {
                        cycle.path.push_back(*p);
                    }
                    cycle.path.push_back(v);
                    cycle.length = cycle.path.size() - 1;
                    cycle.conflict_mass = 1.0;
                    cycle.tension = 1.0;

                    std::string id = "CYCLE";
                    if (cycle.length <= 10) {
                        for (const auto& node : cycle.path) id += "_" + node;
                    } else {
                        id += "_MASSIVE_N" + std::to_string(cycle.length) + "_" + cycle.path.front();
                    }
                    cycle.cycle_id = id;
                    detected_cycles.push_back(cycle);
                } else if (color[v] == 0) {
                    color[v] = 1;
                    path.push_back(v);
                    stack.push_back({v, 0});
                }
            } else {
                color[top.u] = 2; // Visited
                path.pop_back();
                stack.pop_back();
            }
        }
    }

public:
    void add_temporal_edge(const std::string& older_unit, const std::string& younger_unit, const std::string& note = "") {
        adj_[older_unit].push_back(younger_unit);
        vertices_.insert(older_unit);
        vertices_.insert(younger_unit);
        if (!note.empty()) {
            edge_evidence_[older_unit + "->" + younger_unit] = note;
        }
    }

    std::vector<DirectedCycleContradiction> detect_all_cycles() const {
        std::vector<DirectedCycleContradiction> detected_cycles;
        std::unordered_map<std::string, int> color;
        for (const auto& v : vertices_) color[v] = 0;

        for (const auto& v : vertices_) {
            if (color[v] == 0) {
                iterative_find_cycles(v, color, detected_cycles);
            }
        }
        return detected_cycles;
    }

    // Convert detected cycles into quarantined anomaly nodes for MemoryConsolidationEngine
    static ConsolidationNode make_cycle_anomaly_node(const DirectedCycleContradiction& cycle) {
        ConsolidationNode anom;
        anom.id = cycle.cycle_id;
        anom.label = "Stratigraphic Paradox Loop (" + std::to_string(cycle.length) + "-cycle)";
        anom.belief = 1.0;
        anom.disbelief = 0.0;
        anom.uncertainty = 0.0;
        anom.conflict_mass = 1.0;
        anom.surprisal_s = 1.0;
        anom.deg_conflict = static_cast<int>(cycle.length);
        anom.deg_defeat = 2;
        anom.state = MemoryNodeState::INCUBATING_ANOMALY;
        return anom;
    }
};

// =============================================================================
// PRIMITIVE 2: Hard Asymmetric Terminus Ante Quem (TAQ) Upper Bounds
// Domain Application: Sealed Horizon Violations (e.g. Dated volcanic tephra,
// destruction layer, or palace floor capping a trench; younger artifact logged beneath)
// =============================================================================
struct TaqEvaluationResult {
    std::string horizon_id;
    std::string find_id;
    double taq_calendar_year = 0.0; // e.g. -1600 (Thera tephra 1600 BCE)
    double find_calendar_year = 0.0; // e.g. -1400 (artifact 1400 BCE)
    double breach_years = 0.0;
    bool is_breach = false;
    double conflict_mass = 0.0;
    double tension = 0.0;
    std::string diagnosis;
};

class TerminusAnteQuemValidator {
public:
    // Calendar years: astronomical / signed (e.g., -1600 is 1600 BCE, +79 is 79 CE).
    // Older events have smaller/more negative calendar values; younger events have larger values.
    // Physical law: finds sealed UNDER a horizon must have find_date <= taq_date.
    // Breach occurs when find_date > taq_date (the find is younger than its sealed ceiling!).
    static TaqEvaluationResult evaluate_find_under_sealed_horizon(
        const std::string& horizon_id,
        double taq_calendar_year,
        const std::string& find_id,
        double find_calendar_year,
        bool is_sealed_context = true
    ) {
        TaqEvaluationResult res;
        res.horizon_id = horizon_id;
        res.find_id = find_id;
        res.taq_calendar_year = taq_calendar_year;
        res.find_calendar_year = find_calendar_year;

        // Fuzz Guard: Reject NaN and Inf temporal inputs immediately
        if (std::isnan(taq_calendar_year) || std::isnan(find_calendar_year) ||
            std::isinf(taq_calendar_year) || std::isinf(find_calendar_year)) {
            res.is_breach = true;
            res.breach_years = 9999.0;
            res.conflict_mass = 1.0;
            res.tension = 1.0;
            res.diagnosis = "MALFORMED INPUT: NaN or Inf temporal coordinate detected";
            return res;
        }

        if (!is_sealed_context) {
            // Unsealed/disturbed topsoil does not form a hard physical TAQ ceiling
            res.is_breach = false;
            res.breach_years = 0.0;
            res.conflict_mass = 0.0;
            res.tension = 0.05;
            res.diagnosis = "Unsealed context: permeable to intrusive movement";
            return res;
        }

        // Asymmetric TAQ violation calculation:
        // breach_years = max(0.0, find_date - taq_date)
        double breach = std::max(0.0, find_calendar_year - taq_calendar_year);
        res.breach_years = breach;

        if (breach > 0.0) {
            // Hard Asymmetric TAQ Breach: Material younger than sealed ceiling
            res.is_breach = true;
            res.conflict_mass = std::min(1.0, 0.40 + (breach / 200.0));
            // Tension calculation under bounded tension operator:
            // S = 0.95 (high surprisal), b = 0.92
            double b = 0.92;
            double s = 0.95;
            double bounded_gap = s * 1.0;
            res.tension = b * std::max(bounded_gap, res.conflict_mass);
            res.diagnosis = "Hard TAQ breach: sealed horizon at " + std::to_string(static_cast<int>(taq_calendar_year)) +
                            " breached by find dated " + std::to_string(static_cast<int>(find_calendar_year)) +
                            " (younger by " + std::to_string(static_cast<int>(breach)) + " years)";
        } else {
            // Routine taphonomic consistency: find is older than sealed ceiling
            res.is_breach = false;
            res.conflict_mass = 0.0;
            res.tension = 0.04;
            res.diagnosis = "Stratigraphically consistent: find predates sealed horizon ceiling";
        }

        return res;
    }

    // Convert TAQ breach into quarantined anomaly node for MemoryConsolidationEngine
    static ConsolidationNode make_taq_anomaly_node(const TaqEvaluationResult& taq) {
        ConsolidationNode anom;
        anom.id = "TAQ_BREACH_" + taq.horizon_id + "_" + taq.find_id;
        anom.label = taq.diagnosis;
        anom.belief = 0.92;
        anom.uncertainty = 0.05;
        anom.surprisal_s = 0.95;
        anom.conflict_mass = taq.conflict_mass;
        anom.deg_defeat = 2;
        anom.deg_conflict = 1;
        anom.state = MemoryNodeState::INCUBATING_ANOMALY;
        return anom;
    }
};

} // namespace archaeophd
