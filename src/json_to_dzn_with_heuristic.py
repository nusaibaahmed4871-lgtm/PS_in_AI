#!/usr/bin/env python3
import argparse
from pathlib import Path

from json_to_dzn import main as base_converter_main
from heuristic_solver import load_instance, solve_heuristic, objective, validate_internal


def append_heuristic_data(input_json, output_dzn, variant, time_limit, seed):
    inst = load_instance(input_json)

    result = solve_heuristic(
        inst,
        variant=variant,
        time_limit=time_limit,
        seed=seed,
    )

    schedule = result.get("schedule")

    if not schedule or not validate_internal(inst, schedule):
        raise RuntimeError("Heuristic solver did not produce a valid schedule.")

    obj, tardiness, makespan = objective(inst, schedule)

    machine_ids = sorted(inst.machine_ids)
    machine_to_index = {m: i + 1 for i, m in enumerate(machine_ids)}

    starts = []
    machines = []

    for job_id in sorted(inst.job_ids):
        start, machine = schedule[job_id]
        starts.append(int(start))
        machines.append(int(machine_to_index[machine]))

    with open(output_dzn, "a", encoding="utf-8") as f:
        f.write("\n")
        f.write("% Heuristic solution from Python heuristic_solver.py\n")
        f.write(f"heuristic_objective = {int(obj)};\n")
        f.write(f"heuristic_tardiness = {int(tardiness)};\n")
        f.write(f"heuristic_makespan = {int(makespan)};\n")
        f.write("heuristic_start = [" + ", ".join(map(str, starts)) + "];\n")
        f.write("heuristic_machine = [" + ", ".join(map(str, machines)) + "];\n")

    print(f"Heuristic objective: {obj}")
    print(f"Heuristic tardiness: {tardiness}")
    print(f"Heuristic makespan: {makespan}")
    print(f"Appended heuristic data to {output_dzn}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input_json")
    parser.add_argument("output_dzn")
    parser.add_argument("--variant", default="sequence_improved")
    parser.add_argument("--time-limit", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()

    # First run the normal JSON -> DZN converter.
    import sys
    old_argv = sys.argv
    sys.argv = ["json_to_dzn.py", args.input_json, args.output_dzn]
    base_converter_main()
    sys.argv = old_argv

    # Then append heuristic information.
    append_heuristic_data(
        input_json=args.input_json,
        output_dzn=args.output_dzn,
        variant=args.variant,
        time_limit=args.time_limit,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()