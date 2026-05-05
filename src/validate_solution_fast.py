#!/usr/bin/env python3
from __future__ import annotations
import argparse, json
from heuristic_solver import load_instance, validate_internal, objective

ap=argparse.ArgumentParser()
ap.add_argument('instance')
ap.add_argument('solution')
args=ap.parse_args()
inst=load_instance(args.instance)
sol=json.load(open(args.solution,encoding='utf-8'))
schedule={int(j['JobId']):(int(j['StartTime']),int(j['MachineId'])) for j in sol['Jobs']}
ok=validate_internal(inst,schedule,verbose=True)
obj,tard,makespan=objective(inst,schedule)
print('Solution is feasible' if ok else 'There are constraint violations, the solution is infeasible')
print(f'Tardiness: {tard}')
print(f'Makespan: {makespan}')
print(f'Total solution cost: {obj}')
raise SystemExit(0 if ok else 1)
