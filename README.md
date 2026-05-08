# Problem Solving and Search in AI  ## Assignment 1 — Problem A: Parallel Machine SchedulingThis repository solves **Problem A: Parallel Machine Scheduling** for the course **Problem Solving and Search in Artificial Intelligence**.The goal is to create machine schedules that satisfy hard constraints and minimize delay/cost-related objectives.The project includes:- Python heuristic solvers- Python classic CP-style solver- Python LNS repair solver- OR-Tools CP-SAT model- MiniZinc CP models- MiniZinc heuristic-guided and LNS-style models- JSON benchmark instances- validators- experiment runners---## 1. Repository Structure```textinstances/    Benchmark JSON filesresults/    Generated solution JSON filesexperiments/    CSV experiment resultssrc/    heuristic_solver.py    classic_cp_model.py    lns_repair_solver.py    cp_sat_model.py    json_to_dzn.py    json_to_dzn_with_heuristic.py    run_experiments.py    run_minizinc_experiments.py    validate_solution_fast.py    official_solution_validator.pyminizinc/    pms_cpsat_style.mzn    pms_classic_cp.mzn    pms_heuristic_guided.mzn    pms_lns_repair.mzn    data/

# Setup
Clone the repository:
git clone https://github.com/nusaibaahmed4871-lgtm/PS_in_AI.gitcd PS_in_AI
Create and activate a virtual environment:
python3 -m venv .venvsource .venv/bin/activatepip install -r requirements.txt
Create output folders:
mkdir -p results experiments minizinc/data

# Install MiniZinc
MiniZinc is used for the CP modelling part of the assignment.
On macOS:
brew install minizincbrew install gecode
Check installation:
minizinc --versionminizinc --solvers
The solver list should include:
Gecode


# Running Python Models

## Run the Heuristic Solver
Sequence-improved heuristic
python src/heuristic_solver.py \  --instance instances/PSSAI_PMS_j10_m3_r0_1.json \  --output results/PSSAI_PMS_j10_m3_r0_1.sequence_improved.solution.json \  --variant sequence_improved \  --time-limit 10 \  --seed 11
Validate:
python src/validate_solution_fast.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  results/PSSAI_PMS_j10_m3_r0_1.sequence_improved.solution.json
Time-indexed heuristic
python src/heuristic_solver.py \  --instance instances/PSSAI_PMS_j10_m3_r0_1.json \  --output results/PSSAI_PMS_j10_m3_r0_1.time_indexed.solution.json \  --variant time_indexed \  --time-limit 10 \  --seed 11
Validate:
python src/validate_solution_fast.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  results/PSSAI_PMS_j10_m3_r0_1.time_indexed.solution.json

## Run the Classic CP Python Solver
python src/classic_cp_model.py \  --instance instances/PSSAI_PMS_j10_m3_r0_1.json \  --output results/PSSAI_PMS_j10_m3_r0_1.classic_cp.solution.json \  --time-limit 10
Validate:
python src/validate_solution_fast.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  results/PSSAI_PMS_j10_m3_r0_1.classic_cp.solution.json

## Run the LNS Repair Python Solver
python src/lns_repair_solver.py \  --instance instances/PSSAI_PMS_j10_m3_r0_1.json \  --output results/PSSAI_PMS_j10_m3_r0_1.lns_repair.solution.json \  --time-limit 10 \  --initial-variant sequence_improved \  --seed 11
Validate:
python src/validate_solution_fast.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  results/PSSAI_PMS_j10_m3_r0_1.lns_repair.solution.json

## Run Python Experiment Runner
python src/run_experiments.py \  --instances instances \  --results results \  --experiments experiments \  --time-limit 10 \  --variants time_indexed sequence_improved
This creates:
experiments/results_table.csv
Check results:
cat experiments/results_table.csv

# Running MiniZinc Models
The benchmark instances are originally .json.
MiniZinc uses .dzn, so the JSON files must first be converted.

