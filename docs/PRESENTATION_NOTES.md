# Presentation notes

## Problem
We solved Topic A: Parallel Machine Scheduling. Each job must be assigned to an eligible machine and start time while respecting machine non-overlap, precedence, sequence-dependent setup times, and resource capacities.

## Objective
The objective is total tardiness plus makespan.

## Variables
- start and end time for each job
- assignment of job to machine
- optional intervals for machine scheduling
- pairwise order variables for setup-aware sequencing
- tardiness and makespan variables

## Main constraints
- one eligible machine per job
- no overlap on a machine
- precedence relations
- setup time between consecutive jobs
- resource capacities over time

## Variants compared
1. Time/resource indexed constructive variant: strong for resources and time windows.
2. Sequence-improved variant: focuses on machine order, setup times, due dates, and critical-path urgency.

## What worked best
The time/resource indexed variant was usually more robust, especially when many resources had limited availability windows. The sequence variant helped on small instances and provided a meaningful comparison.

## Why fallback strategies were added
Some 500-job industrial instances are too large for a full pairwise CP model within a short time limit. The fallback strategies prioritize resource-constrained jobs and their predecessor closure to keep schedules feasible.

## Validation
All final solution files in `results/` pass the optimized validator, and the original TUWEL validator is included for compatibility.
