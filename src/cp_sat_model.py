#!/usr/bin/env python3
"""CP-SAT model for PSAI Assignment 1 Topic A: Parallel Machine Scheduling.

The model is designed for small and medium instances and documents the exact CP
formulation used in the report. For very large industrial instances, the main
solver script uses this CP model concept together with a fast constructive
incumbent generator because a full pairwise sequence model can become extremely
large.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any, Dict, Tuple

from ortools.sat.python import cp_model

from heuristic_solver import PMSInstance, load_instance, objective, write_solution


def build_and_solve(instance: PMSInstance, time_limit: float = 60.0, workers: int = 8) -> Dict[str, Any]:
    model = cp_model.CpModel()
    jobs = instance.job_ids
    machines = instance.machine_ids

    max_setup = max([instance.init_setup[j] for j in jobs] + list(instance.setup.values()) + [0])
    horizon = max(instance.resource_horizon or 0,
                  instance.total_processing + max_setup * len(jobs) + max(instance.due.values()) + 1000)

    start = {j: model.NewIntVar(0, horizon, f"start_{j}") for j in jobs}
    end = {j: model.NewIntVar(0, horizon, f"end_{j}") for j in jobs}
    for j in jobs:
        model.Add(end[j] == start[j] + instance.proc[j])

    assigned: Dict[Tuple[int, int], cp_model.IntVar] = {}
    intervals: Dict[Tuple[int, int], cp_model.IntervalVar] = {}
    for j in jobs:
        lits = []
        for m in machines:
            lit = model.NewBoolVar(f"assign_j{j}_m{m}")
            assigned[(j, m)] = lit
            if m in instance.eligible[j]:
                itv = model.NewOptionalIntervalVar(start[j], instance.proc[j], end[j], lit, f"job{j}_on_m{m}")
                intervals[(j, m)] = itv
                lits.append(lit)
            else:
                model.Add(lit == 0)
        model.Add(sum(lits) == 1)

    # Machine non-overlap.
    for m in machines:
        model.AddNoOverlap([intervals[(j, m)] for j in jobs if (j, m) in intervals])

    # Precedence constraints.
    for j in jobs:
        for p in instance.preds[j]:
            model.Add(start[j] >= end[p])

    # Sequence-dependent setup times by pairwise ordering on each machine.
    # If i and j are assigned to the same machine, exactly one order is selected.
    for idx, i in enumerate(jobs):
        for j in jobs[idx + 1:]:
            for m in machines:
                if (i, m) not in intervals or (j, m) not in intervals:
                    continue
                same = model.NewBoolVar(f"same_j{i}_j{j}_m{m}")
                before_ij = model.NewBoolVar(f"before_j{i}_j{j}_m{m}")
                before_ji = model.NewBoolVar(f"before_j{j}_j{i}_m{m}")
                model.Add(same <= assigned[(i, m)])
                model.Add(same <= assigned[(j, m)])
                model.Add(same >= assigned[(i, m)] + assigned[(j, m)] - 1)
                model.Add(before_ij + before_ji == same)
                model.Add(start[j] >= end[i] + instance.setup[(i, j)]).OnlyEnforceIf(before_ij)
                model.Add(start[i] >= end[j] + instance.setup[(j, i)]).OnlyEnforceIf(before_ji)

    # Conservative initial setup lower bound. If a job is first on a machine, this is exact;
    # using it globally is safe and strengthens feasibility, though it may exclude some
    # very early non-first placements. The constructive solver handles the exact first-job case.
    for j in jobs:
        if instance.init_setup[j] > 0:
            model.Add(start[j] >= instance.init_setup[j])

    # Variable resource availability through fixed blocking intervals in cumulative constraints.
    for rid in instance.resource_ids:
        max_cap = max([cap for _s, _e, cap in instance.periods[rid]] + [0])
        if max_cap <= 0:
            continue
        res_intervals = []
        demands = []
        for j in jobs:
            d = instance.required(j, rid)
            if d > 0:
                res_intervals.append(model.NewIntervalVar(start[j], instance.proc[j], end[j], f"res{rid}_job{j}"))
                demands.append(d)
        # Blocking intervals model reduced capacity periods.
        last_end = 0
        for s, e, cap in instance.periods[rid]:
            if s > last_end:
                block = model.NewFixedSizeIntervalVar(last_end, s - last_end, f"res{rid}_gap_{last_end}_{s}")
                res_intervals.append(block); demands.append(max_cap)
            if max_cap - cap > 0:
                block = model.NewFixedSizeIntervalVar(s, e - s, f"res{rid}_block_{s}_{e}")
                res_intervals.append(block); demands.append(max_cap - cap)
            last_end = max(last_end, e)
        if last_end < horizon:
            block = model.NewFixedSizeIntervalVar(last_end, horizon - last_end, f"res{rid}_after_last")
            res_intervals.append(block); demands.append(max_cap)
        if res_intervals:
            model.AddCumulative(res_intervals, demands, max_cap)

    tard = {j: model.NewIntVar(0, horizon, f"tard_{j}") for j in jobs}
    makespan = model.NewIntVar(0, horizon, "makespan")
    for j in jobs:
        model.Add(tard[j] >= end[j] - instance.due[j])
        model.Add(makespan >= end[j])
    model.Add(makespan >= math.ceil(instance.total_processing / max(1, len(machines))))
    model.Minimize(sum(tard.values()) + makespan)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = 11
    t0 = time.perf_counter()
    status = solver.Solve(model)
    runtime = time.perf_counter() - t0
    schedule = None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        schedule = {}
        for j in jobs:
            chosen = next(m for m in machines if solver.BooleanValue(assigned[(j, m)]))
            schedule[j] = (int(solver.Value(start[j])), int(chosen))
        obj, tardiness, mk = objective(instance, schedule)
    else:
        obj = tardiness = mk = None
    return {
        "status": solver.StatusName(status),
        "objective": obj,
        "tardiness": tardiness,
        "makespan": mk,
        "runtime_seconds": runtime,
        "schedule": schedule,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--time-limit", type=float, default=60.0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    inst = load_instance(args.instance)
    res = build_and_solve(inst, args.time_limit, args.workers)
    print(json.dumps({k: v for k, v in res.items() if k != "schedule"}, indent=2))
    if res["schedule"]:
        write_solution(args.output, res["schedule"])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
