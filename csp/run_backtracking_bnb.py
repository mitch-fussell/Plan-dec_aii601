import time

from csp_model import variables, domains, constraints, night_vars, mode_vars, cal_cost


# general backtracking seach code from https://generalistprogrammer.com/tutorials/constraint-satisfaction-problems-complete-guide
# and adjusted to apply to our problem (find cheapest plan rather than first)


nodes = 0                   # how many assignments the search has tried (for comparing algorithms)
best_solution = None        # cheapest complete plan found so far
best_cost = float("inf")    # its cost (infinity until the first plan is found)


def backtracking_search(variables, domains, constraints, assignment=None):
    # Branch and bound: search every branch, but skip any branch that
    # already costs as much as the best complete plan found so far.
    global nodes, best_solution, best_cost
    if assignment is None:
        assignment = {}

    # Base case: every variable has a value -> a complete valid plan.
    # Keep it if it is cheaper than the best so far, then keep searching.
    if len(assignment) == len(variables):
        cost = cal_cost(assignment)
        if cost < best_cost:
            best_cost = cost
            best_solution = dict(assignment)   # copy, because assignment keeps changing
        return best_solution

    # Pick the next unassigned variable (naive order for now)
    var = next(v for v in variables if v not in assignment)

    for value in domains[var]:
        nodes += 1
        if is_consistent(var, value, assignment, constraints):
            assignment[var] = value                 # CHOOSE
            # BOUND: costs only go up as more is assigned, so if this partial
            # plan already costs >= the best complete plan, nothing below it can win.
            if cal_cost(assignment) < best_cost:
                backtracking_search(                 # EXPLORE
                    variables, domains, constraints, assignment
                )
            del assignment[var]                      # UNCHOOSE / backtrack

    return best_solution  # None if no valid plan exists


def is_consistent(var, value, assignment, constraints):
    # Try the value, check every constraint in csp_model.py, then undo the try
    assignment[var] = value
    ok = all(constraint(assignment) for constraint in constraints)
    del assignment[var]
    return ok


if __name__ == "__main__":
    start = time.time()
    solution = backtracking_search(variables, domains, constraints)
    elapsed = time.time() - start

    if solution is None:
        print(f"No solution found ({nodes} nodes, {elapsed:.2f}s)")
    else:
        print(f"Solution found ({nodes} nodes, {elapsed:.2f}s)")
        print("Nights:", [solution[v] for v in night_vars])
        print("Travel:", {v: solution[v] for v in mode_vars if solution[v] != "stay"})
        print(f"Total cost: ${cal_cost(solution)}")
