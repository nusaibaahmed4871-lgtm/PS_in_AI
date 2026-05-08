#!/usr/bin/env python3
"""
Classic CP-style backtracking model for Parallel Machine Scheduling.

This is not CP-SAT. It is a normal constraint-programming style search:
- variables are scheduling decisions: job, machine, start time
- constraints are checked during search
- branch-and-bound is used to improve the objective
- a heuristic solution is used as the first incumbent
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from heuristic_solver import (
    PMSInstance,
    ResourceProfile,
    candidate_for,
    load_instance,
    objective,
    solve_heuristic,
    validate_internal,
    write_solution,
)

Schedule = Dict[int, Tuple[int, int]]


def hard_time_limit(inst: PMSInstance) -> int:
    max_setup = max(
        [inst.init_setup[j] for j in inst.job_ids]
        + list(inst.setup.values())
        + [0]
    )

    limit = max(
        inst.resource_horizon or 0,
        inst.total_processing + max_setup * len(inst.job_ids) + max(inst.due.values()) + 10000,
    )

    if inst.resource_horizon:
        limit = max(
            limit,
            inst.resource_horizon + inst.total_processing + max_setup * len(inst.job_ids),
        )

    return int(limit)


def copy_profile(profile: ResourceProfile) -> ResourceProfile:
    new_profile = ResourceProfile(profile.inst)
    new_profile.usage = {
        rid: list(values)
        for rid, values in profile.usage.items()
    }
    return new_profile


def partial_lower_bound(inst: PMSInstance, schedule: Schedule) -> int:
    """
    Safe lower bound for branch-and-bound.

    Scheduled tardiness and current makespan cannot decrease later.
    Future jobs can only add more tardiness or increase makespan.
    """
    if not schedule:
        return 0

    tardiness = 0
    makespan = 0

    for j, (start, _machine) in schedule.items():
        end = start + inst.proc[j]
        tardiness += max(0, end - inst.due[j])
        makespan = max(makespan, end)

    return tardiness + makespan


def ready_jobs(inst: PMSInstance, remaining: set[int], done: set[int]) -> List[int]:
    """
    Jobs whose predecessors have already been scheduled.
    """
    ready = [
        j for j in remaining
        if all(p in done for p in inst.preds[j])
    ]

    # Most constrained / urgent jobs first.
    ready.sort(
        key=lambda j: (
            len(inst.eligible[j]),
            inst.latest_chain_start.get(j, 10**12),
            inst.latest_resource_start.get(j, 10**12),
            inst.due[j],
            -inst.critical_tail[j],
            j,
        )
    )

    return ready


def generate_candidates(
    inst: PMSInstance,
    profile: ResourceProfile,
    machine_seq: Dict[int, List[int]],
    schedule: Schedule,
    remaining: set[int],
    done: set[int],
    limit: int,
    branch_width: int,
):
    """
    Generate feasible CP branches.

    A branch means:
    assign one ready job to one eligible machine at its earliest feasible start.
    """
    candidates = []

    for j in ready_jobs(inst, remaining, done):
        for m in inst.eligible[j]:
            cand = candidate_for(
                inst=inst,
                profile=profile,
                machine_seq=machine_seq,
                schedule=schedule,
                jid=j,
                mid=m,
                hard_limit=limit,
                strategy="sequence_improved",
            )

            if cand is not None:
                candidates.append(cand)

    # Prefer branches that look promising.
    candidates.sort(
        key=lambda c: (
            c.score,
            c.start,
            c.end,
            inst.due[c.job],
            c.job,
            c.machine,
        )
    )

    return candidates[:branch_width]


def solve_classic_cp(
    inst: PMSInstance,
    time_limit: float = 20.0,
    seed: int = 11,
    branch_width: Optional[int] = None,
    max_nodes: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Classic CP-style solver.

    It starts with a heuristic incumbent, then explores alternative feasible
    scheduling decisions using branch-and-bound.
    """
    start_clock = time.perf_counter()

    n_jobs = len(inst.job_ids)

    if branch_width is None:
        if n_jobs <= 20:
            branch_width = 12
        elif n_jobs <= 50:
            branch_width = 8
        elif n_jobs <= 100:
            branch_width = 5
        else:
            branch_width = 3

    if max_nodes is None:
        if n_jobs <= 20:
            max_nodes = 20000
        elif n_jobs <= 50:
            max_nodes = 8000
        elif n_jobs <= 100:
            max_nodes = 3000
        else:
            max_nodes = 1000

    limit = hard_time_limit(inst)

    # First incumbent from the best existing constructive heuristic.
    incumbent = solve_heuristic(
        inst,
        variant="sequence_improved",
        time_limit=min(2.0, max(0.5, time_limit * 0.2)),
        seed=seed,
    )

    best_schedule: Optional[Schedule] = None
    best_obj_tuple: Optional[Tuple[int, int, int]] = None
    best_source = "none"

    if incumbent["schedule"] and validate_internal(inst, incumbent["schedule"]):
        best_schedule = incumbent["schedule"]
        best_obj_tuple = objective(inst, best_schedule)
        best_source = "initial_sequence_improved"

    nodes = 0
    pruned = 0

    def dfs(
        schedule: Schedule,
        machine_seq: Dict[int, List[int]],
        profile: ResourceProfile,
        remaining: set[int],
        done: set[int],
    ) -> None:
        nonlocal nodes, pruned, best_schedule, best_obj_tuple, best_source

        if time.perf_counter() - start_clock >= time_limit:
            return

        if nodes >= max_nodes:
            return

        nodes += 1

        lb = partial_lower_bound(inst, schedule)

        if best_obj_tuple is not None and lb >= best_obj_tuple[0]:
            pruned += 1
            return

        if not remaining:
            if validate_internal(inst, schedule):
                obj_tuple = objective(inst, schedule)

                if best_obj_tuple is None or obj_tuple[0] < best_obj_tuple[0]:
                    best_obj_tuple = obj_tuple
                    best_schedule = dict(schedule)
                    best_source = "classic_cp_search"

            return

        candidates = generate_candidates(
            inst=inst,
            profile=profile,
            machine_seq=machine_seq,
            schedule=schedule,
            remaining=remaining,
            done=done,
            limit=limit,
            branch_width=branch_width,
        )

        if not candidates:
            return

        for cand in candidates:
            if time.perf_counter() - start_clock >= time_limit:
                return

            new_schedule = dict(schedule)
            new_schedule[cand.job] = (cand.start, cand.machine)

            new_machine_seq = {
                m: list(seq)
                for m, seq in machine_seq.items()
            }
            new_machine_seq[cand.machine].append(cand.job)

            new_profile = copy_profile(profile)
            new_profile.add_job(cand.job, cand.start)

            new_remaining = set(remaining)
            new_remaining.remove(cand.job)

            new_done = set(done)
            new_done.add(cand.job)

            dfs(
                schedule=new_schedule,
                machine_seq=new_machine_seq,
                profile=new_profile,
                remaining=new_remaining,
                done=new_done,
            )

    empty_schedule: Schedule = {}
    empty_machine_seq = {m: [] for m in inst.machine_ids}
    empty_profile = ResourceProfile(inst)

    dfs(
        schedule=empty_schedule,
        machine_seq=empty_machine_seq,
        profile=empty_profile,
        remaining=set(inst.job_ids),
        done=set(),
    )

    runtime = time.perf_counter() - start_clock

    if best_schedule is None or best_obj_tuple is None:
        return {
            "status": "NO_SOLUTION",
            "objective": None,
            "tardiness": None,
            "makespan": None,
            "runtime_seconds": runtime,
            "schedule": None,
            "nodes": nodes,
            "pruned": pruned,
            "best_source": best_source,
        }

    return {
        "status": "FEASIBLE",
        "objective": best_obj_tuple[0],
        "tardiness": best_obj_tuple[1],
        "makespan": best_obj_tuple[2],
        "runtime_seconds": runtime,
        "schedule": best_schedule,
        "nodes": nodes,
        "pruned": pruned,
        "best_source": best_source,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--time-limit", type=float, default=20.0)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--branch-width", type=int, default=None)
    parser.add_argument("--max-nodes", type=int, default=None)

    args = parser.parse_args()

    inst = load_instance(args.instance)

    result = solve_classic_cp(
        inst=inst,
        time_limit=args.time_limit,
        seed=args.seed,
        branch_width=args.branch_width,
        max_nodes=args.max_nodes,
    )

    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "schedule"},
            indent=2,
        )
    )

    if result["schedule"]:
        write_solution(args.output, result["schedule"])
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())