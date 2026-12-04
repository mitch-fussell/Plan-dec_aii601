import time

from ortools.sat.python import cp_model

# Reuse the data parsed from the PDDL files, plus the original constraint
# functions so the CP-SAT answer can be checked against csp_model.py
from csp_model import (cities, modes, night_vars, mode_vars, lodging, fare, routes,
                       constraints, cal_cost, budget_limit, rome_nights)

travellers = 2                                             # fares are per person, cal_cost doubles them

# CP-SAT only works with integers, so every city / mode is mapped to an index
city_index = {c: i for i, c in enumerate(cities)}          # 'dublin' -> 0, ...
mode_names = ["stay"] + modes                              # same order as csp_model domains
mode_index = {m: i for i, m in enumerate(mode_names)}      # 'stay' -> 0, 'plane' -> 1, ...

model = cp_model.CpModel()


# variables (same as csp_model.py, but as integer variables)
# city[v] = index of the city slept in on night v
city = {v: model.new_int_var(0, len(cities) - 1, v) for v in night_vars}
# mode[m] = how we travel between night_vars[j] and night_vars[j+1]
mode = {m: model.new_int_var(0, len(mode_names) - 1, m) for m in mode_vars}

# in_city[v, c] is True exactly when night v is spent in city c
# (boolean "one-hot" view of city[v], makes counting and blocks easy)
in_city = {}
for v in night_vars:
    for c in cities:
        b = model.new_bool_var(f"{v}_in_{c}")
        model.add(city[v] == city_index[c]).only_enforce_if(b)
        model.add(city[v] != city_index[c]).only_enforce_if(~b)
        in_city[v, c] = b
    model.add_exactly_one(in_city[v, c] for c in cities)

# days[c] = number of nights spent in city c
days = {c: sum(in_city[v, c] for v in night_vars) for c in cities}


# constraints

# arrive_in_dublin, leave_from_am, rome_on_night9, rome_on_night10
# (the last night and the Rome nights come from the PDDL file, via csp_model.py)
model.add(city["night1"] == city_index["dublin"])
model.add(city[night_vars[-1]] == city_index["amsterdam"])
for k in rome_nights:
    model.add(city[f"night{k}"] == city_index["rome"])

# same_city + diff_city as one table constraint:
# allowed (from, to, mode, cost) = staying put for free, or any route that exists.
# The 4th column also gives us the travel cost of each leg for the budget/objective.
legal_legs = [(city_index[c], city_index[c], mode_index["stay"], 0) for c in cities]
legal_legs += [(city_index[a], city_index[b], mode_index[m], fare[a, b, m] * travellers) for (a, b, m) in routes]
max_leg_cost = max(cost for *_, cost in legal_legs)

travel_cost = []
for j, m in enumerate(mode_vars):
    before, after = night_vars[j], night_vars[j + 1]
    leg_cost = model.new_int_var(0, max_leg_cost, f"{m}_cost")
    model.add_allowed_assignments([city[before], city[after], mode[m], leg_cost], legal_legs)
    travel_cost.append(leg_cost)

# budget (same total as cal_cost: lodging per night + fares for both travellers)
lodging_cost = sum(lodging[c] * in_city[v, c] for v in night_vars for c in cities)
total_cost = lodging_cost + sum(travel_cost)
if budget_limit != float("inf"):          # a generated problem may have no budget goal
    model.add(total_cost <= int(budget_limit))

# most_days_in_paris: Paris strictly more nights than any other city
for c in cities:
    if c != "paris":
        model.add(days["paris"] > days[c])

# one_night_in_dublin
model.add(days["dublin"] <= 1)

# every_city_visited
for c in cities:
    model.add(days[c] >= 1)

# unbroken_blocks: each city's nights form one block, i.e. a city can be
# "entered" at most once. starts[v, c] is True when night v is in c but the
# previous night was not.
for c in cities:
    starts = [in_city[night_vars[0], c]]
    for prev, v in zip(night_vars, night_vars[1:]):
        s = model.new_bool_var(f"start_{c}_{v}")
        # s <-> in_city[v, c] and not in_city[prev, c]
        model.add_bool_and([in_city[v, c], ~in_city[prev, c]]).only_enforce_if(s)
        model.add_bool_or([~in_city[v, c], in_city[prev, c]]).only_enforce_if(~s)
        starts.append(s)
    model.add(sum(starts) <= 1)


# objective: cheapest plan (same goal as the branch-and-bound runners)
model.minimize(total_cost)


def decode(solver):
    # Turn the solver's integers back into the same dict format the other runners use
    solution = {v: cities[solver.value(city[v])] for v in night_vars}
    solution.update({m: mode_names[solver.value(mode[m])] for m in mode_vars})
    return solution


class InterimPlanPrinter(cp_model.CpSolverSolutionCallback):
    # CP-SAT calls on_solution_callback every time it finds a plan that is
    # cheaper than the last one, so this shows the search improving step by step
    def __init__(self):
        super().__init__()
        self.count = 0
        self.start = time.time()
        self.events = []   # one dict per plan found (used by compare_searches.py)

    def on_solution_callback(self):
        self.count += 1
        nights = [cities[self.value(city[v])] for v in night_vars]
        travel = {m: mode_names[self.value(mode[m])] for m in mode_vars
                  if self.value(mode[m]) != mode_index["stay"]}
        self.events.append({"plan": self.count, "cost": int(self.objective_value),
                            "nodes": self.num_branches, "bound": int(self.best_objective_bound),
                            "time": time.time() - self.start,
                            "nights": nights, "travel": travel})
        print(f"Plan #{self.count}: cost ${self.objective_value:.0f} "
              f"(lower bound ${self.best_objective_bound:.0f}, "
              f"{self.num_branches} branches, {time.time() - self.start:.2f}s)")
        print("  Nights:", nights)
        print("  Travel:", travel)


if __name__ == "__main__":
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1   # single thread for a fairer comparison with the other searches
    solver.parameters.log_search_progress = True   # print CP-SAT's internal search log

    start = time.time()
    status = solver.solve(model, InterimPlanPrinter())
    elapsed = time.time() - start
    print()

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        print(f"No solution found ({solver.status_name(status)}, "
              f"{solver.num_branches} branches, {elapsed:.2f}s)")
    else:
        solution = decode(solver)
        print(f"Solution found ({solver.status_name(status)}, "
              f"{solver.num_branches} branches, {solver.num_conflicts} conflicts, {elapsed:.2f}s)")
        print("Nights:", [solution[v] for v in night_vars])
        print("Travel:", {v: solution[v] for v in mode_vars if solution[v] != "stay"})
        print(f"Total cost: ${cal_cost(solution)}")
        # sanity check against the hand-written constraint functions in csp_model.py
        print("Passes csp_model constraints:", all(c(solution) for c in constraints))
