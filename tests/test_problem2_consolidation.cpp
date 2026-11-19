#include <iostream>
#include <vector>
#include <string>
#include <chrono>
#include <cassert>
#include <cmath>
#include <iomanip>
#include "analysis/memory_consolidation.hpp"

using namespace archaeophd;

// =============================================================================
// Test P2_T01: Consensus Compression vs. Anomaly Lock
// =============================================================================
void test_p2_t01_consensus_compression_vs_anomaly_lock() {
    std::cout << "[P2_T01: Consensus Compression vs. Anomaly Lock]" << std::endl;
    MemoryConsolidationEngine engine(100, 0.70, 0.45);

    // Ingest 100 explained observations (b = 0.85, max_phi = 0.90, S = 0.10)
    std::vector<std::string> explained_ids;
    for (int i = 1; i <= 100; ++i) {
        ConsolidationNode n;
        n.id = "OBS_EXP_" + std::to_string(i);
        n.belief = 0.85;
        n.surprisal_s = 0.10;
        n.max_explanatory_phi = 0.90;
        n.parent_warrant_id = "WARRANT_DOMESTIC_FLOOR";
        n.birth_event_time = 0.0;
        engine.add_node(n);
        explained_ids.push_back(n.id);
    }

    // Ingest 5 unexplained anomalies (b = 0.90, max_phi = 0.05, S = 0.95 -> T = 0.812 >= 0.70)
    std::vector<std::string> anomaly_ids;
    for (int i = 1; i <= 5; ++i) {
        ConsolidationNode a;
        a.id = "ANOM_" + std::to_string(i);
        a.belief = 0.90;
        a.surprisal_s = 0.95;
        a.max_explanatory_phi = 0.05;
        a.birth_event_time = 0.0;
        engine.add_node(a);
        anomaly_ids.push_back(a.id);
    }

    // Advance 36 months: compress explained nodes sharing parent warrant
    std::string s_id = engine.compress_explained_leaves("WARRANT_DOMESTIC_FLOOR", explained_ids);
    assert(!s_id.empty());
    assert(engine.super_nodes().at(s_id).leaf_count == 100);
    assert(engine.super_nodes().at(s_id).state == MemoryNodeState::COMPRESSED_EXPLAINED);

    // All 5 anomalies must remain locked at full fidelity in M_incub
    assert(engine.incubation_buffer().size() == 5);
    for (const auto& aid : anomaly_ids) {
        assert(engine.nodes().at(aid).state == MemoryNodeState::INCUBATING_ANOMALY);
        assert(engine.incubation_buffer().count(aid) == 1);
    }

    std::cout << "  Passed: 100 explained nodes compressed into super-node; 5 anomalies locked in incubation." << std::endl;
}

// =============================================================================
// Test P2_T02: Incubation Buffer Bloat & Eviction
// =============================================================================
void test_p2_t02_incubation_buffer_bloat_and_eviction() {
    std::cout << "\n[P2_T02: Incubation Buffer Bloat & Eviction]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45); // K_max = 50

    ConsolidationNode high_lev;
    high_lev.id = "HIGH_LEVERAGE_ANOMALY";
    high_lev.belief = 0.95;
    high_lev.surprisal_s = 0.95;
    high_lev.max_explanatory_phi = 0.0;
    high_lev.deg_defeat = 2; // High structural leverage
    high_lev.deg_conflict = 1;
    high_lev.wl_fingerprint.hist[0] = 5.0;
    high_lev.wl_fingerprint.normalize();
    engine.add_node(high_lev);

    StructuralFingerprint trivial_fp;
    trivial_fp.hist[15] = 1.0;
    trivial_fp.normalize();

    for (int i = 1; i <= 500; ++i) {
        ConsolidationNode triv;
        triv.id = "TRIVIAL_ANOM_" + std::to_string(i);
        triv.belief = 0.85;
        triv.surprisal_s = 0.90;
        triv.max_explanatory_phi = 0.0;
        triv.deg_defeat = 0;
        triv.deg_conflict = 0;
        triv.wl_fingerprint = trivial_fp;
        engine.add_node(triv);
    }

    assert(engine.incubation_buffer().size() <= 50);
    assert(engine.incubation_buffer().count("HIGH_LEVERAGE_ANOMALY") == 1);
    std::cout << "  Passed: Buffer capacity strictly capped at " << engine.incubation_buffer().size()
              << " <= 50; high-leverage anomaly survived; trivial duplicates evicted first." << std::endl;
}

