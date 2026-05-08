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

% Heuristic solution generated from Python heuristic_solver.py
int: heuristic_objective;
int: heuristic_tardiness;
int: heuristic_makespan;
array[JOBS] of int: heuristic_start;
array[JOBS] of int: heuristic_machine;

% LNS / repair parameters.
% Jobs that are late in the heuristic or every lns_step-th job are released.
% Other jobs stay close to the heuristic solution.
int: lns_window = 100;
int: lns_step = 3;

array[JOBS] of var 0..horizon: start;
array[JOBS] of var 0..horizon: finish;
array[JOBS] of var MACHINES: machine;

array[JOBS, MACHINES] of var bool: assigned;
array[JOBS, JOBS, MACHINES] of var bool: before;

array[JOBS] of var 0..horizon: tardiness;
var 0..horizon: makespan;
var 0..(horizon * n_jobs): total_tardiness;
var 0..(horizon * n_jobs): objective;

% A job is released into the neighborhood if:
% 1. it is tardy in the heuristic schedule, or
% 2. it is every lns_step-th job.
function bool: released(int: j) =
    (heuristic_start[j] + p[j] > due[j]) \/ (j mod lns_step = 0);

% Finish time
constraint forall(j in JOBS)(
    finish[j] = start[j] + p[j]
);

% Link integer machine variable with Boolean assignment variables
constraint forall(j in JOBS, m in MACHINES)(
    assigned[j, m] <-> (machine[j] = m)
);

% Each job is assigned to exactly one machine
constraint forall(j in JOBS)(
    sum(m in MACHINES)(bool2int(assigned[j, m])) = 1
);

% Eligibility
constraint forall(j in JOBS, m in MACHINES where eligible[j, m] = 0)(
    not assigned[j, m]
);

% Fixed jobs, if the instance contains them
constraint forall(j in JOBS where fixed_start[j] >= 0)(
    start[j] = fixed_start[j]
);

constraint forall(j in JOBS where fixed_machine[j] >= 1)(
    machine[j] = fixed_machine[j]
);

% Precedence constraints
constraint forall(i, j in JOBS where pred[i, j] = 1)(
    finish[i] <= start[j]
);

% If job i is before job j on machine m, setup time must be respected
constraint forall(i, j in JOBS, m in MACHINES where i != j)(
    before[i, j, m] ->
    (
        assigned[i, m] /\
        assigned[j, m] /\
        finish[i] + setup[i, j] <= start[j]
    )
);

% If two jobs are on the same machine, one must be before the other
constraint forall(i, j in JOBS, m in MACHINES where i < j)(
    (assigned[i, m] /\ assigned[j, m]) ->
    (before[i, j, m] \/ before[j, i, m])
);

% Avoid opposite orderings
constraint forall(i, j in JOBS, m in MACHINES where i != j)(
    before[i, j, m] -> not before[j, i, m]
);

% Initial setup for the first job on each machine
constraint forall(j in JOBS, m in MACHINES)(
    (
        assigned[j, m] /\
        forall(i in JOBS where i != j)(not before[i, j, m])
    )
    ->
    start[j] >= initial_setup[j]
);

% Resource capacity constraints
constraint forall(r in RESOURCES)(
    cumulative(
        [start[j] | j in JOBS] ++ [block_start[r, b] | b in BLOCKS],
        [p[j] | j in JOBS] ++ [block_duration[r, b] | b in BLOCKS],
        [demand[j, r] | j in JOBS] ++ [block_demand[r, b] | b in BLOCKS],
        max_cap[r]
    )
);

% LNS repair neighborhood:
% Released jobs are free.
% Non-released jobs keep the heuristic machine and stay close to heuristic start time.
constraint forall(j in JOBS where not released(j))(
    machine[j] = heuristic_machine[j] /\
    start[j] >= max(0, heuristic_start[j] - lns_window) /\
    start[j] <= min(horizon - p[j], heuristic_start[j] + lns_window)
);

% Tardiness
constraint forall(j in JOBS)(
    tardiness[j] >= finish[j] - due[j] /\
    tardiness[j] >= 0
);

% Makespan
constraint forall(j in JOBS)(
    makespan >= finish[j]
);

% Objective
constraint total_tardiness = sum(j in JOBS)(tardiness[j]);
constraint objective = total_tardiness + makespan;

% The repair model tries to improve or match the heuristic solution.
constraint objective <= heuristic_objective;

solve
:: seq_search([
    int_search(start, first_fail, indomain_min, complete),
    int_search(machine, first_fail, indomain_min, complete)
])
minimize objective;

output [
    "model=pms_lns_repair\n",
    "status=SATISFIED\n",
    "lns_window=", show(lns_window), "\n",
    "lns_step=", show(lns_step), "\n",
    "heuristic_objective=", show(heuristic_objective), "\n",
    "heuristic_tardiness=", show(heuristic_tardiness), "\n",
    "heuristic_makespan=", show(heuristic_makespan), "\n",
    "objective=", show(objective), "\n",
    "tardiness=", show(total_tardiness), "\n",
    "makespan=", show(makespan), "\n",
    "start=", show(start), "\n",
    "machine=", show(machine), "\n"
];
