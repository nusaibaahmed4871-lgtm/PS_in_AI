#!/usr/bin/env python3
from __future__ import annotations
import argparse
import csv
import glob
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from heuristic_solver import load_instance, objective, solution_name, solve_heuristic, validate_internal, write_solution


def run_official_validator(validator: Path, instance: Path, solution: Path) -> tuple[bool, str]:
    if not validator.exists():
        return False, "validator missing"
    proc = subprocess.run([sys.executable, str(validator), str(instance), str(solution)], capture_output=True, text=True)
    out = (proc.stdout or "") + (proc.stderr or "")
    return "Solution is feasible" in out, out.strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instances", default="instances")
    ap.add_argument("--results", default="results")
    ap.add_argument("--experiments", default="experiments")
    ap.add_argument("--time-limit", type=float, default=20.0)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--variants", nargs="+", default=["time_indexed", "sequence_improved"])
    args = ap.parse_args()

    inst_dir = Path(args.instances)
    res_dir = Path(args.results); res_dir.mkdir(parents=True, exist_ok=True)
    exp_dir = Path(args.experiments); exp_dir.mkdir(parents=True, exist_ok=True)
    validator = Path(__file__).resolve().with_name("official_solution_validator.py")

    files = sorted([Path(p) for p in glob.glob(str(inst_dir / "*.json")) if not p.endswith(".solution.json")])
    rows = []
    summary = []
    for f in files:
        inst = load_instance(f)
        best = None
        best_variant = None
        print(f"=== {f.name} ===", flush=True)
        for v in args.variants:
            t0 = time.perf_counter()
            limit = args.time_limit
            # Shorter per-variant portfolios for very large instances to keep the archive reproducible.
            if len(inst.job_ids) >= 500:
                limit = min(limit, 12.0)
            elif len(inst.job_ids) >= 100:
                limit = min(limit, 15.0)
            result = solve_heuristic(inst, v, time_limit=limit, seed=args.seed)
            elapsed = time.perf_counter() - t0
            feasible_internal = bool(result["schedule"] and validate_internal(inst, result["schedule"]))
            obj = result["objective"]
            print(f"  {v}: {result['status']} obj={obj} tard={result['tardiness']} mk={result['makespan']} time={elapsed:.2f}s", flush=True)
            rows.append({
                "Instance": f.name,
                "Jobs": len(inst.job_ids),
                "Machines": len(inst.machine_ids),
                "Resources": len(inst.resource_ids),
                "Variant": v,
                "Status": result["status"],
                "Objective": obj if obj is not None else "",
                "Tardiness": result["tardiness"] if result["tardiness"] is not None else "",
                "Makespan": result["makespan"] if result["makespan"] is not None else "",
                "RuntimeSeconds": f"{elapsed:.3f}",
                "InternalFeasible": feasible_internal,
            })
            if feasible_internal and (best is None or obj < best["objective"]):
                best = result
                best_variant = v
        if best and best["schedule"]:
            sol_path = res_dir / solution_name(f)
            write_solution(sol_path, best["schedule"])
            official_ok, validator_out = run_official_validator(validator, f, sol_path)
            val_path = exp_dir / (f.stem + ".validator.txt")
            val_path.write_text(validator_out + "\n", encoding="utf-8")
            total, tard, makespan = objective(inst, best["schedule"])
            summary.append({
                "Instance": f.name,
                "BestVariant": best_variant,
                "Objective": total,
                "Tardiness": tard,
                "Makespan": makespan,
                "OfficialValidatorFeasible": official_ok,
                "SolutionFile": sol_path.name,
            })
            print(f"  -> selected {best_variant}; official feasible={official_ok}; wrote {sol_path.name}", flush=True)
        else:
            summary.append({
                "Instance": f.name,
                "BestVariant": "",
                "Objective": "",
                "Tardiness": "",
                "Makespan": "",
                "OfficialValidatorFeasible": False,
                "SolutionFile": "",
            })
            print("  -> no feasible solution", flush=True)

    with open(exp_dir / "results_table.csv", "w", newline="", encoding="utf-8") as cf:
        w = csv.DictWriter(cf, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(exp_dir / "selected_solutions_summary.csv", "w", newline="", encoding="utf-8") as cf:
        w = csv.DictWriter(cf, fieldnames=list(summary[0].keys()))
        w.writeheader(); w.writerows(summary)
    print(f"Wrote {exp_dir/'results_table.csv'}")
    print(f"Wrote {exp_dir/'selected_solutions_summary.csv'}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