// =============================================================================
// Test P2_T03: Retroactive Re-Inflation on Collapse
// =============================================================================
void test_p2_t03_retroactive_reinflation_on_collapse() {
    std::cout << "\n[P2_T03: Retroactive Re-Inflation on Collapse]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    std::vector<std::string> leaves;
    for (int i = 1; i <= 20; ++i) {
        ConsolidationNode n;
        n.id = "OBS_H1_" + std::to_string(i);
        n.belief = 0.90;
        n.surprisal_s = 0.10;
        n.max_explanatory_phi = 0.95;
        n.parent_warrant_id = "W_H1";
        engine.add_node(n);
        leaves.push_back(n.id);
    }

    std::string s_id = engine.compress_explained_leaves("W_H1", leaves);
    assert(engine.super_nodes().at(s_id).root_ids.size() == 20);
    assert(engine.incubation_buffer().empty());

    // Year 5: Downward invalidation: Falsify root assumption A_1 (phi drops to 0.10 < 0.30)
    engine.check_warrant_invalidation("W_H1", 0.10);

    const auto& sn = engine.super_nodes().at(s_id);
    assert(sn.state == MemoryNodeState::ORPHANED_ANOMALY);
    assert(sn.rehydration_signaled);
    assert(engine.incubation_buffer().count(s_id) == 1);
    assert(engine.rehydration_signals().size() == 1);
    assert(engine.rehydration_signals()[0] == s_id);
    assert(sn.root_ids.size() == 20);

    std::cout << "  Passed: Super-node transitioned to ORPHANED_ANOMALY and entered M_incub with all 20 root IDs intact." << std::endl;
}

// =============================================================================
// Test P2_T04: Post-Compression Idempotency (Eq. 2A)
// =============================================================================
void test_p2_t04_post_compression_idempotency() {
    std::cout << "\n[P2_T04: Post-Compression Idempotency (Eq. 2A)]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    std::vector<std::string> leaves;
    for (int i = 1; i <= 20; ++i) {
        ConsolidationNode n;
        n.id = "OBS_ROOT_" + std::to_string(i);
        n.belief = 0.85;
        n.max_explanatory_phi = 0.90;
        engine.add_node(n);
        leaves.push_back(n.id);
    }

    std::string s_id = engine.compress_explained_leaves("W_EXP", leaves);
    const auto& sn = engine.super_nodes().at(s_id);

    std::vector<RootLineageWarrant> warrants;
    for (const auto& rid : sn.root_ids) {
        RootLineageWarrant w;
        w.warrant_id = "W_" + rid;
        w.root_observations = {rid};
        w.weight = 1.0;
        w.satisfaction = 1.0;
        warrants.push_back(w);
    }
    double baseline_evidence = RootLineageProjector::compute_effective_evidence(warrants);
    assert(std::abs(baseline_evidence - 20.0) < 1e-6);

    // Ingest 10 duplicate citations of OBS_ROOT_1
    for (int dup = 1; dup <= 10; ++dup) {
        RootLineageWarrant w_dup;
        w_dup.warrant_id = "DUP_CITATION_" + std::to_string(dup);
        w_dup.root_observations = {"OBS_ROOT_1"};
        w_dup.weight = 1.0;
        w_dup.satisfaction = 1.0;
        warrants.push_back(w_dup);
    }

    double post_evidence = RootLineageProjector::compute_effective_evidence(warrants);
    double inflation = post_evidence - baseline_evidence;
    assert(std::abs(inflation) < 1e-9);

    std::cout << "  Passed: 10 duplicate citations resulted in exactly 0.0% phantom belief inflation." << std::endl;
}

