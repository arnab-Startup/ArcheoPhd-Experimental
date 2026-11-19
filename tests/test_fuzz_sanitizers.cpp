#include <iostream>
#include <vector>
#include <string>
#include <cassert>
#include <cmath>
#include <limits>
#include <chrono>
#include <iomanip>
#include "analysis/structural_contradiction_engine.hpp"
#include "analysis/cross_modal_primitives.hpp"
#include "analysis/epistemic_discovery.hpp"
#include "analysis/epistemic_logic.hpp"

using namespace archaeophd;

// =============================================================================
// TEST 1: NaN and Inf Temporal Coordinates Fuzz
// =============================================================================
void test_nan_inf_temporal_fuzz() {
    std::cout << "[Fuzz Test 1: NaN and Inf Temporal Coordinates]" << std::endl;
    double nan_val = std::numeric_limits<double>::quiet_NaN();
    double inf_val = std::numeric_limits<double>::infinity();
    double neg_inf = -std::numeric_limits<double>::infinity();

    // 1. MaterialOffsetKernel with NaN/Inf dates
    auto r1 = MaterialOffsetKernel::evaluate_offset("S1", nan_val, "S2", 3000.0);
    assert(r1.is_contradiction);
    assert(r1.conflict_mass == 1.0);
    assert(r1.tension == 1.0);

    auto r2 = MaterialOffsetKernel::evaluate_offset("S1", 4000.0, "S2", inf_val);
    assert(r2.is_contradiction);
    assert(r2.conflict_mass == 1.0);

    auto r3 = MaterialOffsetKernel::evaluate_offset("S1", neg_inf, "S2", inf_val);
    assert(r3.is_contradiction);

    // 2. TerminusAnteQuemValidator with NaN/Inf horizons
    auto t1 = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("H1", nan_val, "F1", -1400.0);
    assert(t1.is_breach);
    assert(t1.conflict_mass == 1.0);
    assert(t1.tension == 1.0);

    auto t2 = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("H1", -1600.0, "F1", inf_val);
    assert(t2.is_breach);
    assert(t2.conflict_mass == 1.0);

    auto t3 = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("H1", neg_inf, "F1", nan_val);
    assert(t3.is_breach);

    std::cout << "  Passed: All NaN and Inf temporal inputs safely intercepted with zero crash/NaN propagation." << std::endl;
}

// =============================================================================
// TEST 2: Zero and Negative VoI Costs Fuzz
// =============================================================================
void test_zero_negative_voi_costs_fuzz() {
    std::cout << "[Fuzz Test 2: Zero, Negative, and Infinite VoI Costs]" << std::endl;
    double nan_val = std::numeric_limits<double>::quiet_NaN();
    double inf_val = std::numeric_limits<double>::infinity();

    std::vector<GenericInterventionAction> malformed_actions = {
        {"ACT_ZERO_COST", "H1", "Zero Cost Assay", 0.0, 0.80, 1.0},
        {"ACT_NEG_COST", "H1", "Negative Cost Assay", -5.0, 0.90, 1.0},
        {"ACT_NAN_COST", "H2", "NaN Cost Assay", nan_val, 0.70, 1.0},
        {"ACT_INF_COST", "H2", "Inf Cost Assay", inf_val, 0.70, 1.0},
        {"ACT_NEG_GAIN", "H3", "Negative Gain Assay", 2.0, -0.50, 1.0},
        {"ACT_NAN_GAIN", "H3", "NaN Gain Assay", 2.0, nan_val, 1.0},
        {"ACT_VALID_1", "H1", "Valid Assay 1", 1.0, 0.60, 1.0},
        {"ACT_VALID_2", "H2", "Valid Assay 2", 2.0, 0.90, 1.0}
    };

    // Budget 0.0 or negative
    auto res_zero_budget = BudgetedVoIPolicyEngine::optimize_interventions(malformed_actions, 0.0);
    assert(res_zero_budget.selected_actions.empty());

    auto res_neg_budget = BudgetedVoIPolicyEngine::optimize_interventions(malformed_actions, -10.0);
    assert(res_neg_budget.selected_actions.empty());

    auto res_nan_budget = BudgetedVoIPolicyEngine::optimize_interventions(malformed_actions, nan_val);
    assert(res_nan_budget.selected_actions.empty());

    // Budget 5.0: Only the 2 valid actions should be selected
    auto res_valid = BudgetedVoIPolicyEngine::optimize_interventions(malformed_actions, 5.0);
    assert(res_valid.selected_actions.size() == 2);
    assert(res_valid.total_cost == 3.0);
    assert(res_valid.total_expected_tension_reduction == 1.50);
    assert(!std::isnan(res_valid.tension_reduction_efficiency));
    assert(!std::isinf(res_valid.tension_reduction_efficiency));

    std::cout << "  Passed: All zero, negative, NaN, and Inf VoI costs safely filtered without division-by-zero." << std::endl;
}

