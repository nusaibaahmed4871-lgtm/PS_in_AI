include "cumulative.mzn";

int: n_jobs;
int: n_machines;
int: n_resources;
int: n_blocks;
int: horizon;

set of int: JOBS = 1..n_jobs;
set of int: MACHINES = 1..n_machines;
set of int: RESOURCES = 1..n_resources;
set of int: BLOCKS = 1..n_blocks;

array[JOBS] of int: p;
array[JOBS] of int: due;
array[JOBS] of int: initial_setup;
array[JOBS, JOBS] of int: setup;
array[JOBS, MACHINES] of int: eligible;
array[JOBS, JOBS] of int: pred;

array[JOBS] of int: fixed_start;
array[JOBS] of int: fixed_machine;

array[JOBS, RESOURCES] of int: demand;
array[RESOURCES] of int: max_cap;
array[RESOURCES, BLOCKS] of int: block_start;
array[RESOURCES, BLOCKS] of int: block_duration;
array[RESOURCES, BLOCKS] of int: block_demand;

array[JOBS] of var 0..horizon: start;
array[JOBS] of var 0..horizon: finish;
array[JOBS] of var MACHINES: machine;

array[JOBS] of var 0..horizon: tardiness;
var 0..horizon: makespan;
var 0..horizon * n_jobs: total_tardiness;
var 0..horizon * n_jobs: objective;

constraint forall(j in JOBS)(
    finish[j] = start[j] + p[j]
);

% Eligibility: a job can only be assigned to one of its allowed machines.
constraint forall(j in JOBS)(
    eligible[j, machine[j]] = 1
);

% Optional fixed jobs.
constraint forall(j in JOBS where fixed_start[j] >= 0)(
    start[j] = fixed_start[j]
);

constraint forall(j in JOBS where fixed_machine[j] >= 1)(
    machine[j] = fixed_machine[j]
);

% Precedence constraints.
constraint forall(i, j in JOBS where pred[i, j] = 1)(
    finish[i] <= start[j]
);

% Machine capacity and setup times:
% if two jobs use the same machine, one must finish plus setup before the other starts.
constraint forall(i, j in JOBS where i < j)(
    machine[i] != machine[j] \/
    finish[i] + setup[i, j] <= start[j] \/
    finish[j] + setup[j, i] <= start[i]
);

% Initial setup: if no other job is before j on its machine, j must respect initial setup.
constraint forall(j in JOBS)(
    (
        forall(i in JOBS where i != j)(
            machine[i] != machine[j] \/ finish[i] + setup[i, j] > start[j]
        )
    ) ->
    start[j] >= initial_setup[j]
);

% Cumulative resource constraints.
% Unavailable capacity is represented as fixed blocking tasks.
constraint forall(r in RESOURCES)(
    cumulative(
        [start[j] | j in JOBS] ++ [block_start[r, b] | b in BLOCKS],
        [p[j] | j in JOBS] ++ [block_duration[r, b] | b in BLOCKS],
        [demand[j, r] | j in JOBS] ++ [block_demand[r, b] | b in BLOCKS],
        max_cap[r]
    )
);

% Tardiness and makespan objective.
constraint forall(j in JOBS)(
    tardiness[j] >= finish[j] - due[j] /\
    tardiness[j] >= 0
);

constraint forall(j in JOBS)(
    makespan >= finish[j]
);

constraint total_tardiness = sum(j in JOBS)(tardiness[j]);
constraint objective = total_tardiness + makespan;

solve minimize objective;

output [
    "status=SATISFIED\n",
    "objective=", show(objective), "\n",
    "tardiness=", show(total_tardiness), "\n",
    "makespan=", show(makespan), "\n",
    "start=", show(start), "\n",
    "machine=", show(machine), "\n"
];
