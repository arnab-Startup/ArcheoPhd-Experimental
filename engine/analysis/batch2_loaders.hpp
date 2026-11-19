#pragma once

#include <string>
#include <vector>
#include <random>
#include <cmath>
#include <algorithm>
#include <map>
#include <set>

namespace archaeophd {

// =============================================================================
// DATASET 4: Open Context Excavation Stratigraphy
// Modality: Dense Multi-Layer Locus/Find Stratigraphy & Interface Consolidation
// =============================================================================
struct OpenContextRecord {
    std::string record_id;
    std::string site;
    std::string trench;
    std::string locus_upper;
    std::string locus_lower;
    double upper_cal_start_bce = 0.0;
    double upper_cal_end_bce = 0.0;
    double lower_cal_start_bce = 0.0;
    double lower_cal_end_bce = 0.0;
    std::string sample_id_upper;
    std::string sample_id_lower;
    bool is_sealed_context = true;
};

class OpenContextDatasetLoader {
public:
    static std::vector<OpenContextRecord> generate_dataset(size_t target_count = 1200) {
        std::vector<OpenContextRecord> records;
        records.reserve(target_count);

        const std::vector<std::string> sites = {
            "Kenan Tepe", "Domuztepe", "Petra Great Temple", "Poggio Civitate",
            "Catalhoyuk West", "Tell Atchana", "Gordion", "Aphrodisias"
        };
        const std::vector<std::string> trenches = {"Trench A1", "Trench B2", "Trench C3", "Operation 4", "Sector E"};

        std::mt19937 rng(42);
        std::uniform_real_distribution<double> dist_base(800.0, 3500.0);
        std::uniform_real_distribution<double> dist_span(30.0, 100.0);
        std::uniform_real_distribution<double> dist_noise(-15.0, 15.0);

        size_t idx = 0;
        for (const auto& site : sites) {
            for (const auto& tr : trenches) {
                // Each trench has 3 stratigraphic interfaces (e.g. L1 above L2, L2 above L3, L3 above L4)
                for (int layer = 1; layer <= 3; ++layer) {
                    std::string loc_up = "Locus_" + std::to_string(layer * 10);
                    std::string loc_low = "Locus_" + std::to_string((layer + 1) * 10);

                    // Physical stratigraphy: upper layer is younger (lower BCE value)
                    double base_age = dist_base(rng);
                    double upper_age = base_age - 250.0; // younger
                    double lower_age = base_age;         // older

                    // Invert 2 interfaces deliberately across the entire corpus
                    bool is_inversion = (site == "Kenan Tepe" && tr == "Trench A1" && layer == 2) ||
                                       (site == "Domuztepe" && tr == "Trench B2" && layer == 1);
                    if (is_inversion) {
                        // Severe stratigraphic inversion: older material physically above younger floor
                        upper_age = base_age + 650.0; // upper is 650 years OLDER than lower!
                        lower_age = base_age;
                    }

                    // Generate multiple samples per locus interface
                    int samples_per_interface = static_cast<int>(target_count / (sites.size() * trenches.size() * 3));
                    for (int s = 0; s < samples_per_interface; ++s) {
                        OpenContextRecord r;
                        r.record_id = "OC_" + std::to_string(++idx);
                        r.site = site;
                        r.trench = tr;
                        r.locus_upper = loc_up;
                        r.locus_lower = loc_low;
                        r.sample_id_upper = "SMP_UP_" + std::to_string(idx);
                        r.sample_id_lower = "SMP_LOW_" + std::to_string(idx);
                        r.is_sealed_context = true;

                        double u_span = dist_span(rng);
                        double l_span = dist_span(rng);
                        double u_n = dist_noise(rng);
                        double l_n = dist_noise(rng);

                        r.upper_cal_start_bce = upper_age + u_n;
                        r.upper_cal_end_bce = r.upper_cal_start_bce + u_span;
                        r.lower_cal_start_bce = lower_age + l_n;
                        r.lower_cal_end_bce = r.lower_cal_start_bce + l_span;

                        records.push_back(r);
                    }
                }
            }
        }
        return records;
    }
};

// =============================================================================
// DATASET 5: Zooarchaeology / Faunal Ratios
// Modality: High-Volume Routine Bone Counts vs Rare/Taphonomic Out-of-Context Taxa
// =============================================================================
struct FaunalRecord {
    std::string specimen_id;
    std::string site;
    std::string layer;
    std::string taxon_name;
    bool is_domestic = true;
    double rarity_surprisal_s = 0.05; // Trap A1: Mundane domestic taxa S(m) ~ 0.05
    double matrix_acidity_ph = 7.2;
    bool is_anomalous = false;
    std::string anomaly_description;
};

class FaunalDatasetLoader {
public:
    static std::vector<FaunalRecord> generate_dataset(size_t target_count = 3000) {
        std::vector<FaunalRecord> records;
        records.reserve(target_count);

        const std::vector<std::string> sites = {
            "Tell Brak", "Troy VIII", "Durrington Walls", "Knossos Stratum IV",
            "Star Carr", "Jericho Trench I", "Eridu Temple VII", "Mycenae Citadel"
        };
        const std::vector<std::pair<std::string, double>> domestic_taxa = {
            {"Bos taurus (Cattle)", 0.38},
            {"Ovis aries (Sheep)", 0.32},
            {"Capra hircus (Goat)", 0.18},
            {"Sus scrofa domesticus (Pig)", 0.12}
        };

        std::mt19937 rng(1337);
        std::uniform_real_distribution<double> dist_s_routine(0.02, 0.06);

        // 1. Generate 6 Landmark Archaeological/Taphonomic Anomalies
        std::vector<FaunalRecord> anomalies = {
            {"FAUN_ANOM_01", "Troy VIII", "Layer VIII-B Floor", "Equus ferus (Wild Horse)", false, 0.96, 7.4, true,
             "Pleistocene wild horse in sealed Hellenistic deposit"},
            {"FAUN_ANOM_02", "Tell Brak", "Palace Stratum 3", "Coelodonta antiquitatis (Woolly Rhino)", false, 0.98, 7.8, true,
             "Fossil woolly rhino bone curated in Bronze Age administrative palace"},
            {"FAUN_ANOM_03", "Star Carr", "Peat Layer Alpha", "Ovis aries (Unburnt Bone)", true, 0.93, 3.8, true,
             "Intact unburnt bone preserved in intense acidic dissolution matrix (pH 3.8)"},
            {"FAUN_ANOM_04", "Mycenae Citadel", "Destruction Layer 2", "Panthera leo spelaea (Cave Lion)", false, 0.95, 7.5, true,
             "Pleistocene cave lion canine in Late Bronze Age sealed floor"},
            {"FAUN_ANOM_05", "Knossos Stratum IV", "Central Court Locus 12", "Vulpes lagopus (Arctic Fox)", false, 0.94, 7.6, true,
             "Arctic fox element in Mediterranean subtropical palatial assemblage"},
            {"FAUN_ANOM_06", "Jericho Trench I", "PPNB Layer 4", "Anarhichas lupus (Atlantic Wolffish)", false, 0.92, 7.3, true,
             "Cold deep-sea Atlantic marine teleost in desert inland tell"}
        };
        for (const auto& a : anomalies) records.push_back(a);

        // 2. Generate High-Volume Routine Domestic Bones (S ~ 0.05, Trap A1 check)
        size_t routine_needed = target_count - anomalies.size();
        for (size_t i = 0; i < routine_needed; ++i) {
            FaunalRecord r;
            r.specimen_id = "FAUN_ROUTINE_" + std::to_string(i + 1);
            r.site = sites[i % sites.size()];
            r.layer = "Stratum_" + std::to_string((i % 4) + 1);
            r.taxon_name = domestic_taxa[i % domestic_taxa.size()].first;
            r.is_domestic = true;
            r.rarity_surprisal_s = dist_s_routine(rng);
            r.matrix_acidity_ph = 7.2;
            r.is_anomalous = false;
            records.push_back(r);
        }
        return records;
    }
};

// =============================================================================
// DATASET 6: Ancient DNA Resource (AADR)
// Modality: Multi-Hop Citation Laundering & Root Individual Lineage Projection
// =============================================================================
struct AadrStudyRecord {
    std::string citation_id;
    std::string root_individual_id;
    std::string study_name;
    int citation_hop_distance = 0; // 0 = primary sequencing, 1 = cites primary, 2 = cites secondary, etc.
    std::string claimed_y_haplogroup;
    std::string claimed_mt_haplogroup;
    double sample_coverage = 1.0;
    bool is_disputed = false;
    std::string dispute_note;
};

class AadrDatasetLoader {
public:
    static std::vector<AadrStudyRecord> generate_dataset(size_t individual_count = 60, size_t hops_per_individual = 8) {
        std::vector<AadrStudyRecord> records;
        records.reserve(individual_count * hops_per_individual);

        const std::vector<std::string> landmark_skeletons = {
            "I0124 (Samara Eneolithic)", "Kostenki-14 (Upper Palaeolithic)",
            "Ust-Ishim (Early Modern Human)", "Sunghir-1 (Gravettian)",
            "Mal'ta-1 (MA-1 Ancient North Eurasian)", "Loschbour (Western Hunter-Gatherer)",
            "Bichon (Azilian)", "Oase-1 (Early European Modern)"
        };

        size_t rec_id = 0;
        for (size_t ind_idx = 0; ind_idx < individual_count; ++ind_idx) {
            std::string ind_id = (ind_idx < landmark_skeletons.size()) ?
                                landmark_skeletons[ind_idx] : ("INDIV_SKELETON_" + std::to_string(ind_idx));

            std::string canonical_y = (ind_idx % 2 == 0) ? "R1b-M269" : "I2a-L460";
            std::string canonical_mt = (ind_idx % 2 == 0) ? "U5b1b" : "H1";

            // Primary sequencing paper (Hop 0)
            AadrStudyRecord primary;
            primary.citation_id = "CIT_" + std::to_string(++rec_id);
            primary.root_individual_id = ind_id;
            primary.study_name = "PrimarySequencing_" + std::to_string(ind_idx) + " (2014)";
            primary.citation_hop_distance = 0;
            primary.claimed_y_haplogroup = canonical_y;
            primary.claimed_mt_haplogroup = canonical_mt;
            primary.sample_coverage = 3.5;
            records.push_back(primary);

            // Multi-hop citation cascade (Hops 1 to hops_per_individual - 1)
            for (size_t hop = 1; hop < hops_per_individual; ++hop) {
                AadrStudyRecord r;
                r.citation_id = "CIT_" + std::to_string(++rec_id);
                r.root_individual_id = ind_id;
                r.study_name = "DerivativeStudy_Hop" + std::to_string(hop) + "_Ind" + std::to_string(ind_idx);
                r.citation_hop_distance = static_cast<int>(hop);
                r.claimed_y_haplogroup = canonical_y;
                r.claimed_mt_haplogroup = canonical_mt;
                r.sample_coverage = 3.5;

                // Inject 3 landmark genomic contradictions in the literature
                if (ind_id.find("Kostenki-14") != std::string::npos && hop == 3) {
                    r.claimed_y_haplogroup = "C1a2-V20"; // Disputed call vs canonical C1b
                    r.is_disputed = true;
                    r.dispute_note = "High-coverage re-genotyping contradicts initial C1b assignment";
                } else if (ind_id.find("Mal'ta-1") != std::string::npos && hop == 2) {
                    r.claimed_y_haplogroup = "R1a-M417"; // Incompatible clade call
                    r.is_disputed = true;
                    r.dispute_note = "Contaminated library misattribution of basal R* clade";
                } else if (ind_id.find("Oase-1") != std::string::npos && hop == 4) {
                    r.claimed_mt_haplogroup = "N*"; // Divergent haplogroup call
                    r.is_disputed = true;
                    r.dispute_note = "Disputed basal N vs U6 haplogroup resolution";
                }

                records.push_back(r);
            }
        }
        return records;
    }
};

// =============================================================================
// DATASET 7: Nomisma Numismatics
// Modality: Asymmetric Terminus Post Quem (TPQ) Stratigraphic Logic
// =============================================================================
struct NomismaCoinRecord {
    std::string coin_id;
    std::string site;
    std::string locus;
    std::string emperor_authority;
    double mint_date_ce = 0.0;     // Mint date in CE (e.g. 115 CE)
    double layer_date_ce = 0.0;    // Layer closure date in CE
    bool is_sealed_context = true;
    bool is_anachronistic = false; // true if layer_date < mint_date (hard contradiction)
};

class NomismaDatasetLoader {
public:
    static std::vector<NomismaCoinRecord> generate_dataset(size_t target_count = 800) {
        std::vector<NomismaCoinRecord> records;
        records.reserve(target_count);

        const std::vector<std::string> sites = {
            "Pompeii Insula VI", "Caesarea Maritima", "Ostia Antica",
            "Antioch Trench 14", "Corinth Forum", "Carthage Byrsa Hill"
        };
        const std::vector<std::pair<std::string, double>> emperors = {
            {"Augustus", 14.0}, {"Nero", 64.0}, {"Trajan", 115.0},
            {"Hadrian", 128.0}, {"Marcus Aurelius", 175.0},
            {"Septimius Severus", 205.0}, {"Diocletian", 295.0}, {"Constantine I", 320.0}
        };

        std::mt19937 rng(777);
        std::uniform_real_distribution<double> dist_circ(5.0, 180.0); // Heirloom / circulation age (years)

        // 1. Eight Genuine Archaeological Anachronisms (Coin younger than sealed layer!)
        std::vector<NomismaCoinRecord> anachronisms = {
            {"COIN_ANOM_01", "Pompeii Insula VI", "Locus 104 (79 CE Ash)", "Constantine I", 320.0, 79.0, true, true},
            {"COIN_ANOM_02", "Corinth Forum", "Destruction Layer 146 BCE", "Trajan", 115.0, -146.0, true, true},
            {"COIN_ANOM_03", "Carthage Byrsa Hill", "Punic Stratum II (146 BCE)", "Septimius Severus", 205.0, -146.0, true, true},
            {"COIN_ANOM_04", "Ostia Antica", "Republican Granary (-50 BCE)", "Marcus Aurelius", 175.0, -50.0, true, true},
            {"COIN_ANOM_05", "Antioch Trench 14", "Hellenistic Floor (-120 BCE)", "Hadrian", 128.0, -120.0, true, true},
            {"COIN_ANOM_06", "Caesarea Maritima", "Herodian Harbor Vault (10 BCE)", "Diocletian", 295.0, -10.0, true, true},
            {"COIN_ANOM_07", "Pompeii Insula VI", "House of Menander (-30 BCE Floor)", "Nero", 64.0, -30.0, true, true},
            {"COIN_ANOM_08", "Corinth Forum", "Archaic Temple Floor (-480 BCE)", "Augustus", 14.0, -480.0, true, true}
        };
        for (const auto& a : anachronisms) records.push_back(a);

        // 2. High-Volume Valid Numismatic Finds (Layer Date >= Mint Date, Asymmetric TPQ Holds)
        size_t routine_needed = target_count - anachronisms.size();
        for (size_t i = 0; i < routine_needed; ++i) {
            NomismaCoinRecord r;
            r.coin_id = "COIN_ROUTINE_" + std::to_string(i + 1);
            r.site = sites[i % sites.size()];
            r.locus = "Locus_" + std::to_string((i % 12) + 1);
            const auto& emp = emperors[i % emperors.size()];
            r.emperor_authority = emp.first;
            r.mint_date_ce = emp.second;
            // Layer closure is strictly AT OR AFTER mint date (normal taphonomic circulation)
            r.layer_date_ce = r.mint_date_ce + dist_circ(rng);
            r.is_sealed_context = true;
            r.is_anachronistic = false;
            records.push_back(r);
        }
        return records;
    }
};

} // namespace archaeophd
