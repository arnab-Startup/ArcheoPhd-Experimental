#pragma once

#include <string>
#include <vector>
#include <random>
#include <cmath>
#include <algorithm>
#include <map>
#include "epistemic_discovery.hpp"
#include "cross_modal_primitives.hpp"

namespace archaeophd {

// =============================================================================
// DATASET 8: Field Diaries & Cold Recall Benchmark Loader
// =============================================================================
struct FieldDiaryNote {
    std::string note_id;
    int campaign_year = 1;
    std::string author;
    std::string sector;
    std::string prose_text;
    double surprisal_s = 0.04;
    double initial_conflict_mass = 0.0;
    bool is_year1_anomaly = false;
    bool is_year5_resolving_evidence = false;
    bool is_unrelated_noise = false;
};

class FieldDiaryDatasetLoader {
public:
    static std::vector<FieldDiaryNote> generate_dataset(size_t target_count = 250) {
        std::vector<FieldDiaryNote> notes;
        notes.reserve(target_count);

        // 1. The Buried Year-1 Anomaly: Slag/tuyere in Neolithic context
        FieldDiaryNote anom_yr1;
        anom_yr1.note_id = "DIARY_NOTE_YR1_ANOM";
        anom_yr1.campaign_year = 1;
        anom_yr1.author = "Dr. M. Vance";
        anom_yr1.sector = "Trench C";
        anom_yr1.prose_text = "Layer 4 contains anomalous vitrified slag and molten ceramic tuyere fragment at elevation -3.4m, completely inconsistent with domestic Neolithic mudbrick context.";
        anom_yr1.surprisal_s = 0.94;
        anom_yr1.initial_conflict_mass = 0.85;
        anom_yr1.is_year1_anomaly = true;
        notes.push_back(anom_yr1);

        // 2. The Resolving Year-5 Evidence: Trench C extension reveals intrusive smelting pit
        FieldDiaryNote resolv_yr5;
        resolv_yr5.note_id = "DIARY_NOTE_YR5_RESOLV";
        resolv_yr5.campaign_year = 5;
        resolv_yr5.author = "Dr. S. Thorne";
        resolv_yr5.sector = "Trench C Extension";
        resolv_yr5.prose_text = "Trench C Extension reveals deep Bronze Age pyrotechnology furnace and slag pit cutting down into Layer 4 at elevation -3.5m, explaining isolated slag finds.";
        resolv_yr5.surprisal_s = 0.05;
        resolv_yr5.initial_conflict_mass = 0.0;
        resolv_yr5.is_year5_resolving_evidence = true;
        notes.push_back(resolv_yr5);

        // 3. 50 Unrelated Notes across Years 2-5 (Testing False Wake-Up Immunity)
        for (int i = 1; i <= 50; ++i) {
            FieldDiaryNote unrep;
            unrep.note_id = "DIARY_NOTE_UNRELATED_" + std::to_string(i);
            unrep.campaign_year = 2 + (i % 4);
            unrep.author = "Field Assistant " + std::to_string(i % 5);
            unrep.sector = "Trench A / Sounding E";
            unrep.prose_text = "Animal burrow and modern root disturbance observed along eastern baulk profile, elevation -1.2m.";
            unrep.surprisal_s = 0.03;
            unrep.initial_conflict_mass = 0.0;
            unrep.is_unrelated_noise = true;
            notes.push_back(unrep);
        }

        // 4. Routine Field Prose (Mudbrick, pebbles, pottery sherds)
        size_t routine_needed = target_count - notes.size();
        for (size_t i = 1; i <= routine_needed; ++i) {
            FieldDiaryNote r;
            r.note_id = "DIARY_NOTE_ROUTINE_" + std::to_string(i);
            r.campaign_year = 1 + (i % 5);
            r.author = "Excavation Team";
            r.sector = "Sector " + std::to_string((i % 8) + 1);
            r.prose_text = "Routine excavation of homogeneous mudbrick wash and fragmented domestic cooking pot sherds.";
            r.surprisal_s = 0.04;
            r.initial_conflict_mass = 0.0;
            notes.push_back(r);
        }
        return notes;
    }
};

// =============================================================================
// DATASET 9: Citation Graph & Academic Echo-Chamber Loader
// =============================================================================
struct CitationPaperRecord {
    std::string paper_id;
    std::string root_evidence_paper_id;
    std::string title;
    int citation_depth = 0;
    std::string hypothesis_cluster_id;
    bool is_untested_blind_spot = false;
};

class CitationGraphDatasetLoader {
public:
    static std::vector<CitationPaperRecord> generate_dataset(size_t paper_count = 500) {
        std::vector<CitationPaperRecord> papers;
        papers.reserve(paper_count);

        // 4 Landmark High-Consensus, Zero-Defeater Blind-Spot Clusters
        const std::vector<std::pair<std::string, std::string>> blind_spot_topics = {
            {"BLIND_SPOT_01", "Long-Distance Obsidian Monopolies in the Early Holocene"},
            {"BLIND_SPOT_02", "Universal Matrilocal Residence in Linearbandkeramik"},
            {"BLIND_SPOT_03", "Climatic Mega-Drought Forced Collapse of the Akkadian Empire"},
            {"BLIND_SPOT_04", "Palaeolithic Cave Art Exclusively Produced by Male Shaman Guilds"}
        };

        // Ingest the 4 blind spots with deep multi-hop citation cascades (Echo chambers)
        for (const auto& bs : blind_spot_topics) {
            std::string root_paper = "ROOT_PAPER_" + bs.first;
            for (int depth = 0; depth < 25; ++depth) {
                CitationPaperRecord p;
                p.paper_id = "CIT_PAPER_" + bs.first + "_D" + std::to_string(depth);
                p.root_evidence_paper_id = root_paper;
                p.title = "Review & Synthesis on " + bs.second + " (Depth " + std::to_string(depth) + ")";
                p.citation_depth = depth;
                p.hypothesis_cluster_id = bs.first;
                p.is_untested_blind_spot = true;
                papers.push_back(p);
            }
        }

        // Remaining papers are adversarial, contested hypotheses with active defeaters
        size_t rem = paper_count - papers.size();
        for (size_t i = 1; i <= rem; ++i) {
            CitationPaperRecord p;
            p.paper_id = "ROUTINE_PAPER_" + std::to_string(i);
            p.root_evidence_paper_id = "ROOT_ROUTINE_" + std::to_string(i % 20);
            p.title = "Empirical Stratigraphic Study " + std::to_string(i);
            p.citation_depth = i % 6;
            p.hypothesis_cluster_id = "CONTESTED_CLUSTER_" + std::to_string(i % 10);
            p.is_untested_blind_spot = false; // Has active challenges/defeaters
            papers.push_back(p);
        }
        return papers;
    }
};

// =============================================================================
// DATASET 10: SciFact / General Science Generalization & VoI Loader
// 100% Domain-Agnostic: Zero Archaeology Jargon
// =============================================================================
struct GeneralScienceClaim {
    std::string claim_id;
    std::string field_domain; // "Molecular Biology", "Astrophysics", "Condensed Matter"
    std::string hypothesis_id;
    double belief = 0.5;
    double uncertainty = 0.2;
    double conflict_mass = 0.0;
    std::string statement;
};

class SciFactDatasetLoader {
public:
    static std::vector<GeneralScienceClaim> generate_claims(size_t target_count = 400) {
        std::vector<GeneralScienceClaim> claims;
        claims.reserve(target_count);

        const std::vector<std::string> domains = {"Molecular Biology", "Astrophysics", "Condensed Matter Physics", "Virology"};

        for (size_t i = 1; i <= target_count; ++i) {
            GeneralScienceClaim c;
            c.claim_id = "SCI_CLAIM_" + std::to_string(i);
            c.field_domain = domains[i % domains.size()];
            c.hypothesis_id = "HYP_MODEL_" + std::to_string((i % 5) + 1);

            if (i <= 5) {
                // High-tension contested biomedical claims
                c.belief = 0.88;
                c.uncertainty = 0.05;
                c.conflict_mass = 0.80; // Hard contradiction in literature
                c.statement = "CRISPR-Cas9 off-target cleavage frequency exceeds non-homologous threshold";
            } else {
                c.belief = 0.85;
                c.uncertainty = 0.05;
                c.conflict_mass = 0.0;
                c.statement = "Routine biochemical assay calibration under standard room temperature buffer";
            }
            claims.push_back(c);
        }
        return claims;
    }