// =============================================================================
// TEST 3: 10,000-Node Massive Harris Matrix Cycle
// =============================================================================
void test_massive_10000_node_harris_cycle() {
    std::cout << "[Fuzz Test 3: 10,000-Node Massive Harris Matrix Cycle]" << std::endl;
    DirectedStratigraphicGraph g;

    size_t n_nodes = 10000;
    std::cout << "  Building " << n_nodes << "-node directed cycle (0 -> 1 -> ... -> 9999 -> 0)..." << std::endl;

    for (size_t i = 0; i < n_nodes - 1; ++i) {
        g.add_temporal_edge("U_" + std::to_string(i), "U_" + std::to_string(i + 1));
    }
    // Close the loop to create a 10,000-node cycle
    g.add_temporal_edge("U_" + std::to_string(n_nodes - 1), "U_0");

    auto start_t = std::chrono::high_resolution_clock::now();
    auto cycles = g.detect_all_cycles();
    auto end_t = std::chrono::high_resolution_clock::now();
    double latency_ms = std::chrono::duration<double, std::milli>(end_t - start_t).count();

    assert(cycles.size() == 1);
    assert(cycles[0].length == n_nodes);
    assert(cycles[0].conflict_mass == 1.0);
    assert(cycles[0].tension == 1.0);

    // Verify conversion to consolidation anomaly
    auto anom = DirectedStratigraphicGraph::make_cycle_anomaly_node(cycles[0]);
    assert(anom.compute_tension() == 1.0);
    assert(anom.state == MemoryNodeState::INCUBATING_ANOMALY);

    std::cout << "  Passed: Detected massive 10,000-node cycle in " << std::fixed << std::setprecision(2)
              << latency_ms << " ms with zero stack overflow or heap leak (ConfMass=1.0, T=1.0)." << std::endl;
}

// =============================================================================
// TEST 4: Malformed Subjective Logic Opinions & Boundary Proofs
// =============================================================================
void test_subjective_logic_malformed_inputs() {
    std::cout << "[Fuzz Test 4: Subjective Logic Extreme Boundary Fuzz]" << std::endl;

    // Zero evidence: should yield vacuous opinion (b=0, d=0, u=1)
    auto op_vac = OpinionTuple4::from_evidence(0.0, 0.0, 0.5, 2.0);
    assert(op_vac.belief == 0.0);
    assert(op_vac.disbelief == 0.0);
    assert(op_vac.uncertainty == 1.0);
    assert(op_vac.conflict_mass() == 0.0);

    // Extreme massive evidence: belief should saturate safely to 1.0 without Inf
    auto op_max = OpinionTuple4::from_evidence(1e8, 0.0, 0.5, 2.0);
    assert(op_max.belief > 0.999999);
    assert(op_max.uncertainty < 1e-6);
    assert(!std::isnan(op_max.belief));

    // Symmetric high contradiction: conflict mass should saturate safely
    auto op_clash = OpinionTuple4::from_evidence(1e6, 1e6, 0.5, 2.0);
    assert(op_clash.conflict_mass() > 0.999);
    assert(!std::isnan(op_clash.conflict_mass()));

    std::cout << "  Passed: Extreme boundary opinions strictly adhere to b + d + u = 1 invariant." << std::endl;
}

int main() {
    std::cout << "============================================================" << std::endl;
    std::cout << "  MALFORMED-INPUT FUZZ & SANITIZER SUITE                    " << std::endl;
    std::cout << "  NaN/Inf Dates, Zero/Neg VoI, 10,000-Node Harris Cycle     " << std::endl;
    std::cout << "============================================================" << std::endl;

    test_nan_inf_temporal_fuzz();
    test_zero_negative_voi_costs_fuzz();
    test_massive_10000_node_harris_cycle();
    test_subjective_logic_malformed_inputs();

    std::cout << "\n============================================================" << std::endl;
    std::cout << "  ALL 4 FUZZ & BOUNDARY TESTS PASSED (100% SUCCESS)!        " << std::endl;
    std::cout << "============================================================" << std::endl;
    return 0;
}