## Convert JSON to MiniZinc Data
python src/json_to_dzn.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  minizinc/data/PSSAI_PMS_j10_m3_r0_1.dzn

## Convert JSON to MiniZinc Data with Heuristic Result
Some MiniZinc models use the Python heuristic result as an initial upper bound.
python src/json_to_dzn_with_heuristic.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn \  --variant sequence_improved \  --time-limit 2 \  --seed 11
Check the heuristic values:
tail -10 minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn

## Run MiniZinc CP-SAT-style Model
minizinc --solver Gecode --time-limit 10000 \  minizinc/pms_cpsat_style.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1.dzn
This model is a MiniZinc version of the CP-SAT-style formulation.

## Run MiniZinc Classic CP Model
minizinc --solver Gecode --time-limit 10000 \  minizinc/pms_classic_cp.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1.dzn
This model uses direct CP variables for start time and machine assignment.

## Run MiniZinc Heuristic-Guided Model
minizinc --solver Gecode --time-limit 10000 \  minizinc/pms_heuristic_guided.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn
This model uses the Python heuristic objective as an upper bound.

## Run MiniZinc LNS Repair Model
minizinc --solver Gecode --time-limit 10000 \  minizinc/pms_lns_repair.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn
This model uses a heuristic schedule and repairs a selected neighborhood.

## Run MiniZinc Experiments Automatically
Convert small benchmark instances:
for f in instances/PSSAI_PMS_j10*.json; do  name=$(basename "$f" .json)  python src/json_to_dzn.py "$f" "minizinc/data/$name.dzn"done
Run experiments:
python src/run_minizinc_experiments.py \  --data-dir minizinc/data \  --experiments-dir experiments \  --solver Gecode \  --time-limit-ms 10000
This creates:
experiments/minizinc_results.csv
Check results:
cat experiments/minizinc_results.csv

# Using MiniZinc IDE

## Run a Normal MiniZinc Model in the IDE
Open the model:
File → Open
Choose:
PS_in_AI/minizinc/pms_cpsat_style.mzn
Add the data file:
Data → Add Data File
Choose:
PS_in_AI/minizinc/data/PSSAI_PMS_j10_m3_r0_1.dzn
Choose solver:
Gecode
Click:
Run
Expected output:
model=...status=SATISFIEDobjective=...tardiness=...makespan=...start=[...]machine=[...]

## Run Heuristic-Guided or LNS MiniZinc Models in the IDE
For these models, use the heuristic .dzn file.
Open one of these:
PS_in_AI/minizinc/pms_heuristic_guided.mznPS_in_AI/minizinc/pms_lns_repair.mzn
Add this data file:
PS_in_AI/minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn
Choose solver:
Gecode
Click:
Run
Correct combinations:
pms_heuristic_guided.mzn + PSSAI_PMS_j10_m3_r0_1_heuristic.dznpms_lns_repair.mzn + PSSAI_PMS_j10_m3_r0_1_heuristic.dzn
Wrong combination:
pms_heuristic_guided.mzn + PSSAI_PMS_j10_m3_r0_1.dzn



## Quick Full Test
cd PS_in_AIsource .venv/bin/activatepython src/json_to_dzn.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  minizinc/data/PSSAI_PMS_j10_m3_r0_1.dznpython src/json_to_dzn_with_heuristic.py \  instances/PSSAI_PMS_j10_m3_r0_1.json \  minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dzn \  --variant sequence_improved \  --time-limit 2 \  --seed 11minizinc --solver Gecode --time-limit 10000 \  minizinc/pms_cpsat_style.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1.dznminizinc --solver Gecode --time-limit 10000 \  minizinc/pms_heuristic_guided.mzn \  minizinc/data/PSSAI_PMS_j10_m3_r0_1_heuristic.dznpython src/lns_repair_solver.py \  --instance instances/PSSAI_PMS_j10_m3_r0_1.json \  --output results/PSSAI_PMS_j10_m3_r0_1.lns_repair.solution.json \  --time-limit 10 \  --initial-variant sequence_improved \  --seed 11
MD
