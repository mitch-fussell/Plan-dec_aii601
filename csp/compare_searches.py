# Runs the three cost-minimising CSP searches plus the ENHSP planner baseline and
# writes their "thinking" side by side into one file: search_comparison.md
#
#   1. backtracking + branch and bound   (run_backtracking_bnb.py)
#   2. forward checking + branch and bound (run_forwardchecking_bnb.py)
#   3. CP-SAT                             (run_cp-sat.py)
#   4. ENHSP (enhsp-opt) on the PDDL files (../pddl/run_enhsp.py), the baseline
#
# Usage:  python compare_searches.py

import contextlib
import copy
import importlib
import io
import re
import sys
import time
from pathlib import Path

from ortools.sat.python import cp_model

from csp_model import lodging, night_vars, mode_vars, constraints, cal_cost

output_file = Path(__file__).resolve().parent / "search_comparison.md"
pddl_dir = Path(__file__).resolve().parent.parent / "pddl"
bt_label, fc_label, cp_label, eh_label = "Backtracking + B&B", "Forward checking + B&B", "CP-SAT", "ENHSP (baseline)"


def run_backtracking():
    log = io.StringIO()
    with contextlib.redirect_stdout(log):          # keep its printed log for the report
        bt = importlib.import_module("run_backtracking_bnb")
        bt.trace.start = time.time()                # don't count PDDL parsing on import
        bt.backtracking_search(bt.variables, bt.domains, bt.constraints)
        bt.trace.summary()
    return bt.trace, log.getvalue()


def run_forwardchecking():
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        fc = importlib.import_module("run_forwardchecking_bnb")
        fc.trace.start = time.time()
        fc.forwardchecking_search(fc.variables, copy.deepcopy(fc.domains), fc.constraints)
        fc.trace.summary()
    return fc.trace, log.getvalue()


def run_cpsat():
    cp = importlib.import_module("run_cp-sat")
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.log_search_progress = True
    solver.parameters.log_to_stdout = False        # send the C++ log to the callback instead
    lines = []
    solver.log_callback = lines.append
    printer = cp.InterimPlanPrinter()
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        status = solver.solve(cp.model, printer)
    return solver, status, printer, log.getvalue(), "\n".join(lines)


def enhsp_stat(log, label):
    # pull one number out of ENHSP's end-of-search summary, e.g. "Expanded Nodes:456"
    found = re.findall(rf"^{re.escape(label)}:\s*([\d.]+)", log, re.MULTILINE)
    return int(float(found[-1])) if found else None


def run_enhsp():
    sys.path.insert(0, str(pddl_dir))
    from run_enhsp import plan_cost
    from unified_planning.io import PDDLReader
    from unified_planning.shortcuts import OneshotPlanner, get_environment

    get_environment().credits_stream = None
    problem = PDDLReader().parse_problem(str(pddl_dir / "travel_plan_domain.pddl"),
                                         str(pddl_dir / "travel_plan_problem.pddl"))
    log = io.StringIO()
    start = time.time()
    with OneshotPlanner(name="enhsp-opt") as planner:
        result = planner.solve(problem, output_stream=log)
    wall = time.time() - start
    log = log.getvalue()

    # Turn the plan (one stay action per night, travel actions in between) into the
    # same nights/travel format as the CSP solvers, so it can be checked against
    # csp_model.py's constraints and drawn in the same way.
    nights, travel = [], {}
    for action in result.plan.actions:
        args = [str(p) for p in action.actual_parameters]
        if action.action.name == "stay":            # stay(traveler, city, night, next)
            nights.append(args[1])
        else:                                       # travel(traveler, from, to, mode)
            travel[f"mode{len(nights)}"] = args[3]  # leg between night k and k+1
    solution = {v: c for v, c in zip(night_vars, nights)}
    solution.update({m: travel.get(m, "stay") for m in mode_vars})

    cost = int(plan_cost(problem, result.plan).constant_value())   # simulator returns an FNode
    stats = {label: enhsp_stat(log, label) for label in
             ["Expanded Nodes", "States Evaluated", "Number of Dead-Ends detected",
              "Planning Time (msec)", "Search Time (msec)", "Grounding Time", "h(I)"]}
    event = {"plan": 1, "cost": cost, "nodes": stats["Expanded Nodes"],
             "nights": nights, "travel": travel}
    return {"result": result, "cost": cost, "wall": wall, "stats": stats, "event": event,
            "passes_csp": all(c(solution) for c in constraints),
            "csp_cost": cal_cost(solution), "log": log}


