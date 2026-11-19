#include <iostream>
#include <vector>
#include <string>
#include <cassert>
#include <chrono>
#include <iomanip>
#include "analysis/structural_contradiction_engine.hpp"
#include "analysis/memory_consolidation.hpp"

using namespace archaeophd;

// =============================================================================
// TEST 1: Direct 3-Cycle Harris Matrix Recording Paradox
// =============================================================================
void test_harris_3_cycle_paradox() {
    std::cout << "[Test 1: Direct 3-Cycle Harris Matrix Paradox]" << std::endl;
    DirectedStratigraphicGraph g;

    // Field diary paradox:
    // 1. Season 1 note: Wall 102 was built first; Pit 101 cuts Wall 102 (Wall 102 older than Pit 101)
    g.add_temporal_edge("Wall_102", "Pit_101", "Pit 101 cuts Wall 102");
    // 2. Season 2 note: Floor 103 laid first; Wall 102 rests on Floor 103 (Floor 103 older than Wall 102)
    g.add_temporal_edge("Floor_103", "Wall_102", "Wall 102 rests on Floor 103");
    // 3. Combined note: Pit 101 dug first; Floor 103 seals Pit 101 (Pit 101 older than Floor 103)
    g.add_temporal_edge("Pit_101", "Floor_103", "Floor 103 seals Pit 101");

    auto cycles = g.detect_all_cycles();
    assert(cycles.size() >= 1);
    assert(cycles[0].length == 3);
    assert(cycles[0].conflict_mass == 1.0);
    assert(cycles[0].tension == 1.0);

    // Verify conversion to consolidation anomaly
    auto anom = DirectedStratigraphicGraph::make_cycle_anomaly_node(cycles[0]);
    assert(anom.compute_tension() >= 0.70);
    assert(anom.state == MemoryNodeState::INCUBATING_ANOMALY);

    std::cout << "  Passed: Detected impossible 3-cycle: " << cycles[0].path[0] << " -> "
              << cycles[0].path[1] << " -> " << cycles[0].path[2] << " -> " << cycles[0].path[3]
              << " | ConfMass: " << cycles[0].conflict_mass << " | Tension: " << cycles[0].tension << std::endl;
}

// =============================================================================
// TEST 2: Complex 50-Node Stratigraphy with Injected Recording Loop
// =============================================================================
void test_complex_graph_with_injected_loop() {
    std::cout << "[Test 2: Complex 50-Node Stratigraphic Graph with Injected Loop]" << std::endl;
    DirectedStratigraphicGraph g;

    // 50 valid linear stratigraphic strata from Neolithic to Roman
    for (int i = 1; i < 50; ++i) {
        g.add_temporal_edge("Layer_" + std::to_string(i), "Layer_" + std::to_string(i + 1));
    }

    // Injected 4-cycle loop across disturbed soundings: T1 -> T2 -> T3 -> T4 -> T1
    g.add_temporal_edge("Trench_T1", "Trench_T2");
    g.add_temporal_edge("Trench_T2", "Trench_T3");
    g.add_temporal_edge("Trench_T3", "Trench_T4");
    g.add_temporal_edge("Trench_T4", "Trench_T1");

    auto cycles = g.detect_all_cycles();
    assert(cycles.size() == 1);
    assert(cycles[0].length == 4);
    assert(cycles[0].path.front() == cycles[0].path.back()); // Cycle is closed
    for (const auto& node : cycles[0].path) {
        assert(node.rfind("Trench_T", 0) == 0); // Must be one of the injected loop trenches
    }

    std::cout << "  Passed: 50 valid linear strata produced 0 false cycles; exactly 1 isolated 4-cycle detected." << std::endl;
}

// =============================================================================
// TEST 3: 2-Cycle Direct Stratigraphic Contradiction (A <-> B)
// =============================================================================
void test_2_cycle_contradiction() {
    std::cout << "[Test 3: 2-Cycle Stratigraphic Self-Contradiction]" << std::endl;
    DirectedStratigraphicGraph g;

    // Two contradictory excavator notes: Layer A above Layer B and Layer B above Layer A
    g.add_temporal_edge("Unit_A", "Unit_B", "Excavator 1: Unit A is older than Unit B");
    g.add_temporal_edge("Unit_B", "Unit_A", "Excavator 2: Unit B is older than Unit A");

    auto cycles = g.detect_all_cycles();
    assert(cycles.size() == 1);
    assert(cycles[0].length == 2);
    assert(cycles[0].conflict_mass == 1.0);

    std::cout << "  Passed: 2-cycle contradiction detected between Unit_A and Unit_B." << std::endl;
}