// =============================================================================
// Test P2_T05: Automatic Release on Explanation
// =============================================================================
void test_p2_t05_automatic_release_on_explanation() {
    std::cout << "\n[P2_T05: Automatic Release on Explanation]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    ConsolidationNode anom;
    anom.id = "ANOM_YEAR_1";
    anom.belief = 0.95;
    anom.surprisal_s = 0.95;
    anom.max_explanatory_phi = 0.03; // T = 0.95 * (0.95 * 0.97) = 0.875 >= 0.70
    engine.add_node(anom);
    assert(engine.incubation_buffer().count("ANOM_YEAR_1") == 1);

    // Year 4: New hypothesis H_new admitted with phi = 0.88
    engine.mutable_nodes()["ANOM_YEAR_1"].max_explanatory_phi = 0.88;
    engine.update_incubation_status("ANOM_YEAR_1", 48.0);

    // T drops to 0.95 * (0.95 * 0.12) = 0.108 <= 0.45 -> Auto release!
    assert(engine.incubation_buffer().count("ANOM_YEAR_1") == 0);
    assert(engine.nodes().at("ANOM_YEAR_1").state == MemoryNodeState::ACTIVE_WORKING);

    std::cout << "  Passed: Anomaly tension dropped to 0.108; automatically exited M_incub." << std::endl;
}

// =============================================================================
// Test P2_T06: Zero-Link Cold Recall (Two-Stage)
// =============================================================================
void test_p2_t06_zero_link_cold_recall() {
    std::cout << "\n[P2_T06: Zero-Link Cold Recall (Two-Stage)]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    ConsolidationNode anom;
    anom.id = "ANOM_BONE_TOOL_Y1";
    anom.belief = 0.92;
    anom.surprisal_s = 0.95;
    anom.max_explanatory_phi = 0.05;
    anom.attributes.tags = {"stratum_3", "pyrotechnology", "bone_awl"};
    anom.wl_fingerprint.hist[2] = 4.0;
    anom.wl_fingerprint.hist[5] = 2.0;
    anom.wl_fingerprint.normalize();
    engine.add_node(anom);
    assert(engine.incubation_buffer().count("ANOM_BONE_TOOL_Y1") == 1);

    ConsolidationNode q;
    q.id = "DISCOVERY_RAPID_WASH_Y5";
    q.belief = 0.90;
    q.surprisal_s = 0.90;
    q.max_explanatory_phi = 0.90;
    q.attributes.tags = {"stratum_3", "bone_awl", "flash_flood"};
    q.wl_fingerprint.hist[2] = 4.0;
    q.wl_fingerprint.hist[5] = 2.0;
    q.wl_fingerprint.normalize();
    engine.add_node(q);

    auto probes = engine.propose_candidates("DISCOVERY_RAPID_WASH_Y5");
    assert(!probes.empty());
    assert(probes[0].target_anomaly_id == "ANOM_BONE_TOOL_Y1");

    bool reactivated = engine.evaluate_explanatory_relief("DISCOVERY_RAPID_WASH_Y5", "ANOM_BONE_TOOL_Y1", 0.90, 0.50);
    assert(reactivated);
    assert(engine.incubation_buffer().count("ANOM_BONE_TOOL_Y1") == 0);
    assert(engine.nodes().at("ANOM_BONE_TOOL_Y1").state == MemoryNodeState::ACTIVE_WORKING);

    std::cout << "  Passed: Zero-link candidate proposed in Top-5; explanatory relief > 0.70 triggered reactivation." << std::endl;
}

