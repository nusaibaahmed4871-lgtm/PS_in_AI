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

% before[i,j] = true means job i is before job j on the same machine.
array[JOBS, JOBS] of var bool: before;

array[JOBS] of var 0..horizon: tardiness;
var 0..horizon: makespan;
var 0..horizon * n_jobs: total_tardiness;
var 0..horizon * n_jobs: objective;


% Basic time relation
constraint forall(j in JOBS)(
    finish[j] = start[j] + p[j]
);


% Machine eligibility
constraint forall(j in JOBS)(
    eligible[j, machine[j]] = 1
);

% Optional fixed jobs, if present.
constraint forall(j in JOBS)(
    if fixed_start[j] >= 0 then
        start[j] = fixed_start[j]
    else
        true
    endif
);

constraint forall(j in JOBS)(
    if fixed_machine[j] >= 0 then
        machine[j] = fixed_machine[j]
    else
        true
    endif
);


% Precedence constraints
constraint forall(i, j in JOBS where pred[i, j] = 1)(
    start[j] >= finish[i]
);


% Sequencing and non-overlap
constraint forall(j in JOBS)(
    before[j, j] = false
);

% If two jobs are on the same machine, exactly one must be before the other.
constraint forall(i, j in JOBS where i < j)(
    if machine[i] = machine[j] then
        (before[i, j] /\ not before[j, i]) \/
        (before[j, i] /\ not before[i, j])
    else
        not before[i, j] /\ not before[j, i]
    endif
);

% Setup-aware ordering.
constraint forall(i, j in JOBS where i != j)(
    before[i, j] ->
    start[j] >= finish[i] + setup[i, j]
);

% Initial setup applies only if job j is first on its selected machine.
constraint forall(j in JOBS)(
    (forall(i in JOBS where i != j)(not before[i, j]))
    ->
    start[j] >= initial_setup[j]
);

% Resource capacity calendars
% Resource unavailability is represented by fixed blocking tasks.

constraint forall(r in RESOURCES)(
    cumulative(
        [start[j] | j in JOBS] ++
        [block_start[r, b] | b in BLOCKS],

        [p[j] | j in JOBS] ++
        [block_duration[r, b] | b in BLOCKS],

        [demand[j, r] | j in JOBS] ++
        [block_demand[r, b] | b in BLOCKS],

        max_cap[r]
    )
);

% Objective
constraint forall(j in JOBS)(
    tardiness[j] >= finish[j] - due[j] /\
    tardiness[j] >= 0
);

constraint forall(j in JOBS)(
    makespan >= finish[j]
);

constraint total_tardiness = sum(j in JOBS)(tardiness[j]);
constraint objective = total_tardiness + makespan;


% Time-based search
% This tries earlier start times first, then machines.
solve :: seq_search([
    int_search(start, first_fail, indomain_min, complete),
    int_search(machine, first_fail, indomain_min, complete)
]) minimize objective;

output [
    "model=pms_time_based\n",
    "status=SATISFIED\n",
    "objective=", show(objective), "\n",
    "tardiness=", show(total_tardiness), "\n",
    "makespan=", show(makespan), "\n",
    "start=", show(start), "\n",
    "machine=", show(machine), "\n"
];
