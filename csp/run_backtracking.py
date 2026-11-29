import time

from csp_model import variables, domains, constraints, night_vars, mode_vars, cal_cost


# general backtracking seach code from https://generalistprogrammer.com/tutorials/constraint-satisfaction-problems-complete-guide
# and adjusted to apply to our problem


nodes = 0   # how many assignments the search has tried (for comparing algorithms)


def backtracking_search(variables, domains, constraints, assignment=None):
    global nodes
    if assignment is None:
        assignment = {}

    # Base case: every variable has a value -> solution found
    if len(assignment) == len(variables):
        return assignment

    # Pick the next unassigned variable (naive order for now)
    var = next(v for v in variables if v not in assignment)

    for value in domains[var]:
        nodes += 1
        if is_consistent(var, value, assignment, constraints):
            assignment[var] = value                 # CHOOSE
            result = backtracking_search(            # EXPLORE
                variables, domains, constraints, assignment
            )
            if result is not None:
                return result
            del assignment[var]                      # UNCHOOSE / backtrack

    return None  # no value worked -> trigger backtrack one level up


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
