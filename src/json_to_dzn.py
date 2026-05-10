#!/usr/bin/env python3
import argparse
import json
from pathlib import Path


def arr(values):
    return "[" + ", ".join(str(v) for v in values) + "]"


def arr2d(rows):
    return "[|" + "\n |".join(", ".join(str(v) for v in row) for row in rows) + "|]"


def convert_one(input_json: Path, output_dzn: Path):
    with open(input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    machines = sorted(int(m["Id"]) for m in data["Machines"])
    jobs = sorted(data["Jobs"], key=lambda j: int(j["Id"]))

    n_jobs = len(jobs)
    n_machines = len(machines)

    job_ids = [int(j["Id"]) for j in jobs]
    job_id_to_index = {job_id: idx for idx, job_id in enumerate(job_ids)}

    p = [int(j["ProcessingTime"]) for j in jobs]
    due = [int(j["DueTime"]) for j in jobs]
    initial_setup = [int(j.get("InitialSetupTime", 0)) for j in jobs]

    # setup[i][j] = setup time if job i is immediately before job j
    setup = [[0 for _ in range(n_jobs)] for _ in range(n_jobs)]

    for target_idx, job in enumerate(jobs):
        setup_list = job.get("JobSetupTimes", [])

        for pred_pos, value in enumerate(setup_list):
            # Assignment format says list positions match job IDs.
            pred_job_id = pred_pos + 1

            if pred_job_id in job_id_to_index:
                pred_idx = job_id_to_index[pred_job_id]
                setup[pred_idx][target_idx] = int(value)

    # eligible[j][m] = 1 if job j can run on machine m
    eligible = []
    for job in jobs:
        allowed = set(int(x) for x in job.get("EligibleMachineIds", []))
        eligible.append([1 if m in allowed else 0 for m in machines])

    # pred[i][j] = 1 if job i must finish before job j starts
    pred = [[0 for _ in range(n_jobs)] for _ in range(n_jobs)]

    for job in jobs:
        current_job_id = int(job["Id"])
        current_idx = job_id_to_index[current_job_id]

        for pre in job.get("PrecedenceJobIds", []):
            pre_id = int(pre)

            if pre_id in job_id_to_index:
                pre_idx = job_id_to_index[pre_id]
                pred[pre_idx][current_idx] = 1

    # Optional fixed jobs, if present in future/test instances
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
                r_idx = resource_id_to_index[rid]
                demand[j_idx][r_idx] = int(req["Capacity"])

    max_setup = max(max(row) for row in setup) if setup else 0

    # Safe horizon upper bound.
    # This does not modify the instance; it only gives MiniZinc a finite search range.
    horizon = (
        sum(p)
        + max(initial_setup + [0]) * n_jobs
        + max_setup * n_jobs
        + max(due + [0])
        + 10000
    )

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
                    (int(period["Start"]), int(period["End"]), int(period["Capacity"]))
                    for period in r.get("AvailabilityPeriods", [])
                ]
            )

            if periods:
                resource_horizon = max(resource_horizon, max(e for _s, e, _c in periods))

        horizon = max(horizon, resource_horizon + sum(p) + max_setup * n_jobs)

        for r in resources:
            periods = sorted(
                [
                    (int(period["Start"]), int(period["End"]), int(period["Capacity"]))
                    for period in r.get("AvailabilityPeriods", [])
                ]
            )

            cap = max([c for _s, _e, c in periods] + [0])
            max_cap.append(cap)

            bs, bd, bq = [], [], []
            last_end = 0

            for s, e, c in periods:
                # Gap before this period means resource capacity is 0.
                # We model missing capacity as a blocking task.
                if s > last_end:
                    bs.append(last_end)
                    bd.append(s - last_end)
                    bq.append(cap)

                # If available capacity is c, then missing capacity is cap - c.
                if cap - c > 0 and e > s:
                    bs.append(s)
                    bd.append(e - s)
                    bq.append(cap - c)

                last_end = max(last_end, e)

            # After last availability period, capacity is 0 indefinitely.
            # Up to horizon, that means full capacity is blocked.
            if last_end < horizon:
                bs.append(last_end)
                bd.append(horizon - last_end)
                bq.append(cap)

            block_counts.append(len(bs))
            block_start.append(bs)
            block_duration.append(bd)
            block_demand.append(bq)

        n_blocks = max(block_counts + [1])

        # Pad resource blocking arrays to rectangular 2D arrays.
        for r in range(actual_resources):
            pad = n_blocks - len(block_start[r])

            block_start[r] += [0] * pad
            block_duration[r] += [0] * pad
            block_demand[r] += [0] * pad

    out = []
    out.append(f"% Converted from {input_json.name}")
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

    output_dzn.parent.mkdir(parents=True, exist_ok=True)
    output_dzn.write_text("\n".join(out) + "\n", encoding="utf-8")

    print(f"Wrote {output_dzn}")


def convert_all(input_dir: Path, output_dir: Path):
    json_files = sorted(input_dir.glob("*.json"))

    converted = 0
    skipped = 0

    for json_file in json_files:
        # Skip solution files. They are output schedules, not input instances.
        if json_file.name.endswith(".solution.json"):
            print(f"Skipping solution file: {json_file}")
            skipped += 1
            continue

        output_dzn = output_dir / f"{json_file.stem}.dzn"
        convert_one(json_file, output_dzn)
        converted += 1

    print()
    print(f"Done. Converted {converted} file(s). Skipped {skipped} solution file(s).")
    print(f"Output folder: {output_dir}")


def main():
    parser = argparse.ArgumentParser(
        description="Convert PMS assignment JSON instance files to MiniZinc .dzn files."
    )

    parser.add_argument(
        "input",
        help="Input JSON file OR folder containing JSON instance files.",
    )

    parser.add_argument(
        "output",
        help="Output .dzn file OR output folder.",
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if input_path.is_dir():
        convert_all(input_path, output_path)

    elif input_path.is_file():
        if output_path.suffix != ".dzn":
            raise ValueError(
                "When converting one JSON file, output must be a .dzn file."
            )

        convert_one(input_path, output_path)

    else:
        raise FileNotFoundError(f"Input path does not exist: {input_path}")


if __name__ == "__main__":
    main()