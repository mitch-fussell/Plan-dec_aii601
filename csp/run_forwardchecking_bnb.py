import copy
import time

from csp_model import variables, domains, constraints, night_vars, mode_vars, cal_cost
from search_trace import SearchTrace, first_broken


# general backtracking seach code from https://generalistprogrammer.com/tutorials/constraint-satisfaction-problems-complete-guide
# and adjusted to apply to our problem (forward checking + branch and bound: find cheapest plan rather than first)


nodes = 0                   # how many assignments the search has tried (for comparing algorithms)
best_solution = None        # cheapest complete plan found so far
best_cost = float("inf")    # its cost (infinity until the first plan is found)
verbose = False             # True prints every decision the search makes (first 300 lines)
trace = SearchTrace("forward checking + branch and bound", verbose=verbose)

# Untouched copy of the domains, used to put pruned values back in their original order
original_domains = copy.deepcopy(domains)


def forward_check(var, value, domains, constraints, assignment, depth):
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
            broken = first_broken(constraints, assignment)
            del assignment[other]
            if broken is not None:
                domains[other].remove(other_value)
                pruned.append((other, other_value))
                trace.prune(broken)
        if not domains[other]:                     # domain wiped out -> failure
            del assignment[var]
            trace.wipeout(var, value, depth, other)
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
        trace.plan_found(assignment, cost)
        if cost < best_cost:
            best_cost = cost
            best_solution = dict(assignment)   # copy, because assignment keeps changing
        return best_solution

    # Pick the next unassigned variable (naive order for now)
    var = next(v for v in variables if v not in assignment)
    depth = len(assignment)

    for value in list(domains[var]):                 # list() copy: domains change during the search
        nodes += 1
        trace.try_value(var, value, depth)
        if is_consistent(var, value, assignment, constraints, depth):
            # PRUNE: remove values of unassigned variables that can no longer work
            pruned, ok = forward_check(var, value, domains, constraints, assignment, depth)
            if ok:                                   # no variable was left without values
                assignment[var] = value              # CHOOSE
                # BOUND: costs only go up as more is assigned, so if this partial
                # plan already costs >= the best complete plan, nothing below it can win.
                partial_cost = cal_cost(assignment)
                if partial_cost < best_cost:
                    forwardchecking_search(          # EXPLORE
                        variables, domains, constraints, assignment
                    )
                else:
                    trace.bound_cut(var, value, depth, partial_cost)
                del assignment[var]                  # UNCHOOSE / backtrack
                trace.backtrack(var, depth)
            restore(pruned, domains, original_domains)   # put pruned values back

    return best_solution  # None if no valid plan exists


def is_consistent(var, value, assignment, constraints, depth):
    # Try the value, check every constraint in csp_model.py, then undo the try
    assignment[var] = value
    broken = first_broken(constraints, assignment)
    del assignment[var]
    if broken is not None:
        trace.reject(var, value, depth, broken)
    return broken is None


if __name__ == "__main__":
    working_domains = copy.deepcopy(domains)   # forward checking edits this, not csp_model's domains
    start = time.time()
    solution = forwardchecking_search(variables, working_domains, constraints)
    elapsed = time.time() - start
    trace.summary()

    if solution is None:
        print(f"No solution found ({nodes} nodes, {elapsed:.2f}s)")
    else:
        print(f"Solution found ({nodes} nodes, {elapsed:.2f}s)")
        print("Nights:", [solution[v] for v in night_vars])
        print("Travel:", {v: solution[v] for v in mode_vars if solution[v] != "stay"})
        print(f"Total cost: ${cal_cost(solution)}")