    static std::vector<GenericInterventionAction> generate_candidate_actions() {
        return {
            {"ACT_PCR_ASSAY", "HYP_MODEL_1", "Targeted PCR Amplification", 1.0, 0.58, 1.0},
            {"ACT_KNOCKOUT_SEQ", "HYP_MODEL_1", "CRISPR Knockout Re-sequencing", 2.0, 0.92, 1.0},
            {"ACT_CELL_VIABILITY", "HYP_MODEL_2", "Fluorescence Flow Cytometry", 1.5, 0.65, 1.0},
            {"ACT_IMMUNOBLOT", "HYP_MODEL_3", "Western Blot Quantitative Assay", 1.2, 0.52, 1.0},
            {"ACT_MICROSCOPY", "HYP_MODEL_2", "Confocal Super-Resolution Microscopy", 2.2, 0.78, 1.0},
            {"ACT_XRAY_CRYSTALLO", "HYP_MODEL_2", "Synchrotron X-Ray Diffraction", 3.0, 0.88, 1.0},
            {"ACT_MASS_SPECTRO", "HYP_MODEL_3", "Tandem Mass Spectrometry", 2.5, 0.70, 1.0},
            {"ACT_EXOME_SEQ", "HYP_MODEL_1", "Whole-Exome Resequencing", 5.0, 0.85, 1.0},
            {"ACT_NMR_SPECTRO", "HYP_MODEL_3", "High-Resolution NMR Spectroscopy", 4.0, 0.68, 1.0},
            {"ACT_BLIND_PROTEOMICS", "HYP_MODEL_4", "Untargeted Exploratory Proteomics", 8.0, 0.40, 1.0},
            {"ACT_DEEP_RNA_SEQ", "HYP_MODEL_4", "Single-Cell Deep RNA Sequencing", 6.5, 0.45, 1.0},
            {"ACT_EXP_METABOLOMICS", "HYP_MODEL_5", "Broad Untargeted Metabolomics", 7.0, 0.35, 1.0}
        };
    }
};

} // namespace archaeophd
