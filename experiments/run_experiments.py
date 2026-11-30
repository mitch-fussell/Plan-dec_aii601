"""Run every solver on a family of generated problems, to find where each one breaks.

    python run_experiments.py --quick                  # small version, a few minutes
    python run_experiments.py                          # every axis (can take an hour or more)
    python run_experiments.py --axes nights budget --timeout 120

Each axis changes one thing from the real trip and keeps the rest fixed:

    nights   longer trips: 13 -> 60 nights
    cities   more cities: 5 -> 10 (the extra ones are made up), 13 nights
    budget   the real trip with the budget tightened until no plan exists
    no_rome  longer trips without the "Rome on nights 9-10" rule (looser problem)
    routes   a fraction of the routes removed at random (sparser network)
    prices   every price scaled by a random factor in 1 +/- 20%, several seeds

Budgets: the real trip's $3,500 is about 1.12x its cheapest plan ($3,128). On the
nights, cities, no_rome, and routes axes a bigger trip costs more, so a fixed
$3,500 would just make it impossible. Instead each problem is first solved with
no budget (by CP-SAT, not timed), and its budget is set to 1.12x that cheapest
cost, so every problem is as tight as the real one. The budget axis uses
multiples of the real trip's cheapest cost; the prices axis keeps the real $3,500.

Each solver runs in its own process (run_one.py) with a time limit. On the
nights, cities and no_rome axes, once a solver runs out of time it is skipped on
the bigger problems further along that axis (status "skipped").

Output:
    instances/*.pddl          the generated problems
    results/results.csv       one row per solver run
    results/summary.md        one table per axis, plus any disagreements
"""

import argparse
import csv
import hashlib
import json
import math
import statistics
import subprocess
import sys
import time
from pathlib import Path

from make_instance import make_problem

HERE = Path(__file__).resolve().parent
SOLVERS = ["bt", "fc", "cpsat", "enhsp"]
SOLVER_NAMES = {"bt": "Backtracking + B&B", "fc": "Forward checking + B&B",
                "cpsat": "CP-SAT", "enhsp": "ENHSP"}
REAL_TIGHTNESS = 1.12          # $3,500 / $3,128, the real trip's budget over its cheapest plan
GROWING_AXES = {"nights", "cities", "no_rome"}    # later problems are bigger: skip after a timeout


def axes(quick):
    # Each entry: (label, settings for make_problem, budget rule)
    # Budget rule: ("calibrated", factor), ("fixed", dollars) or ("none",)
    cal = ("calibrated", REAL_TIGHTNESS)
    nights = [13, 16, 20, 25] if quick else [13, 16, 20, 25, 30, 40, 50, 60]
    extra = [0, 1, 2, 3] if quick else [0, 1, 2, 3, 4, 5]
    factors = [1.5, 1.12, 1.0, 0.99] if quick else [1.5, 1.25, 1.12, 1.05, 1.02, 1.0, 0.99, 0.95]
    free_nights = [13, 16, 20] if quick else [13, 16, 20, 25, 30]
    drops = [(0.0, 1), (0.3, 1)] if quick else [(0.0, 1)] + [(d, s) for d in (0.2, 0.4, 0.6)
                                                             for s in (1, 2, 3)]
    seeds = range(1, 4) if quick else range(1, 11)
    return {
        "nights": [(f"{n} nights", {"nights": n}, cal) for n in nights],
        "cities": [(f"{5 + e} cities", {"extra_cities": e}, cal) for e in extra],
        "budget": [("no budget", {}, ("none",))]
                  + [(f"{f:g}x cheapest", {}, ("calibrated", f)) for f in factors],
        "no_rome": [(f"{n} nights, no Rome rule", {"nights": n, "rome_nights": ()}, cal)
                    for n in free_nights],
        "routes": [(f"drop {d:.0%} (seed {s})", {"drop": d, "seed": s}, cal) for d, s in drops],
        "prices": [(f"±20% (seed {s})", {"price_noise": 0.2, "seed": s}, ("fixed", 3500))
                   for s in seeds],
    }