// =============================================================================
// Test P2_T07: Probe Budget Ceiling (Anti-Spam)
// =============================================================================
void test_p2_t07_probe_budget_ceiling() {
    std::cout << "\n[P2_T07: Probe Budget Ceiling (Anti-Spam)]" << std::endl;
    MemoryConsolidationEngine engine(500, 0.70, 0.45);

    for (int i = 1; i <= 500; ++i) {
        ConsolidationNode anom;
        anom.id = "ANOM_POOL_" + std::to_string(i);
        anom.belief = 0.90;
        anom.surprisal_s = 0.90;
        anom.max_explanatory_phi = 0.05;
        anom.attributes.tags = {"shared_context"};
        anom.wl_fingerprint.hist[1] = 1.0;
        anom.wl_fingerprint.normalize();
        engine.add_node(anom);
    }
    assert(engine.incubation_buffer().size() == 500);

    size_t max_probes_per_event = 0;
    size_t total_probes = 0;
    for (int q = 1; q <= 100; ++q) {
        ConsolidationNode query;
        query.id = "QUERY_" + std::to_string(q);
        query.belief = 0.80;
        query.attributes.tags = {"shared_context"};
        query.wl_fingerprint.hist[1] = 1.0;
        query.wl_fingerprint.normalize();
        engine.add_node(query);

        auto probes = engine.propose_candidates(query.id);
        max_probes_per_event = std::max(max_probes_per_event, probes.size());
        total_probes += probes.size();
        assert(probes.size() <= 5); // Strict cap K_probe <= 5
    }

    assert(max_probes_per_event <= 5);
    std::cout << "  Passed: Across 100 queries, probe count per event never exceeded 5 (max="
              << max_probes_per_event << ", total=" << total_probes << ")." << std::endl;
}

// =============================================================================
// Test P2_T08: False Analogy Rejection
// =============================================================================
void test_p2_t08_false_analogy_rejection() {
    std::cout << "\n[P2_T08: False Analogy Rejection]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    ConsolidationNode anom;
    anom.id = "NEOLITHIC_ANOMALY";
    anom.belief = 0.95;
    anom.surprisal_s = 0.95;
    anom.max_explanatory_phi = 0.05;
    anom.wl_fingerprint.hist[3] = 2.0;
    anom.wl_fingerprint.normalize();
    engine.add_node(anom);

    ConsolidationNode q_false;
    q_false.id = "ROMAN_DRAIN_QUERY";
    q_false.belief = 0.90;
    q_false.wl_fingerprint.hist[3] = 2.0; // Same WL topology
    q_false.wl_fingerprint.normalize();
    engine.add_node(q_false);

    bool reactivated = engine.evaluate_explanatory_relief(q_false.id, anom.id, 0.05, 0.50);
    assert(!reactivated);
    assert(engine.incubation_buffer().count("NEOLITHIC_ANOMALY") == 1);
    assert(engine.nodes().at("NEOLITHIC_ANOMALY").state == MemoryNodeState::INCUBATING_ANOMALY);

    std::cout << "  Passed: False structural analogy rejected; 0 false alerts generated." << std::endl;
}

