import copy
import time

from csp_model import variables, domains, constraints, night_vars, mode_vars, cal_cost


# general backtracking seach code from https://generalistprogrammer.com/tutorials/constraint-satisfaction-problems-complete-guide
# and adjusted to apply to our problem (forward checking + branch and bound: find cheapest plan rather than first)


nodes = 0                   # how many assignments the search has tried (for comparing algorithms)
best_solution = None        # cheapest complete plan found so far
best_cost = float("inf")    # its cost (infinity until the first plan is found)

# Untouched copy of the domains, used to put pruned values back in their original order
ORIGINAL_DOMAINS = copy.deepcopy(domains)


def forward_check(var, value, domains, constraints, assignment):
    # After choosing var = value, remove every value of every unassigned variable
    # that would break a constraint. Returns (pruned, ok):
    #   pruned = list of (variable, removed_value), so they can be put back later
    #   ok     = False if some variable has no values left (dead end)
    pruned = []
    assignment[var] = value                        # try the choice
    for other in variables:
        if other in assignment:
            continue                               # only look at unassigned variables
        for other_value in list(domains[other]):   # list() copy: we remove while looping
            assignment[other] = other_value
            ok = all(constraint(assignment) for constraint in constraints)
            del assignment[other]
            if not ok:
                domains[other].remove(other_value)
                pruned.append((other, other_value))
        if not domains[other]:                     # domain wiped out -> failure
            del assignment[var]
            return pruned, False
    del assignment[var]                            # undo the try; the search makes the real assignment
    return pruned, True


def restore(pruned, domains, original_domains):
    # Put pruned values back, in their original order, so the search tries values
    # in the same order as backtracking (keeps the comparison fair)
    for other, removed_value in pruned:
        domains[other].append(removed_value)
    for other in {other for other, _ in pruned}:
        domains[other].sort(key=original_domains[other].index)


def forwardchecking_search(variables, domains, constraints, assignment=None):
    # Forward checking + branch and bound: search every branch, prune values that
    # break a constraint, and skip any branch that already costs as much as the
    # best complete plan found so far.
    # `domains` here is a working copy that forward_check trims and restore refills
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

    for value in list(domains[var]):                 # list() copy: domains change during the search
        nodes += 1
        if is_consistent(var, value, assignment, constraints):
            # PRUNE: remove values of unassigned variables that can no longer work
            pruned, ok = forward_check(var, value, domains, constraints, assignment)
            if ok:                                   # no variable was left without values
                assignment[var] = value              # CHOOSE
                # BOUND: costs only go up as more is assigned, so if this partial
                # plan already costs >= the best complete plan, nothing below it can win.
                if cal_cost(assignment) < best_cost:
                    forwardchecking_search(          # EXPLORE
                        variables, domains, constraints, assignment
                    )
                del assignment[var]                  # UNCHOOSE / backtrack
            restore(pruned, domains, ORIGINAL_DOMAINS)   # put pruned values back

    return best_solution  # None if no valid plan exists


def is_consistent(var, value, assignment, constraints):
    # Try the value, check every constraint in csp_model.py, then undo the try
    assignment[var] = value
    ok = all(constraint(assignment) for constraint in constraints)
    del assignment[var]
    return ok


if __name__ == "__main__":
    working_domains = copy.deepcopy(domains)   # forward checking edits this, not csp_model's domains
    start = time.time()
    solution = forwardchecking_search(variables, working_domains, constraints)
    elapsed = time.time() - start

    if solution is None:
        print(f"No solution found ({nodes} nodes, {elapsed:.2f}s)")
    else:
        print(f"Solution found ({nodes} nodes, {elapsed:.2f}s)")
        print("Nights:", [solution[v] for v in night_vars])
        print("Travel:", {v: solution[v] for v in mode_vars if solution[v] != "stay"})
        print(f"Total cost: ${cal_cost(solution)}")
