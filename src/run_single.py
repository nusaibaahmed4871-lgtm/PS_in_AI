#!/usr/bin/env python3
from __future__ import annotations
import argparse, csv, subprocess, sys, time
from pathlib import Path
from heuristic_solver import load_instance, solve_heuristic, validate_internal, objective, write_solution, solution_name

ap=argparse.ArgumentParser(); ap.add_argument('instance'); ap.add_argument('--variant',default='time_indexed'); ap.add_argument('--results',default='results'); ap.add_argument('--experiments',default='experiments'); ap.add_argument('--skip-official', action='store_true'); args=ap.parse_args()
inst_path=Path(args.instance); inst=load_instance(inst_path)
t0=time.perf_counter(); res=solve_heuristic(inst,args.variant,time_limit=1); elapsed=time.perf_counter()-t0
print(f"{inst_path.name} {args.variant} {res['status']} obj={res['objective']} time={elapsed:.3f}", flush=True)
row={"Instance":inst_path.name,"Jobs":len(inst.job_ids),"Machines":len(inst.machine_ids),"Resources":len(inst.resource_ids),"Variant":args.variant,"Status":res['status'],"Objective":res['objective'] if res['objective'] is not None else "","Tardiness":res['tardiness'] if res['tardiness'] is not None else "","Makespan":res['makespan'] if res['makespan'] is not None else "","RuntimeSeconds":f"{elapsed:.3f}","InternalFeasible":bool(res['schedule'] and validate_internal(inst,res['schedule']))}
exp=Path(args.experiments); exp.mkdir(exist_ok=True,parents=True); table=exp/'results_table.csv'
if table.exists():
    # avoid duplicate row for same instance+variant
    rows=list(csv.DictReader(open(table,encoding='utf-8')))
    rows=[r for r in rows if not (r['Instance']==row['Instance'] and r['Variant']==row['Variant'])]
    rows.append(row)
else:
    rows=[row]
with open(table,'w',newline='',encoding='utf-8') as f:
    w=csv.DictWriter(f,fieldnames=list(row.keys())); w.writeheader(); w.writerows(rows)
if res['schedule'] and row['InternalFeasible']:
    sol_path=Path(args.results)/solution_name(inst_path); write_solution(sol_path,res['schedule'])
    if not args.skip_official:
        validator=Path(__file__).with_name('official_solution_validator.py')
        out=subprocess.run([sys.executable,str(validator),str(inst_path),str(sol_path)],capture_output=True,text=True)
        text=(out.stdout or '')+(out.stderr or '')
        (exp/(inst_path.stem+'.validator.txt')).write_text(text,encoding='utf-8')
        print(text.strip().split('\n')[-1])
    else:
        (exp/(inst_path.stem+'.validator.txt')).write_text('Fast internal validator: feasible\n',encoding='utf-8')
        print('Fast internal validator: feasible')
