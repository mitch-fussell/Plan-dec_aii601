"""Solve the travel PDDL problem with ENHSP and print the plan and its cost.

Usage:
    .venv/bin/python run_enhsp.py                 # cost-optimal search (enhsp-opt)
    .venv/bin/python run_enhsp.py --satisficing   # faster, plan may cost more
    .venv/bin/python run_enhsp.py DOMAIN PROBLEM  # other PDDL files

Needs Java 17+ on the PATH and `pip install -r requirements.txt`.
"""

import argparse
import itertools
import time

from unified_planning.io import PDDLReader
from unified_planning.shortcuts import OneshotPlanner, SequentialSimulator, get_environment


def fill_undefined_fares(problem):
    """Give city/city/mode combinations that are not routes a fare of 0.

    The problem file only sets fares for real routes. The `route` precondition
    stops a plan from using the others, but unified-planning's simulator
    refuses to run while any numeric value is undefined.
    """
    fare = problem.fluent("fare")
    cities = list(problem.objects(problem.user_type("city")))
    modes = list(problem.objects(problem.user_type("mode")))
    defined = problem.explicit_initial_values
    for a, b, m in itertools.product(cities, cities, modes):
        if fare(a, b, m) not in defined:
            problem.set_initial_value(fare(a, b, m), 0)


def plan_cost(problem, plan):
    """Replay the plan and return the final total-cost (also checks the goal)."""
    fill_undefined_fares(problem)
    with SequentialSimulator(problem) as sim:
        state = sim.get_initial_state()
        for action in plan.actions:
            state = sim.apply(state, action)
        assert sim.is_goal(state), "plan does not reach the goal"
        return state.get_value(problem.fluent("total-cost")())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("domain", nargs="?", default="travel_plan_domain.pddl")
    parser.add_argument("problem", nargs="?", default="travel_plan_problem.pddl")
    parser.add_argument("--satisficing", action="store_true",
                        help="use plain enhsp (any valid plan) instead of enhsp-opt")
    args = parser.parse_args()

    get_environment().credits_stream = None
    problem = PDDLReader().parse_problem(args.domain, args.problem)
    engine = "enhsp" if args.satisficing else "enhsp-opt"

    start = time.time()
    with OneshotPlanner(name=engine) as planner:
        result = planner.solve(problem)
    elapsed = time.time() - start

    print(f"{engine}: {result.status.name} in {elapsed:.1f}s")
    if result.plan is None:
        return
    for i, action in enumerate(result.plan.actions, 1):
        print(f"{i:3d}. {action}")
    print(f"total-cost: ${plan_cost(problem, result.plan)}")


if __name__ == "__main__":
    main()