// =============================================================================
// TEST 4: Volcanic Tephra TAQ Ceiling Breach (Thera 1600 BCE)
// =============================================================================
void test_thera_volcanic_taq_breach() {
    std::cout << "[Test 4: Volcanic Tephra TAQ Breach (Thera 1600 BCE)]" << std::endl;

    double thera_taq_bce = -1600.0; // 1600 BCE

    // Case 1: Middle Minoan sherd dated to 1750 BCE sealed below tephra (Consistent)
    auto res_valid = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon(
        "Thera_Tephra", thera_taq_bce, "Sherd_MM_IA", -1750.0, true
    );
    assert(!res_valid.is_breach);
    assert(res_valid.conflict_mass == 0.0);
    assert(res_valid.tension < 0.10);

    // Case 2: Mycenaean LH IIIA2 sherd dated to 1400 BCE found under sealed tephra (Hard Breach!)
    auto res_breach = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon(
        "Thera_Tephra", thera_taq_bce, "Sherd_LH_IIIA2", -1400.0, true
    );
    assert(res_breach.is_breach);
    assert(res_breach.breach_years == 200.0);
    assert(res_breach.conflict_mass >= 0.80);
    assert(res_breach.tension >= 0.70);

    auto anom = TerminusAnteQuemValidator::make_taq_anomaly_node(res_breach);
    assert(anom.compute_tension() >= 0.70);
    assert(anom.state == MemoryNodeState::INCUBATING_ANOMALY);

    std::cout << "  Passed: 1750 BCE sherd correctly validated (T=" << res_valid.tension
              << "); 1400 BCE sherd flagged as hard TAQ breach (gap=200y, ConfMass="
              << res_breach.conflict_mass << ", T=" << res_breach.tension << ")." << std::endl;
}

// =============================================================================
// TEST 5: Destruction Horizon TAQ Breach (Vesuvius 79 CE Ash)
// =============================================================================
void test_vesuvius_destruction_taq_breach() {
    std::cout << "[Test 5: Destruction Horizon TAQ Breach (Vesuvius 79 CE)]" << std::endl;

    double vesuvius_taq_ce = 79.0; // 79 CE

    // Case 1: Augustan coin minted 10 CE under ash (Stratigraphically consistent)
    auto res_valid = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon(
        "Vesuvius_Ash", vesuvius_taq_ce, "Coin_Augustus_10CE", 10.0, true
    );
    assert(!res_valid.is_breach);
    assert(res_valid.tension < 0.10);

    // Case 2: Severan coin minted 210 CE under intact sealed ash (Impossible TAQ breach!)
    auto res_breach = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon(
        "Vesuvius_Ash", vesuvius_taq_ce, "Coin_Severus_210CE", 210.0, true
    );
    assert(res_breach.is_breach);
    assert(res_breach.breach_years == 131.0);
    assert(res_breach.conflict_mass >= 0.80);
    assert(res_breach.tension >= 0.70);

    std::cout << "  Passed: Augustan coin accepted; Severan coin (210 CE under 79 CE ash) flagged as hard TAQ breach (gap=131y)." << std::endl;
}

// =============================================================================
// TEST 6: Unsealed Context Permeability (No False Hard Alarm)
// =============================================================================
void test_unsealed_context_permeability() {
    std::cout << "[Test 6: Unsealed / Disturbed Context Permeability]" << std::endl;

    // Disturbed plowzone with young artifact above older floor
    auto res = TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon(
        "Plowzone_Surface", -500.0, "Intrusive_Nail", 1850.0, false // unsealed
    );
    assert(!res.is_breach);
    assert(res.conflict_mass == 0.0);
    assert(res.tension < 0.10);

    std::cout << "  Passed: Unsealed permeable context yielded 0 false alarms." << std::endl;
}

