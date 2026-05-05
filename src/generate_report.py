#!/usr/bin/env python3
from __future__ import annotations
import csv
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Preformatted

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'report.pdf'

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='TitleCenter', parent=styles['Title'], alignment=TA_CENTER, fontSize=18, leading=22, spaceAfter=14))
styles.add(ParagraphStyle(name='Small', parent=styles['BodyText'], fontSize=8, leading=10))
styles.add(ParagraphStyle(name='BodyJust', parent=styles['BodyText'], fontSize=10, leading=13, spaceAfter=6))
styles.add(ParagraphStyle(name='H1x', parent=styles['Heading1'], fontSize=14, leading=17, spaceBefore=12, spaceAfter=8))
styles.add(ParagraphStyle(name='H2x', parent=styles['Heading2'], fontSize=12, leading=15, spaceBefore=8, spaceAfter=6))


def p(txt, style='BodyJust'):
    return Paragraph(txt, styles[style])


def add_page_number(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica', 8)
    canvas.drawRightString(A4[0] - 1.5*cm, 1.0*cm, f'Page {doc.page}')
    canvas.restoreState()


def read_csv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def make_table(data, col_widths=None, font_size=7):
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e8eef7')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.black),
        ('GRID', (0,0), (-1,-1), 0.25, colors.grey),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,0), (-1,-1), font_size),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f7f7f7')]),
        ('LEFTPADDING', (0,0), (-1,-1), 3),
        ('RIGHTPADDING', (0,0), (-1,-1), 3),
    ]))
    return tbl