# Plain-English meaning of each constraint in csp_model.py (for section 4)
constraint_info = {
    "arrive_in_dublin":    "Night 1 is in Dublin",
    "leave_from_am":       "Night 13 is in Amsterdam",
    "rome_on_night9":      "Night 9 is in Rome",
    "rome_on_night10":     "Night 10 is in Rome",
    "one_night_in_dublin": "At most one night in Dublin",
    "most_days_in_paris":  "Paris gets more nights than any other city",
    "every_city_visited":  "Every city gets at least one night",
    "unbroken_blocks":     "Each city's nights are back to back (no returning)",
    "same_city":           "No travel mode on nights you stay put",
    "diff_city":           "Moving city needs a route that exists for that mode",
    "budget":              "Total cost stays within $3,500",
}


def n(x):
    # 15576 -> "15,576"
    return f"{x:,}" if isinstance(x, int) else str(x)


def money(x):
    return f"${int(x):,}"


def table(header, rows, align=None):
    # align: string of 'l'/'r' per column, e.g. "lrr" (numbers read best right-aligned)
    align = align or "l" * len(header)
    sep = ["---:" if a == "r" else ":---" for a in align]
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(sep) + " |"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def itinerary(nights, travel):
    # nights ['dublin', 'paris', 'paris', ...] + travel {'mode1': 'plane', ...}
    # -> "Dublin (1) —plane→ Paris (7) —train→ ..."
    blocks = []
    for c in nights:
        if blocks and blocks[-1][0] == c:
            blocks[-1][1] += 1
        else:
            blocks.append([c, 1])
    legs = list(travel.values())     # one leg per change of city, in order
    out = f"{blocks[0][0].title()} ({blocks[0][1]})"
    for (c, k), leg in zip(blocks[1:], legs):
        out += f" —{leg}→ {c.title()} ({k})"
    return out


def times_fewer(a, b):
    return f"{a / b:.1f}×" if b else "∞×"


