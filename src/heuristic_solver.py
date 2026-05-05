#!/usr/bin/env python3
"""Constructive and GRASP-style solver for PSAI Assignment 1 Topic A.

This file creates feasible schedules for the TUWEL Parallel Machine Scheduling
instances. It is used as a robust incumbent generator and as a fallback for
large instances when the CP-SAT model reaches its time limit before returning a
solution.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


@dataclass(frozen=True)
class Candidate:
    job: int
    machine: int
    start: int
    end: int
    score: Tuple[float, ...]


class PMSInstance:
    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.jobs = {int(j["Id"]): j for j in data["Jobs"]}
        self.job_ids = sorted(self.jobs)
        self.machine_ids = [int(m["Id"]) for m in data["Machines"]]
        self.resources = {int(r["Id"]): r for r in data.get("Resources", [])}
        self.resource_ids = sorted(self.resources)
        self.proc = {j: int(self.jobs[j]["ProcessingTime"]) for j in self.job_ids}
        self.due = {j: int(self.jobs[j]["DueTime"]) for j in self.job_ids}
        self.eligible = {j: [int(m) for m in self.jobs[j]["EligibleMachineIds"]] for j in self.job_ids}
        self.preds = {j: [int(p) for p in self.jobs[j].get("PrecedenceJobIds", [])] for j in self.job_ids}
        self.succs = {j: [] for j in self.job_ids}
        for j, ps in self.preds.items():
            for p in ps:
                self.succs.setdefault(p, []).append(j)
        self.init_setup = {j: int(self.jobs[j].get("InitialSetupTime", 0)) for j in self.job_ids}
        self.setup = {}
        for j in self.job_ids:
            arr = self.jobs[j].get("JobSetupTimes", [])
            for pred in self.job_ids:
                self.setup[(pred, j)] = int(arr[pred - 1]) if 0 <= pred - 1 < len(arr) else 0
        self.demands: Dict[int, Dict[int, int]] = {j: {} for j in self.job_ids}
        for j in self.job_ids:
            for req in self.jobs[j].get("RequiredResources", []):
                self.demands[j][int(req["ResourceId"])] = int(req["Capacity"])
        self.periods: Dict[int, List[Tuple[int, int, int]]] = {}
        self.period_starts: Dict[int, List[int]] = {}
        self.period_ends: Dict[int, List[int]] = {}
        for rid, r in self.resources.items():
            periods = [(int(p["Start"]), int(p["End"]), int(p["Capacity"])) for p in r.get("AvailabilityPeriods", [])]
            periods.sort()
            self.periods[rid] = periods
            self.period_starts[rid] = [p[0] for p in periods]
            self.period_ends[rid] = [p[1] for p in periods]
        self.resource_horizon = max([p[1] for periods in self.periods.values() for p in periods] or [0])
        self.total_processing = sum(self.proc.values())
        self.critical_tail = self._compute_critical_tails()
        self.start_windows = self._compute_start_windows()
        self.latest_resource_start = {j: (self.start_windows[j][-1][1] if self.start_windows.get(j) else 10**12) for j in self.job_ids}
        self.latest_chain_start = self._compute_latest_chain_starts()
        self.resource_closure = self._compute_resource_closure()

    def capacity_at(self, rid: int, t: int) -> int:
        periods = self.periods.get(rid, [])
        starts = self.period_starts.get(rid, [])
        idx = bisect.bisect_right(starts, t) - 1
        if idx < 0:
            return 0
        s, e, c = periods[idx]
        return c if s <= t < e else 0

    def required(self, jid: int, rid: int) -> int:
        return self.demands.get(jid, {}).get(rid, 0)

    def _compute_start_windows(self) -> Dict[int, List[Tuple[int, int]]]:
        """For each job, compute resource-calendar feasible start intervals.

        Interval (a, b) means every integer start s with a <= s <= b can process
        the job without violating base resource capacities, ignoring other jobs.
        This is exact for globally serial schedules and a useful lower-level filter
        for parallel constructive schedules.
        """
        INF = 10**12
        windows: Dict[int, List[Tuple[int, int]]] = {}
        for j in self.job_ids:
            p = self.proc[j]
            cur = [(0, INF)]
            for rid, demand in self.demands.get(j, {}).items():
                good: List[Tuple[int, int]] = []
                run_start = None
                run_end = None
                for s, e, cap in self.periods.get(rid, []):
                    if cap >= demand:
                        if run_start is None:
                            run_start, run_end = s, e
                        elif s <= run_end:
                            run_end = max(run_end, e)
                        else:
                            good.append((run_start, run_end))
                            run_start, run_end = s, e
                    else:
                        if run_start is not None:
                            good.append((run_start, run_end))
                            run_start = run_end = None
                if run_start is not None:
                    good.append((run_start, run_end))
                starts = [(a, b - p) for a, b in good if b - a >= p]
                # Intersect current start intervals with this resource's start intervals.
                nxt: List[Tuple[int, int]] = []
                i = k = 0
                while i < len(cur) and k < len(starts):
                    a1, b1 = cur[i]
                    a2, b2 = starts[k]
                    a, b = max(a1, a2), min(b1, b2)
                    if a <= b:
                        nxt.append((a, b))
                    if b1 < b2:
                        i += 1
                    else:
                        k += 1
                cur = nxt
                if not cur:
                    break
            windows[j] = cur
        return windows

    def _compute_resource_closure(self) -> set[int]:
        """Jobs that consume resources or are predecessors of such jobs."""
        closure = {j for j in self.job_ids if self.demands.get(j)}
        changed = True
        while changed:
            changed = False
            for j in self.job_ids:
                if j not in closure and any(s in closure for s in self.succs.get(j, [])):
                    closure.add(j)
                    changed = True
        return closure

    def _compute_latest_chain_starts(self) -> Dict[int, int]:
        """Backward propagation of latest feasible starts through precedences."""
        memo: Dict[int, int] = {}
        INF = 10**12
        def dfs(j: int) -> int:
            if j in memo:
                return memo[j]
            latest = self.latest_resource_start.get(j, INF)
            for s in self.succs.get(j, []):
                # j must finish before s can start.
                latest = min(latest, dfs(s) - self.proc[j])
            memo[j] = latest
            return latest
        for j in self.job_ids:
            dfs(j)
        return memo

    def _compute_critical_tails(self) -> Dict[int, int]:
        memo: Dict[int, int] = {}
        def dfs(j: int) -> int:
            if j in memo:
                return memo[j]
            if not self.succs.get(j):
                memo[j] = self.proc[j]
            else:
                memo[j] = self.proc[j] + max(dfs(s) for s in self.succs[j])
            return memo[j]
        for j in self.job_ids:
            dfs(j)
        return memo


def load_instance(path: str | Path) -> PMSInstance:
    with open(path, "r", encoding="utf-8") as f:
        return PMSInstance(json.load(f))


def objective(inst: PMSInstance, schedule: Dict[int, Tuple[int, int]]) -> Tuple[int, int, int]:
    tard = 0
    makespan = 0
    for j in inst.job_ids:
        s, _m = schedule[j]
        e = s + inst.proc[j]
        tard += max(0, e - inst.due[j])
        makespan = max(makespan, e)
    return tard + makespan, tard, makespan


class ResourceProfile:
    def __init__(self, inst: PMSInstance):
        self.inst = inst
        self.usage: Dict[int, List[Tuple[int, int, int, int]]] = {rid: [] for rid in inst.resource_ids}

    def add_job(self, jid: int, start: int) -> None:
        end = start + self.inst.proc[jid]
        for rid, cap in self.inst.demands.get(jid, {}).items():
            if cap:
                self.usage.setdefault(rid, []).append((start, end, cap, jid))

    def _overlapping_usage(self, rid: int, start: int, end: int) -> List[Tuple[int, int, int, int]]:
        return [u for u in self.usage.get(rid, []) if u[0] < end and start < u[1]]

    def feasible_or_next(self, jid: int, start: int) -> Tuple[bool, int]:
        """Return (True, start) if resource-feasible, otherwise a safe later time.

        The check is exact for the current set of already scheduled jobs because it
        scans all breakpoints at which base capacity or used capacity can change.
        """
        p = self.inst.proc[jid]
        if not self.inst.demands.get(jid):
            return True, start
        end = start + p
        next_time = start + 1
        for rid, demand in self.inst.demands[jid].items():
            if demand <= 0:
                continue
            # If the job would run beyond the last available period for a required
            # resource, shift will not help unless start is moved earlier; report a
            # large next time so the caller can stop.
            periods = self.inst.periods.get(rid, [])
            if not periods:
                return False, 10**18
            breakpoints = {start, end}
            for s, e, _c in periods:
                if start < s < end:
                    breakpoints.add(s)
                if start < e < end:
                    breakpoints.add(e)
            overlaps = self._overlapping_usage(rid, start, end)
            for os, oe, _c, _j in overlaps:
                if start < os < end:
                    breakpoints.add(os)
                if start < oe < end:
                    breakpoints.add(oe)
            pts = sorted(breakpoints)
            for a, b in zip(pts, pts[1:]):
                if a >= b:
                    continue
                base = self.inst.capacity_at(rid, a)
                used = sum(c for os, oe, c, _j in overlaps if os <= a < oe)
                if base - used < demand:
                    # Move to the end of the conflicting constant segment. This is
                    # safe because no capacity state changes before b.
                    return False, max(next_time, b)
        return True, start

    def earliest_feasible(self, jid: int, lower_bound: int, hard_limit: int) -> Optional[int]:
        t = int(max(0, lower_bound))
        p = self.inst.proc[jid]
        max_iter = 5000
        it = 0
        if self.inst.demands.get(jid) and self.inst.resource_horizon:
            hard_limit = min(hard_limit, self.inst.resource_horizon)

        def next_calendar_start(lb: int) -> Optional[int]:
            if not self.inst.demands.get(jid):
                return lb if lb + p <= hard_limit else None
            for a, b in self.inst.start_windows.get(jid, []):
                if b < lb:
                    continue
                s = max(lb, a)
                if s <= b and s + p <= hard_limit:
                    return int(s)
            return None

        while it < max_iter:
            base_t = next_calendar_start(t)
            if base_t is None:
                return None
            ok, nxt = self.feasible_or_next(jid, base_t)
            if ok:
                return base_t
            t = max(nxt, base_t + 1)
            it += 1
        return None


def validate_internal(inst: PMSInstance, schedule: Dict[int, Tuple[int, int]], verbose: bool = False) -> bool:
    ok = True
    # All jobs scheduled exactly once.
    if set(schedule) != set(inst.job_ids):
        if verbose:
            print("Missing/extra jobs", set(inst.job_ids) - set(schedule), set(schedule) - set(inst.job_ids))
        ok = False
    # Eligibility.
    for j, (s, m) in schedule.items():
        if m not in inst.eligible[j] or s < 0:
            if verbose:
                print("Eligibility/start violation", j, s, m)
            ok = False
    # Non-overlap and setup on each machine.
    for m in inst.machine_ids:
        jobs = sorted([(s, j) for j, (s, mm) in schedule.items() if mm == m])
        if jobs:
            first_s, first_j = jobs[0]
            if first_s < inst.init_setup[first_j]:
                if verbose:
                    print("Initial setup violation", first_j, first_s, inst.init_setup[first_j])
                ok = False
            for (s1, j1), (s2, j2) in zip(jobs, jobs[1:]):
                e1 = s1 + inst.proc[j1]
                if s2 < e1 + inst.setup[(j1, j2)]:
                    if verbose:
                        print("Setup/overlap violation", j1, j2, s2, e1, inst.setup[(j1, j2)])
                    ok = False
    # Precedence.
    for j in inst.job_ids:
        sj, _ = schedule[j]
        for p in inst.preds[j]:
            if schedule[p][0] + inst.proc[p] > sj:
                if verbose:
                    print("Precedence violation", p, j)
                ok = False
    # Resources.
    prof = ResourceProfile(inst)
    by_start = sorted(inst.job_ids, key=lambda j: schedule[j][0])
    for j in by_start:
        s, _m = schedule[j]
        feasible, _ = prof.feasible_or_next(j, s)
        if not feasible:
            if verbose:
                print("Resource violation", j, s)
            ok = False
        prof.add_job(j, s)
    return ok


def candidate_for(inst: PMSInstance, profile: ResourceProfile, machine_seq: Dict[int, List[int]],
                  schedule: Dict[int, Tuple[int, int]], jid: int, mid: int,
                  hard_limit: int, strategy: str) -> Optional[Candidate]:
    if mid not in inst.eligible[jid]:
        return None
    pred_lb = 0
    for p in inst.preds[jid]:
        if p not in schedule:
            return None
        pred_lb = max(pred_lb, schedule[p][0] + inst.proc[p])
    seq = machine_seq[mid]
    if seq:
        prev = seq[-1]
        setup = inst.setup[(prev, jid)]
        lower = schedule[prev][0] + inst.proc[prev] + setup
    else:
        setup = inst.init_setup[jid]
        lower = setup
    lower = max(lower, pred_lb)
    start = profile.earliest_feasible(jid, lower, hard_limit)
    if start is None:
        return None
    end = start + inst.proc[jid]
    tard = max(0, end - inst.due[jid])
    slack = inst.due[jid] - end
    # Strategies differ in score definition.
    if strategy == "time_indexed":
        score = (start, end, tard, inst.due[jid], setup, jid, mid)
    elif strategy == "window_first":
        score = (inst.latest_chain_start.get(jid, 10**12), inst.latest_resource_start.get(jid, 10**12), start, tard, end, setup, inst.due[jid], jid, mid)
    elif strategy == "closure_first":
        score = (0 if jid in inst.resource_closure else 1, inst.latest_chain_start.get(jid, 10**12), start, inst.latest_resource_start.get(jid, 10**12), tard, end, setup, inst.due[jid], jid, mid)
    elif strategy == "edd":
        score = (inst.due[jid], tard, end, setup, jid, mid)
    elif strategy == "resource_first":
        demand_sum = sum(inst.demands.get(jid, {}).values())
        score = (start, -demand_sum, tard, end, setup, jid, mid)
    else:  # sequence_improved / lookahead
        # Critical jobs and due-date pressure are prioritized, but the chosen machine
        # is still the one with the best feasible start considering setup/resource calendars.
        pressure = end + inst.critical_tail[jid] - inst.due[jid]
        score = (tard, max(0, pressure), end, setup, slack, -inst.critical_tail[jid], jid, mid)
    return Candidate(jid, mid, start, end, score)


def construct_schedule(inst: PMSInstance, strategy: str = "sequence_improved", seed: int = 0,
                       randomize: bool = False, candidate_pool: int = 5) -> Optional[Dict[int, Tuple[int, int]]]:
    rng = random.Random(seed)
    remaining = set(inst.job_ids)
    done = set()
    schedule: Dict[int, Tuple[int, int]] = {}
    machine_seq: Dict[int, List[int]] = {m: [] for m in inst.machine_ids}
    profile = ResourceProfile(inst)
    max_setup = max([inst.init_setup[j] for j in inst.job_ids] + list(inst.setup.values()) + [0])
    hard_limit = max(inst.resource_horizon or 0,
                     inst.total_processing + max_setup * len(inst.job_ids) + max(inst.due.values()) + 10000)
    if inst.resource_horizon:
        # Required-resource jobs cannot run after resource horizon, but no-resource jobs can.
        hard_limit = max(hard_limit, inst.resource_horizon + inst.total_processing + max_setup * len(inst.job_ids))

    while remaining:
        ready = [j for j in remaining if all(p in done for p in inst.preds[j])]
        if not ready:
            return None
        candidates: List[Candidate] = []
        for j in ready:
            for m in inst.eligible[j]:
                cand = candidate_for(inst, profile, machine_seq, schedule, j, m, hard_limit, strategy)
                if cand is not None:
                    candidates.append(cand)
        if not candidates:
            return None
        candidates.sort(key=lambda c: c.score)
        if randomize and len(candidates) > 1:
            pool = candidates[:max(1, min(candidate_pool, len(candidates)))]
            # Biased random choice: better-ranked candidates are more likely.
            weights = [1.0 / (idx + 1) for idx in range(len(pool))]
            cand = rng.choices(pool, weights=weights, k=1)[0]
        else:
            cand = candidates[0]
        schedule[cand.job] = (cand.start, cand.machine)
        machine_seq[cand.machine].append(cand.job)
        profile.add_job(cand.job, cand.start)
        remaining.remove(cand.job)
        done.add(cand.job)
    return schedule




def base_resource_earliest(inst: PMSInstance, jid: int, lower_bound: int, hard_limit: int) -> Optional[int]:
    """Earliest start considering only resource calendars, not other jobs."""
    lb = int(max(0, lower_bound))
    if not inst.demands.get(jid):
        return lb
    for a, b in inst.start_windows.get(jid, []):
        if b < lb:
            continue
        s = max(lb, a)
        if s <= b and s + inst.proc[jid] <= hard_limit:
            return int(s)
    return None

def construct_serial_schedule(inst: PMSInstance, strategy: str = "serial_edd") -> Optional[Dict[int, Tuple[int, int]]]:
    """Very robust globally serial schedule.

    Only one job is processed anywhere at a time. This sacrifices objective quality but
    makes resource feasibility almost trivial and is useful as a guaranteed fallback for
    the largest instances.
    """
    remaining = set(inst.job_ids)
    done = set()
    schedule: Dict[int, Tuple[int, int]] = {}
    machine_seq: Dict[int, List[int]] = {m: [] for m in inst.machine_ids}
    profile = ResourceProfile(inst)
    global_time = 0
    max_setup = max([inst.init_setup[j] for j in inst.job_ids] + list(inst.setup.values()) + [0])
    hard_limit = max(inst.resource_horizon or 0,
                     inst.total_processing + max_setup * len(inst.job_ids) + max(inst.due.values()) + 10000)
    if inst.resource_horizon:
        hard_limit = max(hard_limit, inst.resource_horizon + inst.total_processing + max_setup * len(inst.job_ids))
    while remaining:
        ready = [j for j in remaining if all(p in done for p in inst.preds[j])]
        if not ready:
            return None
        # Evaluate only the most promising ready jobs first. If none fits, expand to all.
        if strategy == "serial_critical":
            ready.sort(key=lambda j: (inst.latest_chain_start.get(j, 10**12), inst.latest_resource_start.get(j, 10**12), max(0, global_time + inst.proc[j] + inst.critical_tail[j] - inst.due[j]), inst.due[j], -inst.critical_tail[j], j))
        else:
            ready.sort(key=lambda j: (inst.latest_chain_start.get(j, 10**12), inst.latest_resource_start.get(j, 10**12), inst.due[j], -inst.critical_tail[j], j))
        ready_batches = [ready[:12]] if len(ready) > 12 else [ready]
        if len(ready) > 12:
            ready_batches.append(ready)
        best: Optional[Candidate] = None
        for ready_subset in ready_batches:
            best = None
            for jid in ready_subset:
                pred_lb = max([schedule[p][0] + inst.proc[p] for p in inst.preds[jid]] or [0])
                for mid in inst.eligible[jid]:
                    seq = machine_seq[mid]
                    if seq:
                        prev = seq[-1]
                        lower = schedule[prev][0] + inst.proc[prev] + inst.setup[(prev, jid)]
                        setup = inst.setup[(prev, jid)]
                    else:
                        lower = inst.init_setup[jid]
                        setup = inst.init_setup[jid]
                    lower = max(lower, pred_lb, global_time)
                    start = base_resource_earliest(inst, jid, lower, hard_limit)
                    if start is None:
                        continue
                    end = start + inst.proc[jid]
                    tard = max(0, end - inst.due[jid])
                    pressure = end + inst.critical_tail[jid] - inst.due[jid]
                    if strategy == "serial_critical":
                        score = (tard, max(0, pressure), inst.due[jid], end, setup, -inst.critical_tail[jid], jid, mid)
                    else:
                        score = (inst.due[jid], tard, end, setup, jid, mid)
                    cand = Candidate(jid, mid, start, end, score)
                    if best is None or cand.score < best.score:
                        best = cand
            if best is not None:
                break
        if best is None:
            return None
        schedule[best.job] = (best.start, best.machine)
        machine_seq[best.machine].append(best.job)
        profile.add_job(best.job, best.start)
        global_time = best.end
        remaining.remove(best.job)
        done.add(best.job)
    return schedule

def construct_resource_serial_schedule(inst: PMSInstance) -> Optional[Dict[int, Tuple[int, int]]]:
    """List schedule that serializes jobs with resource demands.

    This is a robust fallback for difficult industrial instances. Resource-consuming
    jobs never overlap with each other, so variable resource calendars are easy to
    satisfy. Jobs without resource demands are inserted only when needed to unlock
    resource jobs or after all resource jobs are scheduled.
    """
    remaining = set(inst.job_ids)
    done = set()
    schedule: Dict[int, Tuple[int, int]] = {}
    machine_seq: Dict[int, List[int]] = {m: [] for m in inst.machine_ids}
    profile = ResourceProfile(inst)
    resource_cursor = 0
    max_setup = max([inst.init_setup[j] for j in inst.job_ids] + list(inst.setup.values()) + [0])
    hard_limit = max(inst.resource_horizon or 0,
                     inst.total_processing + max_setup * len(inst.job_ids) + max(inst.due.values()) + 10000)
    if inst.resource_horizon:
        hard_limit = max(hard_limit, inst.resource_horizon + inst.total_processing + max_setup * len(inst.job_ids))

    def has_resource_path(j: int, seen=None) -> bool:
        if seen is None:
            seen = set()
        if j in seen:
            return False
        seen.add(j)
        for s in inst.succs.get(j, []):
            if inst.demands.get(s) or has_resource_path(s, seen):
                return True
        return False

    while remaining:
        ready = [j for j in remaining if all(p in done for p in inst.preds[j])]
        if not ready:
            return None
        # Compare resource jobs and no-resource unlocker jobs in one queue.
        # This avoids delaying predecessors of tight resource-window successors.
        job_pool = sorted(ready, key=lambda j: (inst.latest_chain_start.get(j, 10**12),
                                               0 if inst.demands.get(j) else (1 if has_resource_path(j) else 2),
                                               inst.latest_resource_start.get(j, 10**12),
                                               inst.due[j], -inst.critical_tail[j], j))[:25]
        best: Optional[Candidate] = None
        # If the short pool has no candidate, expand to all ready jobs.
        for pool in (job_pool, ready):
            best = None
            for jid in pool:
                pred_lb = max([schedule[p][0] + inst.proc[p] for p in inst.preds[jid]] or [0])
                for mid in inst.eligible[jid]:
                    seq = machine_seq[mid]
                    if seq:
                        prev = seq[-1]
                        lower = schedule[prev][0] + inst.proc[prev] + inst.setup[(prev, jid)]
                        setup = inst.setup[(prev, jid)]
                    else:
                        lower = inst.init_setup[jid]
                        setup = inst.init_setup[jid]
                    lower = max(lower, pred_lb)
                    if inst.demands.get(jid):
                        lower = max(lower, resource_cursor)
                        start = base_resource_earliest(inst, jid, lower, hard_limit)
                    else:
                        start = lower
                    if start is None:
                        continue
                    end = start + inst.proc[jid]
                    tard = max(0, end - inst.due[jid])
                    chain_val = inst.latest_chain_start.get(jid, 10**12)
                    score = (max(start, chain_val),
                             chain_val,
                             start,
                             0 if inst.demands.get(jid) else (1 if has_resource_path(jid) else 2),
                             tard, end, setup, inst.due[jid], jid, mid)
                    cand = Candidate(jid, mid, int(start), int(end), score)
                    if best is None or cand.score < best.score:
                        best = cand
            if best is not None:
                break
        if best is None:
            return None
        schedule[best.job] = (best.start, best.machine)
        machine_seq[best.machine].append(best.job)
        if inst.demands.get(best.job):
            resource_cursor = best.end
        profile.add_job(best.job, best.start)
        remaining.remove(best.job)
        done.add(best.job)
    return schedule


def solve_heuristic(inst: PMSInstance, variant: str, time_limit: float = 30.0, seed: int = 11) -> Dict[str, Any]:
    t0 = time.perf_counter()
    if variant in ("serial_edd", "serial_critical", "resource_serial"):
        sched = construct_resource_serial_schedule(inst) if variant == "resource_serial" else construct_serial_schedule(inst, variant)
        elapsed = time.perf_counter() - t0
        if sched and validate_internal(inst, sched):
            obj = objective(inst, sched)
            return {"status": "FEASIBLE", "objective": obj[0], "tardiness": obj[1], "makespan": obj[2], "runtime_seconds": elapsed, "schedule": sched, "runs": [(variant, obj[0])]}
        return {"status": "NO_SOLUTION", "objective": None, "tardiness": None, "makespan": None, "runtime_seconds": elapsed, "schedule": None, "runs": []}
    best_sched: Optional[Dict[int, Tuple[int, int]]] = None
    best_obj: Optional[Tuple[int, int, int]] = None
    runs = []
    # Deterministic first pass, then small GRASP portfolio for the improved variant.
    strategies = [variant]
    if variant == "sequence_improved":
        strategies = ["sequence_improved"] if len(inst.job_ids) >= 100 else ["sequence_improved", "edd", "resource_first"]
    elif variant == "time_indexed":
        strategies = ["time_indexed"] if len(inst.job_ids) >= 100 else ["time_indexed", "edd"]
    elif variant == "window_first":
        strategies = ["window_first"]
    elif variant == "closure_first":
        strategies = ["closure_first"]
    it = 0
    for st in strategies:
        sched = construct_schedule(inst, strategy=st, seed=seed, randomize=False)
        it += 1
        if sched and validate_internal(inst, sched):
            obj = objective(inst, sched)
            runs.append((st, obj[0]))
            if best_obj is None or obj[0] < best_obj[0]:
                best_obj, best_sched = obj, sched
    # Randomized improvement. Keep conservative for large instances.
    n = len(inst.job_ids)
    max_extra = 4 if n <= 50 else (2 if n <= 100 else 1)
    while time.perf_counter() - t0 < time_limit and it < max_extra:
        st = strategies[it % len(strategies)]
        sched = construct_schedule(inst, strategy=st, seed=seed + 97 * it, randomize=True, candidate_pool=4 + (it % 5))
        it += 1
        if sched and validate_internal(inst, sched):
            obj = objective(inst, sched)
            runs.append((st + "_grasp", obj[0]))
            if best_obj is None or obj[0] < best_obj[0]:
                best_obj, best_sched = obj, sched
    elapsed = time.perf_counter() - t0
    return {
        "status": "FEASIBLE" if best_sched else "NO_SOLUTION",
        "objective": best_obj[0] if best_obj else None,
        "tardiness": best_obj[1] if best_obj else None,
        "makespan": best_obj[2] if best_obj else None,
        "runtime_seconds": elapsed,
        "schedule": best_sched,
        "runs": runs,
    }


def write_solution(path: str | Path, schedule: Dict[int, Tuple[int, int]]) -> None:
    jobs = [{"JobId": int(j), "StartTime": int(s), "MachineId": int(m)} for j, (s, m) in sorted(schedule.items())]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"Jobs": jobs}, f, indent=2)


def solution_name(instance_path: str | Path) -> str:
    p = Path(instance_path)
    base = p.stem
    if base.endswith(".solution"):
        base = base[:-9]
    return base + ".solution.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--variant", default="sequence_improved", choices=["time_indexed", "edd", "resource_first", "sequence_improved", "window_first", "closure_first", "serial_edd", "serial_critical", "resource_serial"])
    ap.add_argument("--time-limit", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    inst = load_instance(args.instance)
    res = solve_heuristic(inst, args.variant, args.time_limit, args.seed)
    print(json.dumps({k: v for k, v in res.items() if k not in ("schedule", "runs")}, indent=2))
    if res["schedule"]:
        write_solution(args.output, res["schedule"])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
