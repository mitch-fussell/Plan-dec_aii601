# define variables and domains from pddl files

import os
from pathlib import Path

from unified_planning.io import PDDLReader
from unified_planning.shortcuts import get_environment

pddl_dir = Path(__file__).resolve().parent.parent / "pddl"
domain_file = pddl_dir / "travel_plan_domain.pddl"
# The real trip by default. The experiments (experiments/run_experiments.py) point
# this at a generated problem instead by setting the TRAVEL_PROBLEM environment variable.
problem_file = Path(os.environ.get("TRAVEL_PROBLEM", pddl_dir / "travel_plan_problem.pddl"))

get_environment().credits_stream = None
problem = PDDLReader().parse_problem(str(domain_file), str(problem_file))

# Lists of object names, in the order they appear in the problem file
cities = [o.name for o in problem.objects(problem.user_type("city"))]
modes  = [o.name for o in problem.objects(problem.user_type("mode"))]
nights = [o.name for o in problem.objects(problem.user_type("night"))]
# cities -> ['dublin', 'amsterdam', 'prague', 'rome', 'paris']
# modes  -> ['plane', 'train', 'bus']
# nights -> ['n0', 'n1', ..., 'n13']

# variables
night_vars = [f"night{i}" for i in range(1, len(nights))]  
mode_vars =  [f"mode{i}" for i in range(1, len(nights)-1)] # mode[i] means travel between night[i] and night[i+1]
variables = night_vars + mode_vars

# domains
domains = {}
for v in night_vars:
    domains[v] = list(cities)
for v in mode_vars:
    domains[v] = ["stay"] + modes


# prices and routes from the PDDL
lodging = {}      # city -> price per night for the room, e.g. lodging["paris"] = 213
fare = {}         # (from, to, mode) -> fare per person, e.g. fare[("dublin", "paris", "plane")] = 92
routes = set()    # (from, to, mode) for every route that exists

for fluent, value in problem.explicit_initial_values.items():
    name = fluent.fluent().name
    args = [a.object().name for a in fluent.args]
    if name == "lodging-cost":
        lodging[args[0]] = value.constant_value()
    elif name == "fare":
        fare[tuple(args)] = value.constant_value()
    elif name == "route" and value.bool_constant_value():
        routes.add(tuple(args))


# trip rules that change between problem files, read from the PDDL goal
budget_limit = float("inf")  # (<= (total-cost) 3500)  -> 3500; no budget goal -> no limit
rome_nights = []             # (stayed rome n9) (stayed rome n10) -> [9, 10]
for goal in problem.goals:
    for g in (goal.args if goal.is_and() else [goal]):
        if g.is_le() and g.arg(0).is_fluent_exp() and g.arg(0).fluent().name == "total-cost":
            budget_limit = g.arg(1).constant_value()
        elif g.is_fluent_exp() and g.fluent().name == "stayed":
            city, night = (a.object().name for a in g.args)
            if city == "rome":
                rome_nights.append(int(night[1:]))     # 'n9' -> 9


# constraint helpers
def cal_cost(assignment):

    cost_so_far = 0

    for i in night_vars:
        if i in assignment:
            city = assignment[i]
            cost_so_far += lodging[city]
            
    for j in range(len(mode_vars)):
        m = mode_vars[j]
        before = night_vars[j]
        after = night_vars[j+1]
        if m in assignment and before in assignment and after in assignment:
            mode = assignment[m]
            travel_from = assignment[before]
            travel_to = assignment[after]
            if mode != "stay":
                if (travel_from,travel_to,mode) in routes:
                    fare_cost = fare[travel_from,travel_to,mode]
                    cost_so_far += (fare_cost *2)
    return cost_so_far 


def count_days_in_city(assignment):
    days = {city: 0 for city in cities}
    for i in night_vars:
        if i in assignment:
            city = assignment[i]
            days[city] += 1
    return days


# constraints
def arrive_in_dublin(assignment):
    if "night1" not in assignment:
        return True
    return assignment["night1"] == "dublin"


def leave_from_am(assignment):
    last = night_vars[-1]               # night13 on the real trip
    if last not in assignment:
        return True
    return assignment[last] == "amsterdam"


def rome_on_night(k):
    # Builds the "night k is in Rome" constraint, one per night in rome_nights
    # (rome_on_night9 and rome_on_night10 on the real trip)
    def constraint(assignment):
        if f"night{k}" not in assignment:
            return True
        return assignment[f"night{k}"] == "rome"
    constraint.__name__ = f"rome_on_night{k}"
    return constraint


def same_city(assignment):
    for j in range(len(mode_vars)):
        m = mode_vars[j]
        before = night_vars[j]
        after = night_vars[j+1]
        if m in assignment and before in assignment and after in assignment:
            mode = assignment[m]
            travel_from = assignment[before]
            travel_to = assignment[after]
            if travel_from == travel_to:
                if mode != "stay":
                    return False
    return True


def diff_city(assignment):
    for j in range(len(mode_vars)):
        m = mode_vars[j]
        before = night_vars[j]
        after = night_vars[j+1]
        if m in assignment and before in assignment and after in assignment:
            mode = assignment[m]
            travel_from = assignment[before]
            travel_to = assignment[after]
            if travel_from != travel_to:
                if (travel_from,travel_to,mode) not in routes:
                    return False
    return True


def budget(assignment):
    return cal_cost(assignment) <= budget_limit


def most_days_in_paris(assignment):
    days = count_days_in_city(assignment)
    unassigned = sum(1 for v in night_vars if v not in assignment)

    best_paris_can_do = days["paris"] + unassigned

    for city, count in days.items():
        if city != "paris" and count >= best_paris_can_do:
            return False     
    return True


def one_night_in_dublin(assignment):
    days = count_days_in_city(assignment)
    return days['dublin'] <= 1


def unbroken_blocks(assignment):
    finished = set()     
    current = None       
    for v in night_vars:             
        if v not in assignment:
            continue                  
        city = assignment[v]
        if city != current:           
            if city in finished:
                return False          
            if current is not None:
                finished.add(current) 
            current = city
    return True
    

def every_city_visited(assignment):
    days = count_days_in_city(assignment)
    unassigned = sum(1 for v in night_vars if v not in assignment)

    cities_at_zero = 0

    for city, count in days.items():
        if count == 0:
            cities_at_zero += 1
            if cities_at_zero > unassigned:
                return False     
    return True


constraints = [every_city_visited, 
               unbroken_blocks, 
               one_night_in_dublin,
               most_days_in_paris,
               budget,
               diff_city,
               same_city,
               *[rome_on_night(k) for k in sorted(rome_nights, reverse=True)],  # night10, then night9
               leave_from_am,
               arrive_in_dublin]
    