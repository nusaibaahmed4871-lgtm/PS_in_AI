#!/usr/bin/env python3
import argparse
import json
from pathlib import Path


def arr(values):
    return "[" + ", ".join(str(v) for v in values) + "]"


def arr2d(rows):
    return "[|" + "\n |".join(", ".join(str(v) for v in row) for row in rows) + "|]"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input_json")
    parser.add_argument("output_dzn")
    args = parser.parse_args()

    with open(args.input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    machines = sorted(int(m["Id"]) for m in data["Machines"])
    jobs = sorted(data["Jobs"], key=lambda j: int(j["Id"]))

    n_jobs = len(jobs)
    n_machines = len(machines)

    p = [int(j["ProcessingTime"]) for j in jobs]
    due = [int(j["DueTime"]) for j in jobs]
    initial_setup = [int(j.get("InitialSetupTime", 0)) for j in jobs]

    # setup[i][j] means setup time if job i is immediately before job j.
    setup = [[0 for _ in range(n_jobs)] for _ in range(n_jobs)]
    for target_idx, job in enumerate(jobs):
        setup_list = job.get("JobSetupTimes", [])
        for pred_idx in range(n_jobs):
            if pred_idx < len(setup_list):
                setup[pred_idx][target_idx] = int(setup_list[pred_idx])

    # eligible[j][m] = 1 if job j can run on machine m.
    eligible = []
    for job in jobs:
        allowed = set(int(x) for x in job.get("EligibleMachineIds", []))
        eligible.append([1 if m in allowed else 0 for m in machines])

    # pred[i][j] = 1 if job i must finish before job j starts.
    pred = [[0 for _ in range(n_jobs)] for _ in range(n_jobs)]
    for job in jobs:
        j_idx = int(job["Id"]) - 1
        for pre in job.get("PrecedenceJobIds", []):
            pred[int(pre) - 1][j_idx] = 1

    # Optional fixed jobs, if present in future instances.
    fixed_start = []
    fixed_machine = []
    for job in jobs:
        fs = job.get("FixedStartTime", job.get("StartTime", -1))
        fm = job.get("FixedMachineId", job.get("MachineId", -1))
        fixed_start.append(int(fs) if fs is not None else -1)
        fixed_machine.append(int(fm) if fm is not None else -1)

    resources = sorted(data.get("Resources", []), key=lambda r: int(r["Id"]))
    actual_resources = len(resources)

    # Use one dummy resource if there are no resources.
    n_resources = max(1, actual_resources)

    demand = [[0 for _ in range(n_resources)] for _ in range(n_jobs)]
    resource_id_to_index = {int(r["Id"]): idx for idx, r in enumerate(resources)}

    for j_idx, job in enumerate(jobs):
        for req in job.get("RequiredResources", []):
            rid = int(req["ResourceId"])
            if rid in resource_id_to_index:
                demand[j_idx][resource_id_to_index[rid]] = int(req["Capacity"])

    max_setup = max(max(row) for row in setup) if setup else 0
    horizon = sum(p) + max(initial_setup + [0]) * n_jobs + max_setup * n_jobs + max(due + [0]) + 10000

    max_cap = []
    block_start = []
    block_duration = []
    block_demand = []
    block_counts = []

    if actual_resources == 0:
        max_cap = [10**9]
        block_start = [[0]]
        block_duration = [[0]]
        block_demand = [[0]]
        n_blocks = 1
    else:
        resource_horizon = 0
        for r in resources:
            periods = sorted(
                [
                    (int(p["Start"]), int(p["End"]), int(p["Capacity"]))
                    for p in r.get("AvailabilityPeriods", [])
                ]
            )
            if periods:
                resource_horizon = max(resource_horizon, max(e for _s, e, _c in periods))

        horizon = max(horizon, resource_horizon + sum(p) + max_setup * n_jobs)

        for r in resources:
            periods = sorted(
                [
                    (int(p["Start"]), int(p["End"]), int(p["Capacity"]))
                    for p in r.get("AvailabilityPeriods", [])
                ]
            )
            cap = max([c for _s, _e, c in periods] + [0])
            max_cap.append(cap)

            bs, bd, bq = [], [], []
            last_end = 0

            for s, e, c in periods:
                if s > last_end:
                    bs.append(last_end)
                    bd.append(s - last_end)
                    bq.append(cap)

                if cap - c > 0 and e > s:
                    bs.append(s)
                    bd.append(e - s)
                    bq.append(cap - c)

                last_end = max(last_end, e)

            if last_end < horizon:
                bs.append(last_end)
                bd.append(horizon - last_end)
                bq.append(cap)

            block_counts.append(len(bs))
            block_start.append(bs)
            block_duration.append(bd)
            block_demand.append(bq)

        n_blocks = max(block_counts + [1])

        for r in range(actual_resources):
            pad = n_blocks - len(block_start[r])
            block_start[r] += [0] * pad
            block_duration[r] += [0] * pad
            block_demand[r] += [0] * pad

    out = []
    out.append(f"n_jobs = {n_jobs};")
    out.append(f"n_machines = {n_machines};")
    out.append(f"n_resources = {n_resources};")
    out.append(f"n_blocks = {n_blocks};")
    out.append(f"horizon = {horizon};")
    out.append(f"p = {arr(p)};")
    out.append(f"due = {arr(due)};")
    out.append(f"initial_setup = {arr(initial_setup)};")
    out.append(f"setup = {arr2d(setup)};")
    out.append(f"eligible = {arr2d(eligible)};")
    out.append(f"pred = {arr2d(pred)};")
    out.append(f"fixed_start = {arr(fixed_start)};")
    out.append(f"fixed_machine = {arr(fixed_machine)};")
    out.append(f"demand = {arr2d(demand)};")
    out.append(f"max_cap = {arr(max_cap)};")
    out.append(f"block_start = {arr2d(block_start)};")
    out.append(f"block_duration = {arr2d(block_duration)};")
    out.append(f"block_demand = {arr2d(block_demand)};")

    Path(args.output_dzn).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output_dzn).write_text("\n".join(out) + "\n", encoding="utf-8")

    print(f"Wrote {args.output_dzn}")


if __name__ == "__main__":
    main()