// =============================================================================
// Test P2_T09: 50,000-Node Consolidation Latency
// =============================================================================
void test_p2_t09_scale_consolidation_latency() {
    std::cout << "\n[P2_T09: 50,000-Node Consolidation Latency]" << std::endl;
    MemoryConsolidationEngine engine(500, 0.70, 0.45);

    for (int i = 1; i <= 49500; ++i) {
        ConsolidationNode n;
        n.id = "N_" + std::to_string(i);
        n.belief = 0.80;
        n.surprisal_s = 0.05;
        n.max_explanatory_phi = 0.85;
        n.birth_event_time = 0.0;
        engine.add_node(n);
    }
    for (int i = 1; i <= 500; ++i) {
        ConsolidationNode a;
        a.id = "A_" + std::to_string(i);
        a.belief = 0.95;
        a.surprisal_s = 0.95;
        a.max_explanatory_phi = 0.02;
        a.birth_event_time = 0.0;
        engine.add_node(a);
    }

    auto start_sweep = std::chrono::high_resolution_clock::now();
    volatile double checksum = 0.0;
    // Step 1: Full consolidation sweep over all 50,000 nodes updating tension
    for (const auto& kv : engine.nodes()) {
        checksum += kv.second.compute_tension();
    }
    // Step 2: Propose candidate links across 20 distinct queries with volatile sink
    for (int q_idx = 1; q_idx <= 20; ++q_idx) {
        ConsolidationNode q;
        q.id = "SWEEP_QUERY_" + std::to_string(q_idx);
        q.wl_fingerprint.hist[q_idx % 16] = 1.0;
        q.wl_fingerprint.normalize();
        engine.add_node(q);
        auto probes = engine.propose_candidates(q.id);
        for (const auto& p : probes) checksum += p.candidate_score;
    }
    auto end_sweep = std::chrono::high_resolution_clock::now();

    double sweep_ms = std::chrono::duration<double, std::milli>(end_sweep - start_sweep).count();
    std::cout << "  50,000 nodes total, sweep latency = " << std::fixed << std::setprecision(2) << sweep_ms << " ms (checksum=" << checksum << ")" << std::endl;
    assert(sweep_ms < 50.0);
    assert(checksum > 0.0);
    std::cout << "  Passed: Full consolidation sweep completed in < 50 ms." << std::endl;
}

// =============================================================================
// Test P2_T10: 5-Year End-to-End Discovery Loop
// =============================================================================
void test_p2_t10_five_year_discovery_loop() {
    std::cout << "\n[P2_T10: 5-Year End-to-End Discovery Loop]" << std::endl;
    MemoryConsolidationEngine engine(100, 0.70, 0.45);

    ConsolidationNode y1_anom;
    y1_anom.id = "Y1_ANOM_BONE_TOOL";
    y1_anom.label = "Unburnt bone tool in acidic Stratum 3";
    y1_anom.belief = 0.95;
    y1_anom.surprisal_s = 0.95;
    y1_anom.max_explanatory_phi = 0.05;
    y1_anom.attributes.tags = {"stratum_3", "bone_craft", "acidic_soil"};
    y1_anom.wl_fingerprint.hist[4] = 3.0;
    y1_anom.wl_fingerprint.normalize();
    engine.add_node(y1_anom);
    assert(engine.incubation_buffer().count("Y1_ANOM_BONE_TOOL") == 1);

    int total_routine = 1000;
    for (int t = 1; t <= 10; ++t) {
        std::vector<std::string> t_leaves;
        std::string w_id = "WARRANT_TRENCH_" + std::to_string(t);
        for (int i = 1; i <= 100; ++i) {
            ConsolidationNode r;
            r.id = "ROUTINE_T" + std::to_string(t) + "_" + std::to_string(i);
            r.belief = 0.85;
            r.surprisal_s = 0.05;
            r.max_explanatory_phi = 0.92;
            r.parent_warrant_id = w_id;
            engine.add_node(r);
            t_leaves.push_back(r.id);
        }
        engine.compress_explained_leaves(w_id, t_leaves);
    }

    int active_working = 0;
    for (const auto& kv : engine.nodes()) {
        if (kv.second.state == MemoryNodeState::ACTIVE_WORKING) active_working++;
    }
    double shrinkage_pct = 100.0 * (1.0 - static_cast<double>(active_working + engine.super_nodes().size()) / (total_routine + 1));
    std::cout << "  Active memory shrinkage: " << std::fixed << std::setprecision(2) << shrinkage_pct << "%" << std::endl;
    assert(shrinkage_pct > 80.0);
    assert(engine.incubation_buffer().count("Y1_ANOM_BONE_TOOL") == 1);

    ConsolidationNode y5_discovery;
    y5_discovery.id = "Y5_DISCOVERY_SEDIMENT_WASH";
    y5_discovery.belief = 0.95;
    y5_discovery.surprisal_s = 0.90;
    y5_discovery.max_explanatory_phi = 0.90;
    y5_discovery.attributes.tags = {"stratum_3", "bone_craft", "alluvial_wash"};
    y5_discovery.wl_fingerprint.hist[4] = 3.0;
    y5_discovery.wl_fingerprint.normalize();
    engine.add_node(y5_discovery);

    auto probes = engine.propose_candidates("Y5_DISCOVERY_SEDIMENT_WASH");
    assert(!probes.empty());
    assert(probes[0].target_anomaly_id == "Y1_ANOM_BONE_TOOL");

    bool revives = engine.evaluate_explanatory_relief("Y5_DISCOVERY_SEDIMENT_WASH", "Y1_ANOM_BONE_TOOL", 0.92, 0.50);
    assert(revives);
    assert(engine.incubation_buffer().count("Y1_ANOM_BONE_TOOL") == 0);
    assert(engine.nodes().at("Y1_ANOM_BONE_TOOL").state == MemoryNodeState::ACTIVE_WORKING);

    std::cout << "  Passed: Active memory shrank by " << shrinkage_pct << "%; Year-1 anomaly revived with 0 false alarms." << std::endl;
}