def run_solver(solver, problem_file, timeout):
    # One solver, one problem, in a fresh process. Extra grace time for Java start-up
    # and parsing; if even that runs out, the process is killed.
    cmd = [sys.executable, str(HERE / "run_one.py"), "--solver", solver,
           "--problem", str(problem_file), "--timeout", str(timeout)]
    start = time.time()
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 120)
    except subprocess.TimeoutExpired:
        return {"status": "killed", "total_time_s": time.time() - start}
    lines = [line for line in out.stdout.splitlines() if line.startswith("{")]
    if not lines:
        return {"status": "error", "error": (out.stderr or out.stdout)[-1500:],
                "total_time_s": time.time() - start}
    return json.loads(lines[-1])


calibration_cache = {}


def cheapest_without_budget(settings, timeout):
    # Solve the same problem with no budget goal (CP-SAT) and return its cheapest cost
    key = json.dumps(settings, sort_keys=True)
    if key not in calibration_cache:
        path = HERE / "instances" / f"calibrate_{hashlib.md5(key.encode()).hexdigest()[:8]}.pddl"
        path.write_text(make_problem(budget=None, **settings))
        result = run_solver("cpsat", path, timeout)
        calibration_cache[key] = (result.get("cost"), result["status"])
    return calibration_cache[key]


def choose_budget(settings, rule, calibrate_timeout):
    # Returns (budget or None, note for the results file)
    if rule[0] == "none":
        return None, "no budget"
    if rule[0] == "fixed":
        return rule[1], f"fixed ${rule[1]:,}"
    cost, status = cheapest_without_budget(settings, calibrate_timeout)
    if cost is None:
        return None, f"no plan even without a budget (CP-SAT: {status})"
    note = f"{rule[1]:g} x ${cost:,}" + ("" if status == "optimal" else " (not proven cheapest)")
    return math.floor(rule[1] * cost), note


