# PSAI Assignment 1 - Topic A: Parallel Machine Scheduling

Student: Adeel Ahmad  
Student ID: 12402300

This submission contains source code, benchmark instances, validated solution JSON files, experiment tables, and the report PDF for Topic A.

## Folder structure

```text
.
├── report.pdf
├── report_source.md
├── requirements.txt
├── README.md
├── instances/
│   └── TUWEL benchmark JSON instances
├── results/
│   └── *.solution.json files for all 20 benchmark instances
├── experiments/
│   ├── results_table.csv
│   └── selected_solutions_summary.csv
├── docs/
│   ├── PRESENTATION_NOTES.md
│   └── FINAL_SUBMISSION_CHECKLIST.md
└── src/
    ├── cp_sat_model.py
    ├── heuristic_solver.py
    ├── official_solution_validator.py
    ├── run_experiments.py
    ├── run_single.py
    └── validate_solution_fast.py
```

## Run experiments

```bash
pip install -r requirements.txt
python src/run_experiments.py --instances instances --results results --experiments experiments --time-limit 2 --variants time_indexed sequence_improved
```

Some large industrial instances are intentionally handled by the fallback strategies in `heuristic_solver.py` because the full pairwise CP model becomes very large.

## Validate one solution

```bash
python src/validate_solution_fast.py instances/PSSAI_PMS_j10_m3_r0_1.json results/PSSAI_PMS_j10_m3_r0_1.solution.json
```

The original TUWEL validator is also included as `src/official_solution_validator.py`.