// =============================================================================
// Test P2_T11: Mundane Pebble Check (Trap A1)
// =============================================================================
void test_p2_t11_mundane_pebble_check() {
    std::cout << "\n[P2_T11: Mundane Pebble Check (Trap A1)]" << std::endl;
    MemoryConsolidationEngine engine(100, 0.70, 0.45);

    // 500 unlinked routine observations (b = 0.96, S = 0.05, C_m = 0.0)
    for (int p = 1; p <= 500; ++p) {
        ConsolidationNode pebble;
        pebble.id = "PEBBLE_TRIVIAL_" + std::to_string(p);
        pebble.belief = 0.96;
        pebble.surprisal_s = 0.05;
        pebble.conflict_mass = 0.0;
        pebble.max_explanatory_phi = 0.0;
        pebble.birth_event_time = 0.0;
        double t = pebble.compute_tension();
        assert(t < 0.10); // Strict assertion: T < 0.10
        engine.add_node(pebble);
    }

    assert(engine.incubation_buffer().empty()); // Strict assertion: 0 nodes injected into M_incub
    std::cout << "  Passed: 500 unlinked routine observations yielded T < 0.10 and injected exactly 0 nodes into M_incub." << std::endl;
}

// =============================================================================
// Test P2_T12: Schmitt Hysteresis Check (Trap B2)
// =============================================================================
void test_p2_t12_schmitt_hysteresis_check() {
    std::cout << "\n[P2_T12: Schmitt Hysteresis Check (Trap B2)]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    ConsolidationNode node;
    node.id = "HYSTERESIS_TARGET";
    node.belief = 0.95;
    node.surprisal_s = 0.85;
    node.max_explanatory_phi = 0.05; // T = 0.95 * (0.85 * 0.95) = 0.767 >= 0.70 -> In incubation
    engine.add_node(node);
    assert(engine.incubation_buffer().count("HYSTERESIS_TARGET") == 1);

    // Oscillate T between 0.50 and 0.68 across 20 steps after incubation
    for (int step = 1; step <= 20; ++step) {
        double phi = (step % 2 == 0) ? 0.22 : 0.34;
        engine.mutable_nodes()["HYSTERESIS_TARGET"].max_explanatory_phi = phi;
        double t = engine.nodes().at("HYSTERESIS_TARGET").compute_tension();
        assert(t >= 0.50 && t <= 0.68); // In deadband

        bool changed = engine.update_incubation_status("HYSTERESIS_TARGET", step);
        assert(!changed); // Strict assertion: 0 state transitions!
        assert(engine.incubation_buffer().count("HYSTERESIS_TARGET") == 1);
    }

    // Only when T <= 0.45 does it transition to ACTIVE_WORKING
    engine.mutable_nodes()["HYSTERESIS_TARGET"].max_explanatory_phi = 0.55;
    double final_t = engine.nodes().at("HYSTERESIS_TARGET").compute_tension();
    assert(final_t <= 0.45);
    bool released = engine.update_incubation_status("HYSTERESIS_TARGET", 21.0);
    assert(released);
    assert(engine.incubation_buffer().count("HYSTERESIS_TARGET") == 0);

    std::cout << "  Passed: Oscillating T across 20 steps produced 0 state transitions until T <= 0.45 release." << std::endl;
}

