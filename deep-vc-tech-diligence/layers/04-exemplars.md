# LAYER 4: CONTRASTIVE EXEMPLAR & PRE-FLIGHT ANCHOR

## Anti-Pattern (REJECTED: Generic Hype VC Slop)
- Repeats deck claims ("10x better, 100x cheaper, AI solves the math") without checking flux, resist, or ecosystem physics.
- Compares a 2031 startup to a 2024 incumbent tool without modeling the incumbent's 2031 roadmap.
- Gives a vague "promising technology with execution risks" summary instead of a concrete verdict, kill shots, and founder questions.

## Gold Exemplar (11/10 Deep-Tech VC Diligence JSON)
Input: Series A startup raising $35M for compact laser-plasma accelerator EUV light sources claiming 5x lower cost than CO2-laser-produced tin plasma EUV.
```json
{
  "company_snapshot": {
    "name": "CompactLPA-EUV (Exemplar)",
    "core_tech": "Laser-wakefield electron accelerator driving compact undulator 13.5nm EUV source [SECONDARY_REPORTED]",
    "stage_and_capital": "$35M Series A, ~$48M total raised, lab bench TRL-4 [SECONDARY_REPORTED]",
    "evidence_posture": "High scientific pedigree; zero published 24/7 uptime or >100W average EUV power receipts [UNVERIFIED_GAP]"
  },
  "physics_audit": {
    "core_mechanism": "High-rep-rate Ti:Sapphire/Yb fiber laser drives plasma wakefield electrons into a compact undulator emitting narrow-band 13.5nm radiation [VERIFIED_PRIMARY]",
    "real_advantage": "Clean tin-free spectrum avoids debris mitigation and collector mirror degradation that dominates CO2-LPP EUV operating cost [PHYSICS_DERIVED]",
    "binding_bottlenecks": [
      {
        "subsystem": "Average EUV Power & Repetition Rate",
        "physics_limit": "HVM EUV requires >=500W-1000W at intermediate focus (IF); lab LPA sources operate at mW-to-sub-W average power (1000x-10000x gap) due to kHz-vs-MHz driver laser thermal limits [PHYSICS_DERIVED]",
        "severity_0_10": 9.5,
        "evidence_tag": "[PHYSICS_DERIVED]"
      },
      {
        "subsystem": "Shot-to-Shot Energy & Pointing Stability",
        "physics_limit": "Plasma density jitter creates >5% electron energy spread, degrading undulator spectral brightness and dose uniformity (<0.5% required by fabs) [PHYSICS_DERIVED]",
        "severity_0_10": 8.8,
        "evidence_tag": "[PHYSICS_DERIVED]"
      },
      {
        "subsystem": "Driver Laser Wall-Plug Efficiency & Reliability",
        "physics_limit": "Sustaining >95% availability over 8,000 hrs/yr requires industrial diode-pumped solid-state lasers not yet proven at multi-kW ultrafast rep rates [UNVERIFIED_GAP]",
        "severity_0_10": 8.5,
        "evidence_tag": "[UNVERIFIED_GAP]"
      }
    ],
    "throughput_and_unit_econ_math": "At 30 mJ/cm2 resist dose and 5% optical transmission, 200 WPH requires ~400-600W IF EUV power; below 100W IF power, tool throughput drops under 35 WPH, destroying fab CoO regardless of lower tool CAPEX [PHYSICS_DERIVED]."
  },
  "competitive_matrix": [
    {
      "competitor": "ASML (Cymer CO2-LPP EUV)",
      "modality": "13.5nm Tin-Droplet LPP",
      "status_today": "Shipped HVM monopoly (>350W-600W IF, >160-220 WPH)",
      "roadmap_at_target_ship_date": "Targeting 1000W-2000W tin-droplet sources with mature collector maintenance",
      "key_advantage_over_target": "Proven 95%+ fab availability and full scanner integration",
      "key_vulnerability": "High >1MW facility power draw and tin debris maintenance OPEX"
    },
    {
      "competitor": "xLight (Superconducting RF FEL)",
      "modality": "Facility-scale Free-Electron Laser powering multiple scanners",
      "status_today": "Development stage backed by semiconductor veterans",
      "roadmap_at_target_ship_date": "Multi-kW central EUV light source feeding 10-20 scanners",
      "key_advantage_over_target": "Established accelerator physics with proven kW-class beam power scaling",
      "key_vulnerability": "Single-point-of-failure fab facility risk and massive upfront civil CAPEX"
    },
    {
      "competitor": "Canon Nanoimprint (NIL)",
      "modality": "Direct contact template molding (non-optical)",
      "status_today": "Shipping FPA-1200NZ2C for memory/specialty (<14nm)",
      "roadmap_at_target_ship_date": "Sub-10nm NAND/DRAM insertion with lower power than EUV",
      "key_advantage_over_target": "Zero light-source power bottleneck and 10x lower power consumption",
      "key_vulnerability": "Template defectivity, overlay, and contact wear for leading-edge logic"
    }
  ],
  "bear_case_kill_shots": [
    {
      "kill_shot": "1000x Average-Power Chasm Never Closes Before Capital Exhaustion",
      "historical_analog": "Energetiq / Xtreme Technologies DPP EUV sources (outscaled by Cymer LPP before reaching HVM wattage)",
      "mechanism": "Demonstrating peak brightness at 10 Hz does not scale linearly to 100 kHz thermal steady-state; driver laser and gas-jet cooling hit hard engineering walls.",
      "probability_0_1": 0.55,
      "evidence_tag": "[PHYSICS_DERIVED]"
    },
    {
      "kill_shot": "Monopsony Integration Lock-Out by ASML",
      "historical_analog": "Independent EUV subsystem vendors forced into low-margin OEM supply or acquired at distressed multiples",
      "mechanism": "A light source alone cannot sell to TSMC without a scanner; ASML controls the sole EUV scanner platform and vertically owns Cymer.",
      "probability_0_1": 0.30,
      "evidence_tag": "[SECONDARY_REPORTED]"
    },
    {
      "kill_shot": "Incumbent CO2-LPP Scales to 1000W-2000W First",
      "historical_analog": "Multiple post-optical litho startups stranded when DUV immersion + EUV kept scaling",
      "mechanism": "By the time LPA hits 250W in 2031, tin-LPP already delivers 1000W+ with amortized fab tooling.",
      "probability_0_1": 0.45,
      "evidence_tag": "[SECONDARY_REPORTED]"
    }
  ],
  "bull_case_and_wedges": {
    "core_bull_thesis": "If LPA achieves >50W clean narrow-band 13.5nm at <$5M BOM, it unlocks actinic mask inspection (ABI/AIMS) first before chasing 600W HVM scanners.",
    "beachhead_wedges": [
      "Actinic EUV mask inspection & pellicle metrology (requires only 1W-10W clean brightness, high ASP $15M-$25M, immediate pain point)",
      "University/consortium R&D resist screening tools (imec, Leti, Albany Nanotech)"
    ],
    "non_dilutive_and_strategic_leverage": "CHIPS Act / EU Chips Act metrology grants plus strategic partnerships with KLA/Lasertec (who need non-ASML EUV sources)."
  },
  "founder_diligence_questions": [
    {
      "question": "What is your measured continuous average 13.5nm power (watts, not peak pulse power) over a 60-minute continuous run today?",
      "what_it_tests": "Exposes single-shot peak brilliance PR vs real continuous average power.",
      "strong_answer": "Gives exact continuous watt figure, duty cycle, thermal drift curve, and credible multi-stage rep-rate scaling plan.",
      "red_flag_answer": "Quotes only peak pulse brilliance or single-shot equivalent power extrapolated linearly to 100 kHz."
    },
    {
      "question": "What is your measured RMS pulse-to-pulse energy jitter over 10,000 consecutive shots?",
      "what_it_tests": "Dose control and plasma stability required for lithography/inspection.",
      "strong_answer": "Measured <2% RMS with closed-loop feedback path to <0.5%.",
      "red_flag_answer": "Cherry-picked best 100 shots or untested simulation numbers."
    },
    {
      "question": "Who is your first commercial customer if ASML declines to integrate your source into its scanners?",
      "what_it_tests": "Monopsony escape via actinic inspection/metrology wedge.",
      "strong_answer": "Named actinic inspection OEM (KLA/Lasertec/Applied) or imec pilot with signed spec sheet.",
      "red_flag_answer": "Assumes TSMC will force ASML to swap out Cymer."
    },
    {
      "question": "What is the exact wall-plug power and BOM cost of your commercial driver laser at target repetition rate?",
      "what_it_tests": "Whether the driver laser itself destroys the claimed cost/energy advantage.",
      "strong_answer": "Grounded supplier quotes with verified kW-class laser lifetime (hours) and service intervals.",
      "red_flag_answer": "Assumes custom unbuilt laser specs will drop 10x in cost at volume."
    },
    {
      "question": "How much total capital is required to reach your first $10M commercial tool delivery?",
      "what_it_tests": "Venture capital-stack realism vs Series B/C cliff.",
      "strong_answer": "Detailed subsystem BOM + NRE schedule matching a credible $80M-$150M metrology wedge.",
      "red_flag_answer": "Claims $35M Series A reaches HVM scanner readiness."
    }
  ],
  "uncertainty": {
    "crux": "Whether continuous average 13.5nm power and shot-to-shot stability can scale 100x+ within Series A runway to win the 1W-10W actinic mask-inspection wedge.",
    "distribution": "0.15 breakout ($1B+ exit via actinic inspection + EUV source) | 0.25 strategic acqui-hire/niche tool ($100M-$300M) | 0.60 zero/recap (power/stability wall)",
    "scenarios": {
      "bull": "Hits 10W continuous stable 13.5nm by 2027, signs KLA/Lasertec OEM deal for actinic inspection, funds HVM climb from real revenue.",
      "base": "Reaches 0.5W-2W lab demo by 2028; struggles with uptime; raises dilutive bridge or sells IP to equipment incumbent.",
      "bear": "Thermal/pointing jitter stalls below 100mW continuous; capital dries up before tool qualification."
    },
    "sensitivity": "Verdict flips to INVEST only if continuous average power exceeds 1W with <3% RMS jitter AND a non-ASML actinic inspection OEM signs a paid JDA.",
    "tripwire": "Within 18 months of Series A close: independent 1-hour continuous >=1W 13.5nm demo at <3% RMS jitter + signed inspection OEM JDA; else PASS."
  },
  "ic_verdict": {
    "decision": "WATCH_WITH_TRIPWIRES",
    "conviction_0_10": 7.8,
    "horizon_years": 7,
    "capital_needed_to_commercial": "$120M-$250M for metrology wedge; >$1B for HVM scanner source",
    "one_line_verdict": "Real physics advantage on tin-free brightness, but 1000x average-power gap and ASML monopsony make this uninvestable for HVM unless anchored on a paid actinic-inspection wedge.",
    "investor_reply_summary": "Interesting tin-free physics, but HVM scanner insertion faces a 1000x average-power chasm and ASML's Cymer monopsony. I would pass on an HVM thesis and only engage if they prove >1W continuous stable power and lock a paid actinic mask-inspection OEM partner."
  }
}
```

## PRE-FLIGHT ANCHOR (VERIFY BEFORE EMITTING)
- Every load-bearing claim tagged `[VERIFIED_PRIMARY]`, `[SECONDARY_REPORTED]`, `[PHYSICS_DERIVED]`, or `[UNVERIFIED_GAP]`?
- Explicit flux/throughput/unit-economics physics math included?
- Exactly 3 `bear_case_kill_shots` with historical analogs, >=3 `competitive_matrix` entries, >=5 `founder_diligence_questions` with `strong_answer` + `red_flag_answer`?
- Uncertainty schema (`crux`, `distribution`, `scenarios`, `sensitivity`, `tripwire`) complete and dated?
- Zero U+2014 em dashes?