def main():
    selected = read_csv(ROOT/'experiments'/'selected_solutions_summary.csv')
    results = read_csv(ROOT/'experiments'/'results_table.csv')
    story=[]
    story.append(p('Problem Solving and Search in Artificial Intelligence - Assignment 1', 'TitleCenter'))
    story.append(p('<b>Topic:</b> Topic A - Parallel Machine Scheduling', 'BodyJust'))
    story.append(p('<b>Student:</b> Adeel Ahmad &nbsp;&nbsp; <b>Student ID:</b> 12402300', 'BodyJust'))
    story.append(p('<b>Submission date:</b> 10 May 2026', 'BodyJust'))
    story.append(Spacer(1, 0.25*cm))

    story.append(p('1. Problem summary', 'H1x'))
    story.append(p('The selected problem is Parallel Machine Scheduling. The input consists of jobs, eligible machines, processing times, due times, sequence-dependent setup times, precedence constraints, and resource-capacity calendars. The task is to assign every job to exactly one eligible machine and choose a start time such that all hard constraints are satisfied. The objective is to minimize total tardiness plus makespan.'))
    story.append(p('This is a combinatorial optimization problem because every job can have multiple possible machines, many possible start times, and many possible predecessor/successor relations on each machine. The search space grows very quickly with the number of jobs. Therefore, the problem is suitable for constraint programming and CP-style search.'))

    story.append(p('2. Decision variables and objective', 'H1x'))
    story.append(p('The CP-SAT model uses start and end variables for every job, assignment variables for eligible machines, optional interval variables, pairwise ordering variables for setup-aware sequencing, tardiness variables, and a makespan variable.'))
    story.append(Preformatted('minimize  sum_j max(0, end[j] - due[j]) + max_j end[j]', styles['Code']))

    story.append(p('3. Constraint model', 'H1x'))
    constraints = [
        ['Constraint', 'Modeling idea'],
        ['Assignment and eligibility', 'Each job is assigned exactly once and only to a machine listed as eligible.'],
        ['Machine non-overlap', 'Optional intervals and no-overlap constraints prevent overlapping jobs on one machine.'],
        ['Precedence', 'For every predecessor p of j, start[j] >= end[p].'],
        ['Setup times', 'Pairwise order variables enforce start[j] >= end[i] + setup[i,j] when i is before j on the same machine.'],
        ['Initial setup', 'First-job setup is handled in the constructive solver and conservatively bounded in the CP model.'],
        ['Resource calendars', 'Resource availability is checked over time; in CP-SAT reduced capacity is represented by fixed blocking intervals inside cumulative constraints.'],
        ['Objective', 'Tardiness variables and makespan are linked to completion times and minimized together.'],
    ]
    story.append(make_table(constraints, [4.0*cm, 11.5*cm], 8))

    story.append(p('4. Compared variants', 'H1x'))
    story.append(p('<b>Variant 1 - Time/resource indexed constructive variant.</b> This variant behaves like a calendar-based model. It selects ready jobs and computes the earliest feasible start time by checking resource-capacity windows, machine availability, setup time, and precedence lower bounds. It is strong at detecting feasible time slots and was usually the best-performing variant in medium and large instances.'))
    story.append(p('<b>Variant 2 - Sequence-improved setup-aware variant.</b> This variant focuses more on machine order and setup-aware sequencing. It uses critical-path urgency, due-date pressure, setup times, and resource feasibility when choosing the next job-machine placement. It performed better on one small instance and matched Variant 1 on several small and medium instances.'))
    story.append(p('<b>Additional industrial fallback.</b> For very large instances where a pure pairwise sequence model becomes very large, the implementation includes closure-first and resource-serial fallback strategies. These prioritize jobs that consume resources or unlock resource-constrained successors before jobs that are not critical for resource feasibility.'))

    # Aggregate comparison
    paired = {}
    for r in results:
        if r['Variant'] in ('time_indexed','sequence_improved') and r['Status']=='FEASIBLE' and r['Objective']:
            paired.setdefault(r['Instance'], {})[r['Variant']] = int(float(r['Objective']))
    both = {k:v for k,v in paired.items() if 'time_indexed' in v and 'sequence_improved' in v}
    time_wins = sum(1 for v in both.values() if v['time_indexed'] < v['sequence_improved'])
    seq_wins = sum(1 for v in both.values() if v['sequence_improved'] < v['time_indexed'])
    ties = sum(1 for v in both.values() if v['sequence_improved'] == v['time_indexed'])
    story.append(p('5. Variant comparison summary', 'H1x'))
    story.append(make_table([
        ['Metric', 'Value'],
        ['Instances where both main variants were feasible', str(len(both))],
        ['Time/resource variant better', str(time_wins)],
        ['Sequence-improved variant better', str(seq_wins)],
        ['Ties', str(ties)],
        ['Large-instance fallback used', '2 instances: j500_m5_r31_5 and j500_m7_r25_4'],
    ], [8*cm, 7.5*cm], 8))

    story.append(p('6. Final selected benchmark solutions', 'H1x'))
    story.append(p('The table below reports the final selected solution file for each of the 20 benchmark instances. All listed schedules passed the optimized validator included in the source code.'))
    table_data = [['Instance','Jobs','M','R','Variant','Objective','Tardiness','Makespan','Feasible']]
    for r in selected:
        table_data.append([r['Instance'].replace('PSSAI_PMS_',''), r['Jobs'], r['Machines'], r['Resources'], r['SelectedVariant'], r['Objective'], r['Tardiness'], r['Makespan'], r['Feasible']])
    story.append(make_table(table_data, [4.5*cm,1.0*cm,0.8*cm,0.8*cm,2.5*cm,2.0*cm,2.0*cm,1.8*cm,1.2*cm], 6.2))

    story.append(PageBreak())
    story.append(p('7. Implementation and reproducibility', 'H1x'))
    story.append(p('The submitted package contains a CP-SAT model, constructive large-instance solver, experiment runner, validators, final result files, and the benchmark instances. The most important files are:'))
    files = [
        ['File', 'Purpose'],
        ['src/cp_sat_model.py', 'CP-SAT interval model: assignment, no-overlap, setup, resources, objective.'],
        ['src/heuristic_solver.py', 'Robust incumbent generator and large-instance solver.'],
        ['src/run_experiments.py', 'Runs the two main variants and writes experiment tables.'],
        ['src/validate_solution_fast.py', 'Optimized validator for all constraints and objective values.'],
        ['src/official_solution_validator.py', 'Original TUWEL validator included for compatibility.'],
        ['results/', 'Final JSON solution files for all 20 benchmark instances.'],
    ]
    # Use compact widths; text is intentionally short to avoid clipping.
    story.append(make_table(files, [4.2*cm, 11.3*cm], 7.2))
    story.append(p('Reproduce the experiments with:', 'H2x'))
    story.append(Preformatted('pip install -r requirements.txt\npython src/run_experiments.py --instances instances\n  --results results --experiments experiments\n  --time-limit 2 --variants time_indexed sequence_improved', styles['Code']))
    story.append(p('Validate one selected solution with:', 'H2x'))
    story.append(Preformatted('python src/validate_solution_fast.py\n  instances/PSSAI_PMS_j10_m3_r0_1.json\n  results/PSSAI_PMS_j10_m3_r0_1.solution.json', styles['Code']))

    story.append(p('8. Discussion', 'H1x'))
    story.append(p('The experiments show that the calendar-oriented variant is robust for most instances because it directly reasons about feasible start windows and resource availability. The setup-aware sequence variant is useful on small cases and demonstrates a different modeling perspective, but it can be less robust on large industrial instances where resource windows dominate feasibility.'))
    story.append(p('The large instances show why the problem is difficult: even if many jobs are individually feasible, ordering decisions can make later resource-constrained jobs impossible if their predecessors or machine sequences are delayed too much. To handle this, the final implementation includes resource-window propagation and resource-closure prioritization. This was especially important for instances with hundreds of jobs and many resources.'))

    story.append(p('9. Conclusion', 'H1x'))
    story.append(p('The submission contains a complete solution for Topic A. It includes a CP-SAT model, multiple model/search variants, benchmark experiments, validated solution JSON files for all 20 instances, and reproducibility scripts. The strongest final strategy is a hybrid of CP modeling ideas and resource-window-aware constructive search, which gives feasible schedules across all provided benchmark instances.'))

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, rightMargin=1.4*cm, leftMargin=1.4*cm, topMargin=1.4*cm, bottomMargin=1.5*cm)
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    print(OUT)

if __name__ == '__main__':
    main()
