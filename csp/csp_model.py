# define variables and domains from pddl files

from pathlib import Path

from unified_planning.io import PDDLReader
from unified_planning.shortcuts import get_environment

PDDL_DIR = Path(__file__).resolve().parent.parent / "pddl"

get_environment().credits_stream = None  
problem = PDDLReader().parse_problem(
    str(PDDL_DIR / "travel_plan_domain.pddl"),
    str(PDDL_DIR / "travel_plan_problem.pddl"),
)

# Lists of object names, in the order they appear in the problem file
cities = [o.name for o in problem.objects(problem.user_type("city"))]
modes  = [o.name for o in problem.objects(problem.user_type("mode"))]
nights = [o.name for o in problem.objects(problem.user_type("night"))]
# cities -> ['dublin', 'amsterdam', 'prague', 'rome', 'paris']
# modes  -> ['plane', 'train', 'bus']
# nights -> ['n0', 'n1', ..., 'n13']

# variables
night_vars = [f"night{i}" for i in range(1, len(nights))]  
mode_vars =  [f"mode{i}" for i in range(1, len(nights)-1)]  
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
    if "night13" not in assignment:
        return True
    return assignment["night13"] == "amsterdam"


def rome_on_night9(assignment):
    if "night9" not in assignment:
        return True
    return assignment["night9"] == "rome"


def rome_on_night10(assignment):
    if "night10" not in assignment:
        return True
    return assignment["night10"] == "rome"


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
    return cal_cost(assignment) <= 3500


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
               rome_on_night10,
               rome_on_night9,
               leave_from_am,
               arrive_in_dublin]
    