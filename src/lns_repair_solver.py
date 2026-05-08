#!/usr/bin/env python3
"""
Large Neighborhood Search / Repair solver for Parallel Machine Scheduling.

Idea:
1. Build an initial feasible schedule using heuristic_solver.py.
2. Select a neighborhood of jobs to "release" from the schedule.
3. Keep all other jobs fixed.
4. Reinsert released jobs using CP-style constraint checking:
   - precedence constraints
   - machine eligibility
   - setup times
   - no overlap on machines
   - cumulative resources
5. Keep the best improved schedule found within the time limit.

This model fits the course because it is a hybrid method:
constructive heuristic + local-search-style neighborhood repair + CP feasibility checks.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any

from heuristic_solver import (
    PMSInstance,
    ResourceProfile,
    load_instance,
    objective,
    solve_heuristic,
    validate_internal,
    write_solution,
)


Schedule = Dict[int, Tuple[int, int]]


@dataclass(frozen=True)
class InsertionCandidate:
    job: int
    machine: int
    start: int
    position: int
    score: Tuple[float, ...]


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


def build_machine_sequences(inst: PMSInstance, schedule: Schedule) -> Dict[int, List[int]]:
    machine_seq: Dict[int, List[int]] = {m: [] for m in inst.machine_ids}

    for m in inst.machine_ids:
        jobs_on_machine = [
            (start, job)
            for job, (start, machine) in schedule.items()
            if machine == m
        ]
        jobs_on_machine.sort()
        machine_seq[m] = [job for _start, job in jobs_on_machine]

    return machine_seq


def build_resource_profile(inst: PMSInstance, schedule: Schedule) -> ResourceProfile:
    profile = ResourceProfile(inst)

    for job in sorted(schedule, key=lambda j: schedule[j][0]):
        start, _machine = schedule[job]
        profile.add_job(job, start)

    return profile


def successor_upper_bound(
    inst: PMSInstance,
    job: int,
    partial_schedule: Schedule,
) -> int:
    """
    If a successor is already fixed/scheduled, this job must finish before it.
    Returns latest allowed start.
    """
    upper = 10**18

    for succ in inst.succs.get(job, []):
        if succ in partial_schedule:
            succ_start, _ = partial_schedule[succ]
            upper = min(upper, succ_start - inst.proc[job])

    return int(upper)


def predecessor_lower_bound(
    inst: PMSInstance,
    job: int,
    partial_schedule: Schedule,
) -> Optional[int]:
    """
    Returns earliest start allowed by already scheduled predecessors.
    If a predecessor is not yet scheduled, job is not ready.
    """
    lower = 0

    for pred in inst.preds[job]:
        if pred not in partial_schedule:
            return None

        pred_start, _ = partial_schedule[pred]
        lower = max(lower, pred_start + inst.proc[pred])

    return lower


def find_best_insertion_for_job(
    inst: PMSInstance,
    job: int,
    machine: int,
    partial_schedule: Schedule,
    machine_seq: Dict[int, List[int]],
    profile: ResourceProfile,
    incumbent: Schedule,
    hard_limit: int,
) -> Optional[InsertionCandidate]:
    """
    Try inserting job into every possible position on one machine.
    Returns the best feasible insertion candidate.
    """
    if machine not in inst.eligible[job]:
        return None

    pred_lb = predecessor_lower_bound(inst, job, partial_schedule)
    if pred_lb is None:
        return None

    succ_ub = successor_upper_bound(inst, job, partial_schedule)

    seq = machine_seq[machine]
    best: Optional[InsertionCandidate] = None

    for pos in range(len(seq) + 1):
        prev_job = seq[pos - 1] if pos > 0 else None
        next_job = seq[pos] if pos < len(seq) else None

        lower = pred_lb

        if prev_job is None:
            setup_before = inst.init_setup[job]
            lower = max(lower, setup_before)
        else:
            setup_before = inst.setup[(prev_job, job)]
            prev_start, _ = partial_schedule[prev_job]
            lower = max(lower, prev_start + inst.proc[prev_job] + setup_before)

        upper = hard_limit - inst.proc[job]
        upper = min(upper, succ_ub)

        if next_job is not None:
            next_start, _ = partial_schedule[next_job]
            setup_after = inst.setup[(job, next_job)]
            upper = min(upper, next_start - setup_after - inst.proc[job])
        else:
            setup_after = 0

        if lower > upper:
            continue

        start = profile.earliest_feasible(job, lower, hard_limit)

        if start is None:
            continue

        if start > upper:
            continue

        end = start + inst.proc[job]
        tardiness = max(0, end - inst.due[job])
        displacement = abs(start - incumbent[job][0]) if job in incumbent else 0
        setup_cost = setup_before + setup_after
        pressure = end + inst.critical_tail[job] - inst.due[job]

        score = (
            tardiness,
            max(0, pressure),
            displacement,
            end,
            setup_cost,
            job,
            machine,
            pos,
        )

        cand = InsertionCandidate(
            job=job,
            machine=machine,
            start=start,
            position=pos,
            score=score,
        )

        if best is None or cand.score < best.score:
            best = cand

    return best


def insert_job(
    job: int,
    machine: int,
    start: int,
    position: int,
    partial_schedule: Schedule,
    machine_seq: Dict[int, List[int]],
    profile: ResourceProfile,
) -> None:
    partial_schedule[job] = (start, machine)
    machine_seq[machine].insert(position, job)
    profile.add_job(job, start)


def repair_neighborhood(
    inst: PMSInstance,
    incumbent: Schedule,
    released_jobs: Set[int],
    hard_limit: int,
) -> Optional[Schedule]:
    """
    Keep non-released jobs fixed. Reinsert released jobs one by one.
    """
    fixed_jobs = set(inst.job_ids) - set(released_jobs)

    partial_schedule: Schedule = {
        job: incumbent[job]
        for job in fixed_jobs
    }

    machine_seq = build_machine_sequences(inst, partial_schedule)
    profile = build_resource_profile(inst, partial_schedule)

    remaining = set(released_jobs)

    while remaining:
        ready = [
            job
            for job in remaining
            if all(pred in partial_schedule for pred in inst.preds[job])
        ]

        if not ready:
            return None

        all_candidates: List[InsertionCandidate] = []

        # More urgent and constrained jobs first.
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

        for job in ready:
            for machine in inst.eligible[job]:
                cand = find_best_insertion_for_job(
                    inst=inst,
                    job=job,
                    machine=machine,
                    partial_schedule=partial_schedule,
                    machine_seq=machine_seq,
                    profile=profile,
                    incumbent=incumbent,
                    hard_limit=hard_limit,
                )

                if cand is not None:
                    all_candidates.append(cand)

        if not all_candidates:
            return None

        all_candidates.sort(key=lambda c: c.score)
        chosen = all_candidates[0]

        insert_job(
            job=chosen.job,
            machine=chosen.machine,
            start=chosen.start,
            position=chosen.position,
            partial_schedule=partial_schedule,
            machine_seq=machine_seq,
            profile=profile,
        )

        remaining.remove(chosen.job)

    if validate_internal(inst, partial_schedule):
        return partial_schedule

    return None


def choose_released_jobs(
    inst: PMSInstance,
    incumbent: Schedule,
    rng: random.Random,
    neighborhood_size: int,
    iteration: int,
) -> Set[int]:
    """
    Select jobs for the LNS neighborhood.

    We prefer:
    - tardy jobs
    - jobs around tardy jobs on the same machine
    - predecessors/successors of selected jobs
    - random jobs for diversification
    """
    released: Set[int] = set()

    tardy_jobs = []
    for job in inst.job_ids:
        start, _machine = incumbent[job]
        end = start + inst.proc[job]
        tard = max(0, end - inst.due[job])

        if tard > 0:
            tardy_jobs.append((tard, job))

    tardy_jobs.sort(reverse=True)

    # Start with the worst tardy jobs.
    for _tard, job in tardy_jobs[: max(1, neighborhood_size // 2)]:
        released.add(job)

    machine_seq = build_machine_sequences(inst, incumbent)

    # Add neighbors on the same machine because setup-time improvements often
    # happen by changing local order.
    for job in list(released):
        _start, machine = incumbent[job]
        seq = machine_seq[machine]

        if job in seq:
            idx = seq.index(job)

            if idx > 0:
                released.add(seq[idx - 1])

            if idx + 1 < len(seq):
                released.add(seq[idx + 1])

    # Add predecessors and successors to avoid repair being too constrained.
    for job in list(released):
        for pred in inst.preds[job]:
            released.add(pred)

        for succ in inst.succs.get(job, []):
            released.add(succ)

    # Diversification: if too few jobs are selected, add random jobs.
    all_jobs = list(inst.job_ids)
    rng.shuffle(all_jobs)

    for job in all_jobs:
        if len(released) >= neighborhood_size:
            break
        released.add(job)

    # Periodic diversification: every few iterations, release a different pattern.
    if iteration % 5 == 0:
        for job in inst.job_ids:
            if len(released) >= neighborhood_size:
                break
            if job % 3 == iteration % 3:
                released.add(job)

    # Keep size controlled.
    if len(released) > neighborhood_size:
        released = set(rng.sample(list(released), neighborhood_size))

    return released


def solve_lns_repair(
    inst: PMSInstance,
    initial_variant: str = "sequence_improved",
    time_limit: float = 20.0,
    seed: int = 11,
    neighborhood_size: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Run heuristic + LNS repair search.
    """
    start_clock = time.perf_counter()
    rng = random.Random(seed)

    initial = solve_heuristic(
        inst,
        variant=initial_variant,
        time_limit=min(3.0, max(1.0, time_limit * 0.2)),
        seed=seed,
    )

    if not initial.get("schedule"):
        return {
            "status": "NO_SOLUTION",
            "objective": None,
            "tardiness": None,
            "makespan": None,
            "runtime_seconds": time.perf_counter() - start_clock,
            "schedule": None,
            "initial_variant": initial_variant,
            "iterations": 0,
            "improvements": 0,
        }

    incumbent: Schedule = initial["schedule"]

    if not validate_internal(inst, incumbent):
        return {
            "status": "INVALID_INITIAL",
            "objective": None,
            "tardiness": None,
            "makespan": None,
            "runtime_seconds": time.perf_counter() - start_clock,
            "schedule": None,
            "initial_variant": initial_variant,
            "iterations": 0,
            "improvements": 0,
        }

    best_schedule = dict(incumbent)
    best_obj = objective(inst, best_schedule)

    n_jobs = len(inst.job_ids)

    if neighborhood_size is None:
        if n_jobs <= 20:
            neighborhood_size = 6
        elif n_jobs <= 50:
            neighborhood_size = 10
        elif n_jobs <= 100:
            neighborhood_size = 14
        else:
            neighborhood_size = 18

    hard_limit = hard_time_limit(inst)

    iterations = 0
    improvements = 0

    while time.perf_counter() - start_clock < time_limit:
        iterations += 1

        # Slightly change neighborhood size over time.
        dynamic_size = min(
            n_jobs,
            max(2, neighborhood_size + (iterations % 4) - 1)
        )

        released = choose_released_jobs(
            inst=inst,
            incumbent=best_schedule,
            rng=rng,
            neighborhood_size=dynamic_size,
            iteration=iterations,
        )

        repaired = repair_neighborhood(
            inst=inst,
            incumbent=best_schedule,
            released_jobs=released,
            hard_limit=hard_limit,
        )

        if repaired is None:
            continue

        if not validate_internal(inst, repaired):
            continue

        repaired_obj = objective(inst, repaired)

        if repaired_obj[0] < best_obj[0]:
            best_schedule = repaired
            best_obj = repaired_obj
            improvements += 1

    runtime = time.perf_counter() - start_clock

    return {
        "status": "FEASIBLE",
        "objective": best_obj[0],
        "tardiness": best_obj[1],
        "makespan": best_obj[2],
        "runtime_seconds": runtime,
        "schedule": best_schedule,
        "initial_variant": initial_variant,
        "initial_objective": initial.get("objective"),
        "iterations": iterations,
        "improvements": improvements,
        "neighborhood_size": neighborhood_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--time-limit", type=float, default=20.0)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--initial-variant", default="sequence_improved")
    parser.add_argument("--neighborhood-size", type=int, default=None)

    args = parser.parse_args()

    inst = load_instance(args.instance)

    result = solve_lns_repair(
        inst=inst,
        initial_variant=args.initial_variant,
        time_limit=args.time_limit,
        seed=args.seed,
        neighborhood_size=args.neighborhood_size,
    )

    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "schedule"},
            indent=2,
        )
    )

    if result.get("schedule"):
        write_solution(args.output, result["schedule"])
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
