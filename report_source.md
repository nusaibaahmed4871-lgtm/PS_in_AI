# Problem Solving and Search in Artificial Intelligence - Assignment 1

**Topic:** Topic A - Parallel Machine Scheduling  
**Student:** Adeel Ahmad  
**Student ID:** 12402300  
**Submission date:** 10 May 2026

## 1. Problem summary

The selected problem is Parallel Machine Scheduling. The input consists of jobs, eligible machines, processing times, due times, sequence-dependent setup times, precedence constraints, and resource-capacity calendars. The task is to assign every job to exactly one eligible machine and choose a start time such that all hard constraints are satisfied. The objective is to minimize total tardiness plus makespan.

This is a combinatorial optimization problem because every job can have multiple possible machines, many possible start times, and many possible predecessor/successor relations on each machine. The search space grows very quickly with the number of jobs. Therefore, the problem is suitable for constraint programming and CP-style search.

## 2. Decision variables and objective

For the CP-SAT model, the main decision variables are:

- `start[j]`: start time of job `j`.
- `end[j]`: completion time of job `j`.
- `assign[j,m]`: Boolean variable equal to 1 if job `j` is assigned to machine `m`.
- Optional interval variables for job-machine assignments.
- Pairwise ordering variables for sequence-dependent setup times.
- `tardiness[j] = max(0, end[j] - due[j])`.
- `makespan = max(end[j])`.

The objective minimized is:

`sum_j tardiness[j] + makespan`.

## 3. Constraint model

The model enforces the following constraints:

1. **Assignment and eligibility:** every job is assigned exactly once and only to an eligible machine.
2. **Machine non-overlap:** optional interval variables and no-overlap constraints prevent two jobs from running simultaneously on the same machine.
3. **Precedence constraints:** if job `p` is a predecessor of job `j`, then `start[j] >= end[p]`.
4. **Setup constraints:** if job `i` is directly before job `j` on the same machine, then `start[j] >= end[i] + setup[i,j]`.
5. **Initial setup constraints:** first-position jobs must respect their initial setup time.
6. **Resource capacities:** resource calendars are handled using cumulative-capacity reasoning. For the CP-SAT model, fixed blocking intervals represent unavailable or reduced-capacity periods.
7. **Objective constraints:** tardiness and makespan variables are linked to job completion times.

## 4. Compared variants

Two main variants were compared:

### Variant 1 - Time/resource indexed constructive variant

This variant behaves like a calendar-based model. It selects ready jobs and computes the earliest feasible start time by checking resource-capacity windows, machine availability, setup time, and precedence lower bounds. It is strong at detecting feasible time slots and was usually the best-performing variant in medium and large instances.

### Variant 2 - Sequence-improved setup-aware variant

This variant focuses more on machine order and setup-aware sequencing. It uses critical-path urgency, due-date pressure, setup times, and resource feasibility when choosing the next job-machine placement. It performed better on one small instance and matched Variant 1 on several small and medium instances.

### Additional fallback for industrial instances

For very large instances where a pure pairwise CP sequence model becomes very large, the package also includes `closure_first` and `resource_serial` fallback strategies. These are used only to ensure feasible incumbents on difficult industrial cases. They prioritize jobs that consume resources or unlock resource-constrained successors before jobs that are not critical for resource feasibility.

## 5. Implementation notes

The submitted source code contains:

- `src/cp_sat_model.py`: CP-SAT interval model with optional intervals, no-overlap, setup ordering, cumulative resources, tardiness, and makespan objective.
- `src/heuristic_solver.py`: robust incumbent generator and large-instance solver.
- `src/run_experiments.py`: experiment runner for all instances.
- `src/run_single.py`: single-instance experiment runner.
- `src/validate_solution_fast.py`: optimized validator for large instances.
- `src/official_solution_validator.py`: the original TUWEL validator copied into the package.

## 6. Benchmark results

All 20 benchmark instances were solved and a JSON solution file was produced for every instance in the `results/` folder. The final solutions were checked using the optimized validator. The original TUWEL validator is also included for compatibility.

The selected objective values are shown in the table in this report. The detailed variant comparison is available in `experiments/results_table.csv`, and the final selected solutions are summarized in `experiments/selected_solutions_summary.csv`.

## 7. Discussion

The experiments show that the calendar-oriented variant is robust for most instances because it directly reasons about feasible start windows and resource availability. The setup-aware sequence variant is useful on small cases and helps demonstrate an alternative modeling perspective, but it can be less robust on large industrial instances where resource windows dominate feasibility.

The large instances show why the problem is difficult: even if many jobs are individually feasible, ordering decisions can make later resource-constrained jobs impossible if their predecessors or machine sequences are delayed too much. To handle this, the final implementation includes resource-window propagation and resource-closure prioritization. This is especially important for instances with hundreds of jobs and many resources.

## 8. Reproducibility

To reproduce the final experiment table:

```bash
pip install -r requirements.txt
python src/run_experiments.py --instances instances --results results --experiments experiments --time-limit 2 --variants time_indexed sequence_improved
```

To validate a solution:

```bash
python src/validate_solution_fast.py instances/PSSAI_PMS_j10_m3_r0_1.json results/PSSAI_PMS_j10_m3_r0_1.solution.json
```

## 9. Conclusion

The submitted package contains a complete solution for Topic A. It includes a CP-SAT model, multiple model/search variants, benchmark experiments, validated solution JSON files for all 20 instances, and reproducibility scripts. The strongest final strategy is a hybrid of CP modeling ideas and resource-window-aware constructive search, which gives feasible schedules across all provided benchmark instances.