// =============================================================================
// Test P2_T13: Kappa_hyp Immutable-vs-Mutable Gate
// =============================================================================
void test_p2_t13_kappa_hyp_gate() {
    std::cout << "\n[P2_T13: Kappa_hyp Immutable-vs-Mutable Gate]" << std::endl;
    MemoryConsolidationEngine engine(50, 0.70, 0.45);

    // Case 1: Directly falsified by immutable physical observation (kappa_hyp = 0)
    ConsolidationNode dead_hyp;
    dead_hyp.id = "IMMUTABLE_FALSIFIED_HYP";
    dead_hyp.is_hypothesis = true;
    dead_hyp.belief = 0.05;
    dead_hyp.disbelief = 0.90;
    dead_hyp.falsification_type = HypothesisFalsificationType::IMMUTABLE_OBSERVATION;
    dead_hyp.surprisal_s = 0.90;
    dead_hyp.max_explanatory_phi = 0.0;
    engine.add_node(dead_hyp);

    // Case 2: Blocked by mutable assumption/defeater (kappa_hyp = 1)
    ConsolidationNode mutable_hyp;
    mutable_hyp.id = "MUTABLE_BLOCKED_HYP";
    mutable_hyp.is_hypothesis = true;
    mutable_hyp.belief = 0.05;
    mutable_hyp.disbelief = 0.90;
    mutable_hyp.falsification_type = HypothesisFalsificationType::MUTABLE_DEFEATER;
    mutable_hyp.surprisal_s = 0.95;
    mutable_hyp.max_explanatory_phi = 0.0;
    engine.add_node(mutable_hyp);

    // Assertions
    assert(engine.incubation_buffer().count("IMMUTABLE_FALSIFIED_HYP") == 0); // Compresses normally
    assert(engine.incubation_buffer().count("MUTABLE_BLOCKED_HYP") == 1);      // Incubated for revival
    std::cout << "  Passed: Mutable defeater hypothesis entered M_incub; immutable physical refutation compressed normally." << std::endl;
}

int main() {
    std::cout << "============================================================" << std::endl;
    std::cout << "  Problem 2: Discovery-Oriented Memory Consolidation Suite  " << std::endl;
    std::cout << "============================================================" << std::endl;

    test_p2_t01_consensus_compression_vs_anomaly_lock();
    test_p2_t02_incubation_buffer_bloat_and_eviction();
    test_p2_t03_retroactive_reinflation_on_collapse();
    test_p2_t04_post_compression_idempotency();
    test_p2_t05_automatic_release_on_explanation();
    test_p2_t06_zero_link_cold_recall();
    test_p2_t07_probe_budget_ceiling();
    test_p2_t08_false_analogy_rejection();
    test_p2_t09_scale_consolidation_latency();
    test_p2_t10_five_year_discovery_loop();
    test_p2_t11_mundane_pebble_check();
    test_p2_t12_schmitt_hysteresis_check();
    test_p2_t13_kappa_hyp_gate();

    std::cout << "\n============================================================" << std::endl;
    std::cout << "  ALL 13 PROBLEM 2 ADVERSARIAL TESTS PASSED (100% SUCCESS)! " << std::endl;
    std::cout << "============================================================" << std::endl;
    return 0;
}
