#!/usr/bin/env python3
import argparse
import csv
import re
import subprocess
import time
from pathlib import Path


def extract_number(pattern, text):
    match = re.search(pattern, text)
    if match:
        return int(match.group(1))
    return None


def run_model(model_path, data_path, solver, time_limit_ms):
    start_time = time.perf_counter()

    cmd = [
        "minizinc",
        "--solver", solver,
        "--time-limit", str(time_limit_ms),
        str(model_path),
        str(data_path),
    ]

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
    )

    runtime = time.perf_counter() - start_time
    output = proc.stdout + "\n" + proc.stderr

    objective = extract_number(r"objective=([0-9]+)", output)
    tardiness = extract_number(r"tardiness=([0-9]+)", output)
    makespan = extract_number(r"makespan=([0-9]+)", output)

    if objective is not None:
        status = "FEASIBLE"
    elif "UNSATISFIABLE" in output:
        status = "UNSATISFIABLE"
    elif "UNKNOWN" in output:
        status = "UNKNOWN"
    else:
        status = "ERROR_OR_TIMEOUT"

    return {
        "status": status,
        "objective": objective,
        "tardiness": tardiness,
        "makespan": makespan,
        "runtime_seconds": round(runtime, 4),
        "raw_output": output.strip().replace("\n", " | "),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="minizinc/data")
    parser.add_argument("--experiments-dir", default="experiments")
    parser.add_argument("--solver", default="Gecode")
    parser.add_argument("--time-limit-ms", type=int, default=10000)
    parser.add_argument(
        "--models",
        nargs="+",
        default=[
            "minizinc/pms_base.mzn",
            "minizinc/pms_redundant.mzn",
        ],
    )

    args = parser.parse_args()

    data_files = sorted(Path(args.data_dir).glob("PSSAI_PMS_j10*.dzn"))

    if not data_files:
        print("No .dzn files found. First convert JSON files using src/json_to_dzn.py")
        return

    Path(args.experiments_dir).mkdir(parents=True, exist_ok=True)
    output_csv = Path(args.experiments_dir) / "minizinc_results.csv"

    rows = []

    for data_file in data_files:
        for model in args.models:
            model_path = Path(model)
            print(f"Running {model_path.name} on {data_file.name}...")

            result = run_model(
                model_path=model_path,
                data_path=data_file,
                solver=args.solver,
                time_limit_ms=args.time_limit_ms,
            )

            rows.append({
                "instance": data_file.stem,
                "model_variant": model_path.stem,
                "solver": args.solver,
                "status": result["status"],
                "objective": result["objective"],
                "tardiness": result["tardiness"],
                "makespan": result["makespan"],
                "runtime_seconds": result["runtime_seconds"],
                "raw_output": result["raw_output"],
            })

    with output_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "instance",
                "model_variant",
                "solver",
                "status",
                "objective",
                "tardiness",
                "makespan",
                "runtime_seconds",
                "raw_output",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nSaved results to {output_csv}")


if __name__ == "__main__":
    main()