// =============================================================================
// TEST 7: Memory Consolidation End-to-End Integration
// =============================================================================
void test_memory_consolidation_integration() {
    std::cout << "[Test 7: Memory Consolidation Integration (Cycles + TAQ Breaches)]" << std::endl;

    MemoryConsolidationEngine engine(5000, 0.70, 0.45);

    // 1. Ingest 2 Harris Matrix cycles
    DirectedStratigraphicGraph g;
    g.add_temporal_edge("LoopA_1", "LoopA_2");
    g.add_temporal_edge("LoopA_2", "LoopA_3");
    g.add_temporal_edge("LoopA_3", "LoopA_1");

    g.add_temporal_edge("LoopB_1", "LoopB_2");
    g.add_temporal_edge("LoopB_2", "LoopB_1");

    auto cycles = g.detect_all_cycles();
    assert(cycles.size() == 2);
    for (const auto& c : cycles) {
        engine.add_node(DirectedStratigraphicGraph::make_cycle_anomaly_node(c));
    }

    // 2. Ingest 3 TAQ breaches
    std::vector<TaqEvaluationResult> breaches = {
        TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("Horizon_1", -1600.0, "Find_X", -1350.0, true),
        TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("Horizon_2", 79.0, "Find_Y", 250.0, true),
        TerminusAnteQuemValidator::evaluate_find_under_sealed_horizon("Horizon_3", -1200.0, "Find_Z", -900.0, true)
    };
    for (const auto& b : breaches) {
        assert(b.is_breach);
        engine.add_node(TerminusAnteQuemValidator::make_taq_anomaly_node(b));
    }

    // 3. Ingest 500 routine non-conflicting stratigraphic finds (S ~ 0.04, tension < 0.10)
    for (int i = 0; i < 50; ++i) {
        std::vector<std::string> leaves;
        for (int j = 0; j < 10; ++j) {
            std::string id = "ROUTINE_STRAT_" + std::to_string(i) + "_" + std::to_string(j);
            ConsolidationNode n;
            n.id = id;
            n.label = "Trench " + std::to_string(i);
            n.belief = 0.90;
            n.surprisal_s = 0.04;
            n.max_explanatory_phi = 0.95;
            n.parent_warrant_id = "W_TRENCH_" + std::to_string(i);

            assert(n.compute_tension() < 0.10); // Trap A1 check
            engine.add_node(n);
            leaves.push_back(id);
        }
        engine.compress_explained_leaves("W_TRENCH_" + std::to_string(i), leaves);
    }

    // 4. Assertions
    int active_working = 0;
    for (const auto& kv : engine.nodes()) {
        if (kv.second.state == MemoryNodeState::ACTIVE_WORKING) active_working++;
    }
    double compression_pct = 100.0 * (1.0 - static_cast<double>(active_working + engine.super_nodes().size()) / engine.nodes().size());
    size_t retained_anom = engine.incubation_buffer().size();

    assert(retained_anom == 5); // Exactly 2 cycles + 3 TAQ breaches
    assert(engine.overflow_drops() == 0); // Guardrail 1 check
    assert(compression_pct > 85.0);

    // Latency check with volatile sink
    auto start_t = std::chrono::high_resolution_clock::now();
    volatile double sink = 0.0;
    for (const auto& kv : engine.nodes()) sink += kv.second.compute_tension();
    double latency_ms = std::chrono::duration<double, std::milli>(std::chrono::high_resolution_clock::now() - start_t).count();

    std::cout << "  Passed: Active memory compressed by " << std::fixed << std::setprecision(2) << compression_pct
              << "% | 5/5 anomalies locked in M_incub | 0 overflow drops | 0 mundane leaks | Latency: "
              << latency_ms << " ms" << std::endl;
}

int main() {
    std::cout << "============================================================" << std::endl;
    std::cout << "  STRUCTURAL CONTRADICTION SUITE: CYCLES & TAQ BOUNDS       " << std::endl;
    std::cout << "============================================================" << std::endl;

    test_harris_3_cycle_paradox();
    test_complex_graph_with_injected_loop();
    test_2_cycle_contradiction();
    test_thera_volcanic_taq_breach();
    test_vesuvius_destruction_taq_breach();
    test_unsealed_context_permeability();
    test_memory_consolidation_integration();

    std::cout << "\n============================================================" << std::endl;
    std::cout << "  ALL 7 STRUCTURAL CONTRADICTION TESTS PASSED (100% SUCCESS)!" << std::endl;
    std::cout << "============================================================" << std::endl;
    return 0;
}