def main():
    bt, bt_log = run_backtracking()
    fc, fc_log = run_forwardchecking()
    solver, status, cp_printer, cp_log, cp_engine_log = run_cpsat()
    cp_cost = int(solver.objective_value)
    eh = run_enhsp()
    eh_stats = eh["stats"]
    eh_search = eh_stats["Search Time (msec)"] / 1000

    events = {bt_label: bt.events, fc_label: fc.events, cp_label: cp_printer.events, eh_label: [eh["event"]]}
    fastest = min([(bt.elapsed(), bt_label), (fc.elapsed(), fc_label), (solver.wall_time, cp_label),
                   (eh_search, eh_label)])[1]
    agree = bt.best_cost == fc.best_cost == cp_cost == eh["cost"]

    md = ["# Search comparison: how each solver reaches the cheapest plan", "",
          "Generated by `python compare_searches.py`. The three CSP searches minimise total "
          "cost under the same constraints from `csp_model.py`. The ENHSP baseline "
          "(`enhsp-opt`) solves the original PDDL files in `pddl/` directly; its plan is "
          "then decoded and checked against the same `csp_model.py` constraints.", ""]

    # 0. Headline findings, worked out from the numbers below
    md += ["## At a glance", ""]
    md.append(f"- **Best plan:** {money(bt.best_cost)} — "
              + ("all four solvers agree and each proved it optimal."
                 if agree else f"solvers disagree (BT {money(bt.best_cost)}, "
                 f"FC {money(fc.best_cost)}, CP-SAT {money(cp_cost)}, "
                 f"ENHSP {money(eh['cost'])})!"))
    md.append(f"- **Forward checking vs backtracking:** forward checking tried "
              f"{times_fewer(bt.nodes, fc.nodes)} fewer values ({n(fc.nodes)} vs {n(bt.nodes)}) "
              f"and reached its first plan {times_fewer(bt.events[0]['nodes'], fc.events[0]['nodes'])} "
              f"sooner, but each step costs more (it prunes future domains), so it took "
              f"{fc.elapsed():.2f}s vs {bt.elapsed():.2f}s.")
    md.append(f"- **CP-SAT:** found only {len(cp_printer.events)} plans on the way, needing "
              f"{n(solver.num_branches)} branches and {n(solver.num_conflicts)} conflicts. "
              f"It skips most intermediate plans because its LP lower bound "
              f"({money(cp_printer.events[0]['bound'])}) guides it towards cheap regions early.")
    md.append(f"- **ENHSP (baseline):** a state-space planner, not a CSP solver. It searches "
              f"forward one action at a time (A* guided by an admissible heuristic), so it "
              f"returns only the optimal plan, after expanding {n(eh_stats['Expanded Nodes'])} "
              f"states and discarding {n(eh_stats['Number of Dead-Ends detected'])} dead ends. "
              f"Its own search took {eh_search:.2f}s, but the whole call took {eh['wall']:.1f}s; "
              f"the rest is starting Java, parsing and grounding the PDDL "
              f"(grounding alone: {eh_stats['Grounding Time']} ms). Its plan "
              + ("passes" if eh["passes_csp"] else "**fails**")
              + " every constraint in `csp_model.py`.")
    md.append(f"- **Fastest search:** {fastest} (ENHSP judged by its reported search time, "
              f"not the full call).")
    md += ["", "> **Units differ.** For the hand-written searches a *node* is one value tried. "
           "CP-SAT counts *branches* (decisions) and also does a lot of work outside them "
           "(presolve, propagation, LP bounds). ENHSP counts *expanded states*, where each "
           "state is a partial itinerary after one PDDL action (a night's stay or a journey). "
           "Compare these numbers loosely.", ""]

    # 1. Final results
    md += ["## 1. Final results", ""]
    eh_optimal = eh["result"].status.name == "SOLVED_OPTIMALLY"
    md.append(table(["Metric", bt_label, fc_label, cp_label, eh_label, "What it means"], [
        ["Cheapest cost", money(bt.best_cost), money(fc.best_cost), money(cp_cost),
         money(eh["cost"]), "Cost of the best plan found"],
        ["Proven optimal?", "Yes", "Yes", "Yes" if solver.status_name(status) == "OPTIMAL"
         else solver.status_name(status), "Yes" if eh_optimal else eh["result"].status.name,
         "BT/FC: searched every branch. CP-SAT: bound met cost. "
         "ENHSP: A* with an admissible heuristic"],
        ["Values tried / branches / states expanded", n(bt.nodes), n(fc.nodes),
         n(solver.num_branches), n(eh_stats["Expanded Nodes"]),
         "Total search effort (lower is better)"],
        ["…until first plan", n(bt.events[0]["nodes"]), n(fc.events[0]["nodes"]),
         n(cp_printer.events[0]["nodes"]), n(eh_stats["Expanded Nodes"]),
         "Effort before having *any* valid plan"],
        ["Plans found on the way", n(bt.plans), n(fc.plans), n(len(cp_printer.events)), "1",
         "Each one cheaper than the last"],
        ["Backtracks / conflicts", n(bt.backtracks), n(fc.backtracks), n(solver.num_conflicts),
         "—", "Times the search undid a choice"],
        ["Branch-and-bound cuts", n(bt.bound_cuts), n(fc.bound_cuts), "—", "—",
         "Branches dropped because they already cost ≥ best"],
        ["Domain wipe-outs / dead ends", "—", n(fc.wipeouts), "—",
         n(eh_stats["Number of Dead-Ends detected"]),
         "FC: a future variable left with no values. ENHSP: a state the heuristic "
         "showed can't reach the goal"],
        ["States evaluated", "—", "—", "—", n(eh_stats["States Evaluated"]),
         "ENHSP: states generated and scored by the heuristic"],
        ["Time", f"{bt.elapsed():.2f}s", f"{fc.elapsed():.2f}s", f"{solver.wall_time:.2f}s",
         f"{eh_search:.2f}s ({eh['wall']:.1f}s total)",
         "Search time. ENHSP's total also includes starting Java and grounding"],
    ], align="lrrrrl"))
    md.append("")

    # 2. Path to the optimum: one row per distinct cost, one column per search
    md += ["## 2. Path to the optimum", "",
           "Every plan cost any search reported, from most to least expensive. Each cell "
           "says how much effort that search had spent when it found the plan "
           "(values tried, branches for CP-SAT, or states expanded for ENHSP). **—** means "
           "the search jumped straight past that cost. ENHSP only ever reports one plan: "
           "A* stops at the first goal it reaches, which is already the cheapest.", ""]
    costs = sorted({e["cost"] for evs in events.values() for e in evs}, reverse=True)
    rows = []
    prev = None
    for cost in costs:
        saving = "—" if prev is None else f"−{money(prev - cost)}"
        label = f"**{money(cost)}** (optimal)" if cost == costs[-1] else money(cost)
        row = [label, saving]
        for evs in events.values():
            e = next((e for e in evs if e["cost"] == cost), None)
            row.append("—" if e is None else n(e["nodes"]))
        rows.append(row)
        prev = cost
    md.append(table(["Plan cost", "Saving", f"{bt_label} (values tried)", f"{fc_label} (values tried)",
                     f"{cp_label} (branches)", f"{eh_label} (states expanded)"], rows, align="rrrrrr"))
    md.append("")

    # 3. What each plan looks like
    md += ["## 3. The plans", "",
           "City (nights there), with the transport used between cities. "
           "Lodging is the room cost; travel is fares for both travellers.", ""]
    plans = {}
    for evs in events.values():
        for e in evs:
            plans.setdefault(e["cost"], e)
    for c in costs:
        p = plans[c]
        stay = sum(lodging[city] for city in p["nights"])
        tag = " — **optimal**" if c == costs[-1] else ""
        md.append(f"- **{money(c)}**{tag}  \n"
                  f"  {itinerary(p['nights'], p['travel'])}  \n"
                  f"  lodging {money(stay)} + travel {money(c - stay)}")
    md.append("")

    # 4. Which constraints did the work
    md += ["## 4. Which constraints did the work", "",
           "How many candidate values each constraint ruled out. Backtracking only "
           "discovers a violation when it *tries* a value; forward checking removes "
           "values from future variables *ahead of time*, so it almost never has to "
           "reject a value it tries. CP-SAT compiles constraints into its own internal "
           "form, so it has no per-constraint count (see the presolve summary in its log). "
           "ENHSP works on the PDDL actions, preconditions and goal rather than these "
           "constraints, so it has no count either.", ""]
    names = sorted(set(bt.rejected) | set(fc.rejected) | set(fc.pruned),
                   key=lambda k: -(bt.rejected[k] + fc.rejected[k] + fc.pruned[k]))
    rows = []
    for k in names:
        fc_cell = n(fc.pruned[k])
        if fc.rejected[k]:
            fc_cell += f" (+{n(fc.rejected[k])} on try)"
        rows.append([f"`{k}`", constraint_info.get(k, ""), n(bt.rejected[k]), fc_cell])
    rows.append(["**Total**", "", f"**{n(sum(bt.rejected.values()))}**",
                 f"**{n(sum(fc.pruned.values()) + sum(fc.rejected.values()))}**"])
    md.append(table(["Constraint", "Rule", f"{bt_label}: rejected when tried",
                     f"{fc_label}: pruned ahead"], rows, align="llrr"))
    md.append("")

    # 5. Raw logs
    md += ["## 5. Full logs", "", "Expand for the raw output of each search.", ""]
    for title, text in [(bt_label, bt_log), (fc_label, fc_log), (f"{cp_label} (interim plans)", cp_log),
                        (f"{cp_label} (solver log, log_search_progress)", cp_engine_log),
                        (f"{eh_label} (planner log)", eh["log"])]:
        md += [f"<details><summary>{title}</summary>", "", "```", text.rstrip(), "```", "",
               "</details>", ""]

    output_file.write_text("\n".join(md))
    print(f"Wrote {output_file}")


if __name__ == "__main__":
    main()