FIELDS = ["axis", "label", "repeat", "solver", "status", "cost", "valid", "time_s",
          "total_time_s", "nodes", "nodes_unit", "plans_found", "backtracks", "dead_ends",
          "nights", "cities", "budget", "budget_note", "rome_nights", "drop_routes",
          "price_noise", "seed", "problem_file", "error"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--axes", nargs="+", choices=list(axes(False)), help="default: all")
    parser.add_argument("--solvers", nargs="+", choices=SOLVERS, default=SOLVERS)
    parser.add_argument("--timeout", type=float, default=60, help="seconds per solver run")
    parser.add_argument("--repeats", type=int, default=1, help="runs per solver and problem")
    parser.add_argument("--quick", action="store_true", help="fewer, smaller problems")
    parser.add_argument("--out", default=str(HERE / "results" / "results.csv"))
    args = parser.parse_args()

    all_axes = axes(args.quick)
    chosen = args.axes or list(all_axes)
    (HERE / "instances").mkdir(exist_ok=True)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    with open(out_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for axis in chosen:
            given_up = set()                      # solvers that timed out earlier on this axis
            for label, settings, rule in all_axes[axis]:
                budget, note = choose_budget(settings, rule, calibrate_timeout=max(120, args.timeout))
                full = {"nights": 13, "extra_cities": 0, "rome_nights": (9, 10), "drop": 0.0,
                        "price_noise": 0.0, "seed": 0, **settings}
                slug = f"{axis}_{label}".replace(" ", "_").replace(",", "").replace("%", "pc") \
                    .replace("(", "").replace(")", "").replace("±", "pm")
                problem_file = HERE / "instances" / f"{slug}.pddl"
                problem_file.write_text(make_problem(budget=budget, **settings))
                print(f"\n[{axis}] {label}  (budget: {note})", flush=True)

                for solver in args.solvers:
                    for rep in range(args.repeats):
                        if solver in given_up:
                            result = {"status": "skipped"}
                        else:
                            result = run_solver(solver, problem_file, args.timeout)
                        row = {**result, "axis": axis, "label": label, "repeat": rep,
                               "solver": solver, "nights": full["nights"],
                               "cities": 5 + full["extra_cities"], "budget": budget,
                               "budget_note": note, "rome_nights": list(full["rome_nights"]),
                               "drop_routes": full["drop"], "price_noise": full["price_noise"],
                               "seed": full["seed"],
                               "problem_file": problem_file.relative_to(HERE)}
                        writer.writerow(row)
                        f.flush()                  # keep partial results if interrupted
                        rows.append(row)
                        if result["status"] != "skipped":
                            t = result.get("time_s")
                            print(f"  {solver:6} {result['status']:10} "
                                  f"cost={result.get('cost')}  "
                                  f"time={t if t is None else round(t, 2)}s  "
                                  f"nodes={result.get('nodes')}", flush=True)
                    if axis in GROWING_AXES and rows[-1]["status"] in ("timeout", "killed", "memout"):
                        given_up.add(solver)

    summary = write_summary(rows, chosen, args)
    print(f"\nWrote {out_path}\nWrote {summary}")


def check(runs):
    # Do the solvers agree on this problem? (only counting the ones that finished)
    costs = {r["cost"] for r in runs if r["status"] == "optimal"}
    says_none = any(r["status"] == "infeasible" for r in runs)
    if any(r.get("valid") is False for r in runs):
        return "**invalid plan**"
    if len(costs) > 1:
        return "**DISAGREE: " + ", ".join(f"${c:,}" for c in sorted(costs)) + "**"
    if costs and says_none:
        return "**DISAGREE: plan vs no plan**"
    if any(r["status"] == "timeout" and r.get("cost") is not None and costs
           and r["cost"] < min(costs) for r in runs):
        return "**DISAGREE: timeout beat optimum**"
    return "ok"


def cell(runs):
    # "0.16s" / "infeasible 0.14s" / "timeout ($5,092)" / "skipped"
    status = runs[0]["status"]
    times = [r["time_s"] for r in runs if r.get("time_s") is not None]
    t = f"{statistics.median(times):.2f}s" if times else ""
    if status == "optimal":
        return t
    if status == "infeasible":
        return f"no plan, {t}"
    if status == "timeout":
        best = runs[0].get("cost")
        return "timeout" + (f" (best ${best:,})" if best is not None else " (no plan)")
    return status


def write_summary(rows, chosen, args):
    path = Path(args.out).with_name("summary.md")
    md = ["# Where each solver breaks", "",
          f"Generated by `python run_experiments.py`"
          f"{' --quick' if args.quick else ''}, time limit {args.timeout:g}s per run"
          f"{f', median of {args.repeats} runs' if args.repeats > 1 else ''}. "
          "A time is a finished, proven answer (search time only: CP-SAT and ENHSP also spend "
          "time building or grounding the model, see `total_time_s` in the CSV). "
          "**Check** compares the solvers that finished.", ""]
    for axis in chosen:
        labels = list(dict.fromkeys(r["label"] for r in rows if r["axis"] == axis))
        md += [f"## {axis}", "",
               "| Problem | Budget | Cheapest | " + " | ".join(SOLVER_NAMES[s] for s in args.solvers)
               + " | Check |", "| :--- | ---: | ---: |" + " ---: |" * len(args.solvers) + " :--- |"]
        for label in labels:
            runs = [r for r in rows if r["axis"] == axis and r["label"] == label]
            best = [r["cost"] for r in runs if r["status"] == "optimal"]
            budget = runs[0]["budget"]
            cells = [cell([r for r in runs if r["solver"] == s]) for s in args.solvers]
            md.append(f"| {label} | {'none' if budget is None else f'${budget:,}'} | "
                      f"{f'${best[0]:,}' if best else '—'} | " + " | ".join(cells)
                      + f" | {check(runs)} |")
        md.append("")
    path.write_text("\n".join(md))
    return path


if __name__ == "__main__":
    main()
