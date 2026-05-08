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

% Classic CP decision variables:
% each job receives a start time and one selected machine.
array[JOBS] of var 0..horizon: start;
array[JOBS] of var 0..horizon: finish;
array[JOBS] of var MACHINES: machine;

array[JOBS] of var 0..horizon: tardiness;
var 0..horizon: makespan;
var 0..(horizon * n_jobs): total_tardiness;
var 0..(horizon * n_jobs): objective;

% Finish time definition.
constraint forall(j in JOBS)(
    finish[j] = start[j] + p[j]
);

% Eligibility: each job can only use an eligible machine.
constraint forall(j in JOBS)(
    eligible[j, machine[j]] = 1
);

% Fixed jobs, if the benchmark contains them.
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

% Classic CP no-overlap with setup times:
% if two jobs are on the same machine, then one must be scheduled before the other.
constraint forall(i, j in JOBS where i < j)(
    machine[i] != machine[j] \/
    finish[i] + setup[i, j] <= start[j] \/
    finish[j] + setup[j, i] <= start[i]
);

% Initial setup time:
% if job j is the first job on its selected machine, then it must respect initial setup.
constraint forall(j in JOBS, m in MACHINES)(
    (
        machine[j] = m /\
        forall(i in JOBS where i != j)(
            machine[i] != m \/ finish[i] + setup[i, j] > start[j]
        )
    )
    ->
    start[j] >= initial_setup[j]
);

% Cumulative resource constraints.
% Blocking tasks represent unavailable capacity intervals.
constraint forall(r in RESOURCES)(
    cumulative(
        [start[j] | j in JOBS] ++ [block_start[r, b] | b in BLOCKS],
        [p[j] | j in JOBS] ++ [block_duration[r, b] | b in BLOCKS],
        [demand[j, r] | j in JOBS] ++ [block_demand[r, b] | b in BLOCKS],
        max_cap[r]
    )
);

% Tardiness.
constraint forall(j in JOBS)(
    tardiness[j] >= finish[j] - due[j] /\
    tardiness[j] >= 0
);

% Makespan.
constraint forall(j in JOBS)(
    makespan >= finish[j]
);

% Objective: same objective as the other models.
constraint total_tardiness = sum(j in JOBS)(tardiness[j]);
constraint objective = total_tardiness + makespan;

% Classic CP search:
% assign machines first, then start times, using standard CP backtracking search.
solve
:: seq_search([
    int_search(machine, first_fail, indomain_min, complete),
    int_search(start, first_fail, indomain_min, complete)
])
minimize objective;

output [
    "model=pms_classic_cp\n",
    "status=SATISFIED\n",
    "objective=", show(objective), "\n",
    "tardiness=", show(total_tardiness), "\n",
    "makespan=", show(makespan), "\n",
    "start=", show(start), "\n",
    "machine=", show(machine), "\n"
];
