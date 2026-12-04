"""Run one solver on one PDDL problem file and print one line of JSON with the result.

    python run_one.py --solver bt     --problem instances/nights_20.pddl --timeout 60
    python run_one.py --solver fc     --problem ...    # forward checking + branch and bound
    python run_one.py --solver cpsat  --problem ...
    python run_one.py --solver enhsp  --problem ...    # enhsp-opt on the PDDL directly

run_experiments.py calls this once per solver and problem, each in a fresh Python
process. That matters because csp_model.py and the runners read the problem when
they are imported, and keep their counters in module globals.

Statuses: optimal (best plan, proven), infeasible (proven that no plan exists),
timeout (ran out of time; `cost` is the best plan found so far, if any), error.
Every plan returned is checked against the constraints in csp_model.py (`valid`).
"""

import argparse
import contextlib
import copy
import importlib
import io
import json
import os
import re
import signal
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class OutOfTime(Exception):
    pass


def run_branch_and_bound(module_name, search_name, timeout):
    # Shared by backtracking and forward checking: both keep their best plan and
    # node count in module globals, so a timeout can still report them.
    runner = importlib.import_module(module_name)
    search = getattr(runner, search_name)
    domains = copy.deepcopy(runner.domains)     # forward checking edits its domains

    def on_alarm(signum, frame):
        raise OutOfTime
    signal.signal(signal.SIGALRM, on_alarm)
    runner.trace.start = time.time()
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        search(runner.variables, domains, runner.constraints)
        finished = True
    except OutOfTime:
        finished = False
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    elapsed = runner.trace.elapsed()

    solution = runner.best_solution
    if finished:
        status = "optimal" if solution else "infeasible"
    else:
        status = "timeout"
    return {"status": status, "solution": solution, "nodes": runner.nodes,
            "nodes_unit": "values tried", "time_s": elapsed, "plans_found": runner.trace.plans,
            "backtracks": runner.trace.backtracks}


def run_cpsat(timeout):
    from ortools.sat.python import cp_model
    cp = importlib.import_module("run_cp-sat")       # builds the model on import
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1                # same as run_cp-sat.py
    solver.parameters.max_time_in_seconds = timeout
    printer = cp.InterimPlanPrinter()
    status = solver.solve(cp.model, printer)
    name = solver.status_name(status)
    solution = cp.decode(solver) if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None
    status = {"OPTIMAL": "optimal", "FEASIBLE": "timeout", "INFEASIBLE": "infeasible",
              "UNKNOWN": "timeout"}.get(name, "error")
    return {"status": status, "solution": solution, "nodes": solver.num_branches,
            "nodes_unit": "branches", "time_s": solver.wall_time,
            "plans_found": len(printer.events), "backtracks": solver.num_conflicts}


def enhsp_stat(log, label):
    # one number from ENHSP's end-of-search summary, e.g. "Expanded Nodes:456"
    found = re.findall(rf"^{re.escape(label)}:\s*([\d.]+)", log, re.MULTILINE)
    return int(float(found[-1])) if found else None


def run_enhsp(timeout):
    from unified_planning.shortcuts import OneshotPlanner
    from csp_model import problem, night_vars, mode_vars    # same PDDL file, already parsed

    log = io.StringIO()
    start = time.time()
    with OneshotPlanner(name="enhsp-opt") as planner:
        result = planner.solve(problem, timeout=timeout, output_stream=log)
    wall = time.time() - start
    log = log.getvalue()

    solution = None
    if result.plan is not None:
        # one stay action per night, travel actions in between -> csp_model's format
        nights, travel = [], {}
        for action in result.plan.actions:
            args = [str(p) for p in action.actual_parameters]
            if action.action.name == "stay":            # stay(traveler, city, night, next)
                nights.append(args[1])
            else:                                       # travel(traveler, from, to, mode)
                travel[f"mode{len(nights)}"] = args[3]
        solution = dict(zip(night_vars, nights))
        solution.update({m: travel.get(m, "stay") for m in mode_vars})

    name = result.status.name
    status = {"SOLVED_OPTIMALLY": "optimal", "SOLVED_SATISFICING": "timeout",
              "UNSOLVABLE_PROVEN": "infeasible", "UNSOLVABLE_INCOMPLETELY": "infeasible",
              "TIMEOUT": "timeout", "MEMOUT": "memout"}.get(name, "error")
    # "Planning Time" rather than "Search Time": ENHSP prints Search Time 0 when it
    # proves there is no plan. The two differ by a few ms on solved problems.
    search_ms = enhsp_stat(log, "Planning Time (msec)")
    out = {"status": status, "solution": solution, "nodes": enhsp_stat(log, "Expanded Nodes"),
           "nodes_unit": "states expanded",
           "time_s": search_ms / 1000 if search_ms is not None else wall,
           "plans_found": 1 if solution else 0, "backtracks": None,
           "dead_ends": enhsp_stat(log, "Number of Dead-Ends detected"),
           "planner_status": name}
    if status == "error":
        out["error"] = f"planner status {name}: " + log[-500:]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--solver", required=True, choices=["bt", "fc", "cpsat", "enhsp"])
    parser.add_argument("--problem", required=True, help="PDDL problem file")
    parser.add_argument("--timeout", type=float, default=60, help="seconds")
    args = parser.parse_args()

    # csp_model.py reads this when it is imported (below, inside the runners)
    os.environ["TRAVEL_PROBLEM"] = str(Path(args.problem).resolve())
    sys.path[:0] = [str(ROOT / "csp"), str(ROOT / "pddl")]
    sys.setrecursionlimit(10_000)

    start = time.time()
    captured = io.StringIO()                  # the runners print every plan they find
    try:
        with contextlib.redirect_stdout(captured):
            if args.solver == "bt":
                result = run_branch_and_bound("run_backtracking_bnb", "backtracking_search",
                                              args.timeout)
            elif args.solver == "fc":
                result = run_branch_and_bound("run_forwardchecking_bnb",
                                              "forwardchecking_search", args.timeout)
            elif args.solver == "cpsat":
                result = run_cpsat(args.timeout)
            else:
                result = run_enhsp(args.timeout)
            from csp_model import constraints, cal_cost
    except Exception:
        print(json.dumps({"status": "error", "error": traceback.format_exc()[-1500:],
                          "total_time_s": time.time() - start}))
        return

    # Check the plan against csp_model.py, whichever solver produced it
    solution = result.pop("solution")
    result["cost"] = cal_cost(solution) if solution else None
    result["valid"] = all(c(solution) for c in constraints) if solution else None
    result["total_time_s"] = time.time() - start        # includes parsing / model building
    result["plan"] = solution
    print(json.dumps(result, default=str))


if __name__ == "__main__":
    main()
