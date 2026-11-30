# Planning a European Vacation with PDDL and Constraint Satisfaction

This notebook walks through the whole project step by step. It uses one real planning problem, a 14-day trip through five European cities, and solves it four ways:

1. **ENHSP**, a numeric PDDL planner, run on the PDDL description of the trip (the baseline)
2. **Backtracking search** on a CSP version of the same problem
3. **Forward checking**, which is backtracking that also prunes the values of variables not yet assigned
4. **CP-SAT**, Google OR-Tools' industrial constraint solver

Both hand-written searches use **branch and bound**, so they find the *cheapest* plan rather than just the first valid one.

The code here is the code from the `csp/`, `pddl/` and `experiments/` folders, broken into small pieces with an explanation before each one.

**Contents**

1. The problem
2. Setup
3. The data
4. The problem in PDDL
5. Baseline: solving the PDDL with ENHSP
6. From PDDL to a CSP: variables, domains and constraints
7. Watching the search: a trace helper
8. Backtracking + branch and bound
9. Forward checking + branch and bound
10. CP-SAT
11. Comparing the solvers
12. Scaling experiments

## 1. The problem

**Scenario: European vacation for two travelers.**

The trip is 14 days, numbered 1 to 14. Day *k* is spent in the city where you sleep at the end of it (night *k*). A travel day counts for the city you arrive in. Days 1–13 each end with a night in a hotel. Day 14 is the flight home from Amsterdam, with no hotel, and does not count toward any city. So the models only track the **13 nights**, and "day *k*" and "night *k*" mean the same thing.

**Rules:**

1. 14 days in total: arrive on day 1, fly home on day 14 (13 hotel nights)
2. Land in Dublin on day 1, so day 1 is in Dublin
3. Fly out of Amsterdam on day 14, so day 13 is in Amsterdam
4. Visit each place once, no repeats: Dublin, Amsterdam, Prague, Rome, Paris. Each city's days are one unbroken block.
5. Maximum budget for travel (flights, trains, buses) and lodging: **$3,500 total** for both travelers
6. Spend the most days in Paris (more than any other city)
7. Spend at most 1 day in Dublin (with rule 2, that means exactly day 1)
8. Be in Rome on days 9 and 10

Among all the plans that follow these rules, we want the **cheapest** one.

## 2. Setup

The notebook needs Python 3.10+ and three packages (from `requirements.txt`):

- [`unified-planning`](https://github.com/aiplan4eu/unified-planning) reads PDDL files and runs planners from Python
- [`up-enhsp`](https://github.com/aiplan4eu/up-enhsp) adds the ENHSP planner to unified-planning (it needs **Java 17+** on the `PATH`)
- [`ortools`](https://developers.google.com/optimization) provides the CP-SAT solver

```bash
pip install -r requirements.txt
```

Run the notebook from the project's root folder, so that it can find the `data/` and `pddl/` folders.


```python
import copy
import csv
import io
import itertools
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd
from ortools.sat.python import cp_model
from unified_planning.io import PDDLReader
from unified_planning.shortcuts import OneshotPlanner, SequentialSimulator, get_environment

# Find the project root (the folder holding pddl/ and data/), whether the notebook
# is started from the root or from a subfolder
root = Path.cwd()
while not (root / "pddl").exists() and root != root.parent:
    root = root.parent
if not (root / "pddl").exists():
    raise FileNotFoundError("Can't find the project folder: start Jupyter from the project root")
data_dir = root / "data"
pddl_dir = root / "pddl"
print("Project root:", root)

get_environment().credits_stream = None   # hide unified-planning's credits banner
```

    Project root: /workspaces/Plan-dec_aii601


## 3. The data

All prices are in USD and come from two CSV files in `data/`:

- `hotels_june.csv` has one price per night per city, for **one room** (which covers both travelers). These are Skyscanner's average 3-star hotel prices.
- `fares.csv` has one fare **per person** for each city pair and travel mode: economy flights (KAYAK), standard-class trains (Trainline), and buses (Rome2Rio). Fares are treated as the same in both directions. Dublin has no bus to Amsterdam or Paris, so those rows are missing and the models treat them as unavailable.

The budget rule in the models is therefore:

$$\text{total cost} = \sum_{\text{nights } k} \text{lodging}(\text{city}_k) \;+\; 2 \times \sum_{\text{legs}} \text{fare}(\text{from}, \text{to}, \text{mode}) \;\le\; 3500$$


```python
hotels = pd.read_csv(data_dir / "hotels_june.csv")
hotels[["city", "price_per_night_usd_room"]]
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>city</th>
      <th>price_per_night_usd_room</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>0</th>
      <td>Dublin</td>
      <td>181</td>
    </tr>
    <tr>
      <th>1</th>
      <td>Amsterdam</td>
      <td>222</td>
    </tr>
    <tr>
      <th>2</th>
      <td>Prague</td>
      <td>89</td>
    </tr>
    <tr>
      <th>3</th>
      <td>Rome</td>
      <td>264</td>
    </tr>
    <tr>
      <th>4</th>
      <td>Paris</td>
      <td>213</td>
    </tr>
  </tbody>
</table>
</div>




```python
fares_table = pd.read_csv(data_dir / "fares.csv")
# One row per city pair, one column per mode (fare per person, USD)
fares_table.pivot_table(index=["from", "to"], columns="mode", values="fare_usd_pp")
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>mode</th>
      <th>bus</th>
      <th>flight</th>
      <th>train</th>
    </tr>
    <tr>
      <th>from</th>
      <th>to</th>
      <th></th>
      <th></th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th rowspan="4" valign="top">Dublin</th>
      <th>Amsterdam</th>
      <td>NaN</td>
      <td>82.0</td>
      <td>525.0</td>
    </tr>
    <tr>
      <th>Paris</th>
      <td>NaN</td>
      <td>92.0</td>
      <td>420.0</td>
    </tr>
    <tr>
      <th>Prague</th>
      <td>260.0</td>
      <td>124.0</td>
      <td>610.0</td>
    </tr>
    <tr>
      <th>Rome</th>
      <td>945.0</td>
      <td>126.0</td>
      <td>1218.0</td>
    </tr>
    <tr>
      <th rowspan="2" valign="top">Paris</th>
      <th>Amsterdam</th>
      <td>60.0</td>
      <td>105.0</td>
      <td>41.0</td>
    </tr>
    <tr>
      <th>Rome</th>
      <td>160.0</td>
      <td>126.0</td>
      <td>35.0</td>
    </tr>
    <tr>
      <th rowspan="3" valign="top">Prague</th>
      <th>Amsterdam</th>
      <td>103.0</td>
      <td>123.0</td>
      <td>59.0</td>
    </tr>
    <tr>
      <th>Paris</th>
      <td>115.0</td>
      <td>104.0</td>
      <td>85.0</td>
    </tr>
    <tr>
      <th>Rome</th>
      <td>155.0</td>
      <td>78.0</td>
      <td>92.0</td>
    </tr>
    <tr>
      <th>Rome</th>
      <th>Amsterdam</th>
      <td>255.0</td>
      <td>225.0</td>
      <td>143.0</td>
    </tr>
  </tbody>
</table>
</div>



A few things stand out already. Prague is by far the cheapest city to sleep in ($89 a night) and Rome is the most expensive ($264). Trains out of Dublin are very expensive because they include a ferry, so flying is always the cheapest way to leave Dublin. These two facts will shape the cheapest plan.

## 4. The problem in PDDL

PDDL (the Planning Domain Definition Language) splits a planning problem into two files:

- the **domain** (`pddl/travel_plan_domain.pddl`) defines the types, predicates, numeric functions and actions. It describes how the world works, and is the same for every trip.
- the **problem** (`pddl/travel_plan_problem.pddl`) lists the objects (cities, modes, nights), the starting state (prices, routes, where we are), and the goal.

Here is the domain:


```python
print((pddl_dir / "travel_plan_domain.pddl").read_text())
```

    (define
    (domain travel)
    (:requirements :strips :typing :numeric-fluents :negative-preconditions)
    (:types traveler city mode night)
    
    (:predicates
      (at ?t - traveler ?ac - city)
      (stayed ?sc - city ?n - night)
      (visited ?vc - city)
      (route ?rc - city ?rci - city ?m - mode)
      (current-night ?n - night)
      (next ?o - night ?tw - night)
      )
    
    (:functions
      (fare ?a - city ?b - city ?m - mode)
      (lodging-cost ?b - city)
      (nights-in ?b - city)
      (total-cost))
    
    (:action travel
      :parameters (?t - traveler ?from - city ?to - city ?mode - mode)
      :precondition (and
        (at ?t ?from)
        (route ?from ?to ?mode)
        (not (visited ?to)))
      :effect (and
        (not (at ?t ?from))
        (at ?t ?to)
        (increase (total-cost) (* 2 (fare ?from ?to ?mode)))
        (visited ?to)
        ))
    
    
    (:action stay
      :parameters (?t - traveler ?in - city ?cn - night ?nn - night)
      :precondition (and
        (at ?t ?in)
        (current-night ?cn)
        (next ?cn ?nn))
      :effect (and
        (not (current-night ?cn))
        (current-night ?nn)
        (stayed ?in ?nn)
        (increase (nights-in ?in) 1)
        (increase (total-cost) (lodging-cost ?in))
        ))
    
    )
    


There are only two actions:

- **`travel`** moves the travelers from `?from` to `?to` by `?mode`. A route for that mode must exist, and the destination must not have been visited yet. That precondition is what stops you from going back to a city, so each city's nights form one unbroken block (rule 4). It adds `2 × fare` to `total-cost`, because there are two travelers.
- **`stay`** spends one night in the current city. It moves the `current-night` counter forward one step (`n0 → n1 → … → n13`), records `(stayed ?city ?night)`, adds one to `nights-in` for that city, and adds the room price to `total-cost`.

The problem file sets the starting state (in Dublin, night `n0`), the prices and routes, and a goal that encodes the trip rules. Here is its goal section:


```python
problem_text = (pddl_dir / "travel_plan_problem.pddl").read_text()
print(problem_text[problem_text.index("(:goal"):])
```

    (:goal (and
        ; Rules 1 and 3: all 13 nights used, ending in Amsterdam
        (current-night n13)
        (at travelers amsterdam)
    
        ; Rule 4: every city visited, at least one night each
        (visited amsterdam) (visited prague) (visited rome) (visited paris)
        (>= (nights-in amsterdam) 1)
        (>= (nights-in prague) 1)
        (>= (nights-in rome) 1)
        (>= (nights-in paris) 1)
    
        ; Rules 2 and 7: exactly one night in Dublin (night 1, since you can't return)
        (= (nights-in dublin) 1)
    
        ; Rule 6: Paris has more nights than any other city
        (> (nights-in paris) (nights-in dublin))
        (> (nights-in paris) (nights-in amsterdam))
        (> (nights-in paris) (nights-in prague))
        (> (nights-in paris) (nights-in rome))
    
        ; Rule 8: in Rome on nights 9 and 10 (the stay action records (stayed ?city ?night))
        (stayed rome n9)
        (stayed rome n10)
    
        ; Rule 5: budget for two travelers
        (<= (total-cost) 3500)
      ))
    
      (:metric minimize (total-cost))
    )


Every rule from section 1 shows up in the goal. The rule about the most nights in Paris becomes four numeric comparisons `(> (nights-in paris) (nights-in X))`, and the budget becomes `(<= (total-cost) 3500)`. The `:metric` line asks the planner for the plan with the lowest total cost.

Next we parse both files with unified-planning. The same parsed `problem` object is used later to build the CSP, so the planner and the CSP solvers are guaranteed to work from the same facts.


```python
domain_file = pddl_dir / "travel_plan_domain.pddl"
# The real trip by default. The experiments (section 12) point this at a generated
# problem instead, by setting the TRAVEL_PROBLEM environment variable.
problem_file = Path(os.environ.get("TRAVEL_PROBLEM", pddl_dir / "travel_plan_problem.pddl"))

problem = PDDLReader().parse_problem(str(domain_file), str(problem_file))
print(f"{len(problem.actions)} actions, {len(list(problem.all_objects))} objects, "
      f"{len(problem.goals)} goal expression(s)")
```

    2 actions, 23 objects, 1 goal expression(s)


## 5. Baseline: solving the PDDL with ENHSP

[ENHSP](https://sites.google.com/view/enhsp/) is a planner for numeric PDDL. `enhsp-opt` runs A* with an admissible heuristic, so the first plan it returns is guaranteed to be the cheapest. This is our baseline: it solves the problem as written, with no hand-made encoding.

To *check* a plan we replay it in unified-planning's simulator and read off the final `total-cost`. The simulator refuses to run while any numeric value is undefined. The problem file only gives fares for real routes, so first we fill every other city/city/mode combination with a fare of 0. The `route` precondition still stops plans from using them.


```python
def fill_undefined_fares(problem):
    """Give city/city/mode combinations that are not routes a fare of 0."""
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
```

Now we run the planner. We parse a fresh copy of the problem here, because `plan_cost` adds the zero fares to the problem it is given, and we want to keep `problem` exactly as the file describes it. `output_stream` captures ENHSP's own log so we can read its search statistics later.

You may see a warning that unified-planning *"cannot establish whether OPT-enhsp can solve this problem"*. It is harmless. unified-planning can't tell ahead of time whether ENHSP supports every feature in the problem, but the solve still works.


```python
enhsp_problem = PDDLReader().parse_problem(str(domain_file), str(problem_file))

enhsp_log = io.StringIO()
start = time.time()
with OneshotPlanner(name="enhsp-opt") as planner:
    enhsp_result = planner.solve(enhsp_problem, output_stream=enhsp_log)
enhsp_wall = time.time() - start
enhsp_log = enhsp_log.getvalue()

print(f"enhsp-opt: {enhsp_result.status.name} in {enhsp_wall:.1f}s")
for i, action in enumerate(enhsp_result.plan.actions, 1):
    print(f"{i:3d}. {action}")
enhsp_cost = int(plan_cost(enhsp_problem, enhsp_result.plan).constant_value())
print(f"total-cost: ${enhsp_cost}")
```

    /usr/local/python/3.14.2/lib/python3.14/site-packages/unified_planning/engines/mixins/oneshot_planner.py:83: UserWarning: We cannot establish whether OPT-enhsp can solve this problem!
      warn(msg)


    enhsp-opt: SOLVED_OPTIMALLY in 1.1s
      1. stay(travelers, dublin, n0, n1)
      2. travel(travelers, dublin, paris, plane)
      3. stay(travelers, paris, n1, n2)
      4. stay(travelers, paris, n2, n3)
      5. stay(travelers, paris, n3, n4)
      6. stay(travelers, paris, n4, n5)
      7. stay(travelers, paris, n5, n6)
      8. stay(travelers, paris, n6, n7)
      9. stay(travelers, paris, n7, n8)
     10. travel(travelers, paris, rome, train)
     11. stay(travelers, rome, n8, n9)
     12. stay(travelers, rome, n9, n10)
     13. travel(travelers, rome, prague, plane)
     14. stay(travelers, prague, n10, n11)
     15. stay(travelers, prague, n11, n12)
     16. travel(travelers, prague, amsterdam, train)
     17. stay(travelers, amsterdam, n12, n13)
    total-cost: $3128


The plan is a sequence of `stay` and `travel` actions: one night in Dublin, a flight to Paris, and so on. ENHSP prints a summary of its search at the end of its log. This helper pulls single numbers out of that summary, such as `Expanded Nodes:456`:


```python
def enhsp_stat(log, label):
    # pull one number out of ENHSP's end-of-search summary, e.g. "Expanded Nodes:456"
    found = re.findall(rf"^{re.escape(label)}:\s*([\d.]+)", log, re.MULTILINE)
    return int(float(found[-1])) if found else None

enhsp_stats = {label: enhsp_stat(enhsp_log, label) for label in
               ["Expanded Nodes", "States Evaluated", "Number of Dead-Ends detected",
                "Planning Time (msec)", "Search Time (msec)", "Grounding Time", "h(I)"]}
enhsp_stats
```




    {'Expanded Nodes': 456,
     'States Evaluated': 849,
     'Number of Dead-Ends detected': 2318,
     'Planning Time (msec)': 548,
     'Search Time (msec)': 544,
     'Grounding Time': 36,
     'h(I)': 1316}



## 6. From PDDL to a CSP

A **constraint satisfaction problem** (CSP) has three parts:

- a set of **variables**,
- a **domain** for each variable (the values it may take),
- a set of **constraints** that say which combinations of values are allowed.

A solution gives every variable a value from its domain so that every constraint holds.

The PDDL describes the trip as a sequence of actions. The CSP describes it instead as a set of decisions made all at once: *which city is each night spent in?* and *how do we travel between consecutive nights?*

This is a **compact** encoding written by hand for this problem. A generic PDDL-to-CSP encoding would create one 0/1 variable per ground action per time step. Ours uses far fewer variables.

### 6.1 Reading the objects from the PDDL

First we read the names of the cities, modes and nights from the parsed problem, in the order they appear in the problem file.


```python
cities = [o.name for o in problem.objects(problem.user_type("city"))]
modes  = [o.name for o in problem.objects(problem.user_type("mode"))]
nights = [o.name for o in problem.objects(problem.user_type("night"))]
print("cities:", cities)
print("modes: ", modes)
print("nights:", nights)
```

    cities: ['dublin', 'amsterdam', 'prague', 'rome', 'paris']
    modes:  ['plane', 'train', 'bus']
    nights: ['n0', 'n1', 'n2', 'n3', 'n4', 'n5', 'n6', 'n7', 'n8', 'n9', 'n10', 'n11', 'n12', 'n13']


### 6.2 Variables and domains

- `night1 … night13`: the city slept in on that night. Domain: the 5 cities. (`n0` is the starting point before any night, so it gets no variable.)
- `mode1 … mode12`: how we get from `night{i}`'s city to `night{i+1}`'s city. Domain: `stay` (we don't move), `plane`, `train` or `bus`.

That is 25 variables. The search space before any constraint is applied has $5^{13} \times 4^{12} \approx 2 \times 10^{16}$ assignments.


```python
night_vars = [f"night{i}" for i in range(1, len(nights))]
mode_vars  = [f"mode{i}" for i in range(1, len(nights) - 1)]   # mode[i] = travel between night[i] and night[i+1]
variables  = night_vars + mode_vars

domains = {}
for v in night_vars:
    domains[v] = list(cities)
for v in mode_vars:
    domains[v] = ["stay"] + modes

print(len(variables), "variables")
print("night1 domain:", domains["night1"])
print("mode1 domain: ", domains["mode1"])
print(f"search space: {5**13 * 4**12:.1e} complete assignments")
```

    25 variables
    night1 domain: ['dublin', 'amsterdam', 'prague', 'rome', 'paris']
    mode1 domain:  ['stay', 'plane', 'train', 'bus']
    search space: 2.0e+16 complete assignments


### 6.3 Prices and routes

We copy the numbers out of the PDDL's initial state into plain Python dictionaries, so the constraints can look them up quickly.


```python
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

print("lodging:", lodging)
print(len(routes), "routes, e.g.", sorted(routes)[:3])
```

    lodging: {'dublin': 181, 'amsterdam': 222, 'prague': 89, 'rome': 264, 'paris': 213}
    37 routes, e.g. [('dublin', 'amsterdam', 'plane'), ('dublin', 'amsterdam', 'train'), ('dublin', 'paris', 'plane')]


### 6.4 Trip rules that change between problem files

The budget and the Rome nights are read from the PDDL goal rather than typed in. The experiments in section 12 generate problems with different budgets (or none), and some without the Rome rule, so the CSP must follow whatever the problem file says.


```python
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

print("budget_limit:", budget_limit, " rome_nights:", rome_nights)
```

    budget_limit: 3500  rome_nights: [9, 10]


### 6.5 Helper functions

Two helpers are shared by several constraints.

`cal_cost` adds up the cost of an assignment: the room price for every assigned night, plus twice the fare for every leg whose mode and both cities are known. It works on **partial** assignments too. That matters because the search checks constraints after every single choice, long before the plan is complete.

`count_days_in_city` counts the assigned nights in each city.


```python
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
                if (travel_from, travel_to, mode) in routes:
                    fare_cost = fare[travel_from, travel_to, mode]
                    cost_so_far += (fare_cost * 2)
    return cost_so_far


def count_days_in_city(assignment):
    days = {city: 0 for city in cities}
    for i in night_vars:
        if i in assignment:
            city = assignment[i]
            days[city] += 1
    return days
```

### 6.6 The constraints

Each constraint is a function that takes a (possibly partial) assignment and returns `False` only if the assignment **already** breaks the rule. If the variables it needs are not assigned yet, it returns `True`, because the rule might still be met. This is what lets the search reject a bad partial plan early instead of building it to the end.

**Fixed nights (rules 2, 3 and 8).** Night 1 is in Dublin, the last night is in Amsterdam, and the Rome nights are in Rome. `rome_on_night(k)` is a *factory*: it builds one constraint function per Rome night and names it (e.g. `rome_on_night9`), so that the search logs can say which rule rejected a value.


```python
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
```

**Linking the nights and the modes.** These two constraints tie each `mode{i}` variable to the cities on either side of it:

- `same_city`: if two consecutive nights are in the same city, the mode must be `stay`.
- `diff_city`: if they are in different cities, the mode must be a route that exists, so `stay` is not allowed and neither is a bus from Dublin to Paris.

Together they play the role of the `travel` action's `route` precondition in the PDDL.


```python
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
                if (travel_from, travel_to, mode) not in routes:
                    return False
    return True
```

**Budget (rule 5).** Every price is positive, so the cost of a partial plan can only go up as more variables are assigned. If a partial plan is already over budget, no completion of it can fit, so we can reject it straight away.


```python
def budget(assignment):
    return cal_cost(assignment) <= budget_limit
```

**Counting rules (rules 4, 6 and 7).** These rules depend on how many nights each city gets, and they look ahead:

- `most_days_in_paris`: even if *every* unassigned night went to Paris, would Paris still fail to beat some other city? If so, the rule can never be met, so reject now.
- `one_night_in_dublin`: at most one night in Dublin.
- `every_city_visited`: if more cities have zero nights than there are nights left to assign, some city will never be visited.


```python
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
```

**Unbroken blocks (rule 4).** We walk through the assigned nights in order. Once we leave a city it goes into `finished`, and seeing it again later means we went back, which breaks the rule. This replaces the PDDL's `(not (visited ?to))` precondition.


```python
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
```

Finally we collect all the constraints in a list. The searches check them in this order and stop at the first one that fails, so the order affects speed but never the answer.


```python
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

[c.__name__ for c in constraints]
```




    ['every_city_visited',
     'unbroken_blocks',
     'one_night_in_dublin',
     'most_days_in_paris',
     'budget',
     'diff_city',
     'same_city',
     'rome_on_night10',
     'rome_on_night9',
     'leave_from_am',
     'arrive_in_dublin']



### 6.7 Checking the model against the ENHSP plan

Before searching, it is worth checking that the CSP agrees with the PDDL. We decode ENHSP's plan into CSP form: each `stay` action gives the next night's city, and each `travel` action gives the mode for the leg that follows the current night. Then we check it against every constraint and compare the costs.


```python
def enhsp_plan_to_assignment(plan):
    # one stay action per night, travel actions in between -> the CSP's format
    nights_seen, travel = [], {}
    for action in plan.actions:
        args = [str(p) for p in action.actual_parameters]
        if action.action.name == "stay":            # stay(traveler, city, night, next)
            nights_seen.append(args[1])
        else:                                       # travel(traveler, from, to, mode)
            travel[f"mode{len(nights_seen)}"] = args[3]  # leg between night k and k+1
    solution = {v: c for v, c in zip(night_vars, nights_seen)}
    solution.update({m: travel.get(m, "stay") for m in mode_vars})
    return solution

enhsp_solution = enhsp_plan_to_assignment(enhsp_result.plan)
print("Passes every CSP constraint:", all(c(enhsp_solution) for c in constraints))
print(f"CSP cost ${cal_cost(enhsp_solution)} vs PDDL cost ${enhsp_cost}")
```

    Passes every CSP constraint: True
    CSP cost $3128 vs PDDL cost $3128


The two models agree. We can also see a constraint at work: moving the Rome stay one night early breaks a rule.


```python
bad = dict(enhsp_solution)
bad["night10"] = bad["night11"]     # no longer in Rome on night 10
[c.__name__ for c in constraints if not c(bad)]
```




    ['diff_city', 'same_city', 'rome_on_night10']



## 7. Watching the search: a trace helper

`SearchTrace` (from `csp/search_trace.py`) is a logger that the branch-and-bound searches call at each step. It records:

- every complete plan found, printed as it is found,
- which constraint rejected each value, which shows which rules do the most work,
- backtracks, forward-checking prunes and wipe-outs, and branch-and-bound cuts,
- optionally (`verbose=True`), every single decision, indented by depth.


```python
class SearchTrace:
    def __init__(self, name, verbose=False, max_verbose_lines=300):
        self.name = name
        self.verbose = verbose                  # print every decision (long!)
        self.max_verbose_lines = max_verbose_lines
        self.verbose_lines = 0
        self.start = time.time()
        self.end = None

        self.nodes = 0                          # values tried
        self.plans = 0                          # complete plans found
        self.best_cost = None
        self.backtracks = 0                     # times a choice was undone
        self.max_depth = 0
        self.rejected = Counter()               # constraint name -> values it rejected
        self.pruned = Counter()                 # constraint name -> values forward checking removed
        self.wipeouts = 0                       # forward checking left a variable with no values
        self.bound_cuts = 0                     # branch and bound skipped a branch on cost
        self.events = []                        # one dict per plan found (used in section 11)

        print(f"Starting {name} search")

    # ---- hooks called from the search code ----

    def try_value(self, var, value, depth):
        self.nodes += 1
        self.max_depth = max(self.max_depth, depth)
        self._say(depth, f"try {var} = {value}")

    def reject(self, var, value, depth, constraint):
        self.rejected[constraint.__name__] += 1
        self._say(depth, f"  x {var} = {value} breaks {constraint.__name__}")

    def prune(self, constraint):
        self.pruned[constraint.__name__] += 1

    def wipeout(self, var, value, depth, emptied_var):
        self.wipeouts += 1
        self._say(depth, f"  x {var} = {value} leaves {emptied_var} with no values (wipe-out)")

    def bound_cut(self, var, value, depth, partial_cost):
        self.bound_cuts += 1
        self._say(depth, f"  x {var} = {value} already costs ${partial_cost} >= best ${self.best_cost} (bound)")

    def backtrack(self, var, depth):
        self.backtracks += 1
        self._say(depth, f"  <- undo {var}")

    def plan_found(self, assignment, cost):
        # Called for every complete plan the search reaches
        self.plans += 1
        improved = self.best_cost is None or cost < self.best_cost
        if improved:
            self.best_cost = cost
        nights = [assignment[v] for v in night_vars]
        travel = {m: assignment[m] for m in mode_vars if assignment[m] != "stay"}
        self.events.append({"plan": self.plans, "cost": cost, "nodes": self.nodes,
                            "backtracks": self.backtracks, "time": self.elapsed(),
                            "nights": nights, "travel": travel})
        print(f"Plan #{self.plans}: cost ${cost} (best so far ${self.best_cost}, "
              f"{self.nodes} nodes, {self.backtracks} backtracks, {self.elapsed():.2f}s)")
        print("  Nights:", nights)
        print("  Travel:", travel)

    # ---- output ----

    def elapsed(self):
        # frozen once summary() is called, so later reads report the search's own time
        return (self.end or time.time()) - self.start

    def _say(self, depth, text):
        if not self.verbose:
            return
        if self.verbose_lines < self.max_verbose_lines:
            print("  " * depth + text)
        elif self.verbose_lines == self.max_verbose_lines:
            print(f"... (verbose trace cut off after {self.max_verbose_lines} lines)")
        self.verbose_lines += 1

    def summary(self):
        self.end = time.time()
        print()
        print(f"Search stats for {self.name}:")
        print(f"  nodes (values tried): {self.nodes}")
        print(f"  plans found:          {self.plans}")
        print(f"  backtracks:           {self.backtracks}")
        print(f"  max depth:            {self.max_depth} / {len(night_vars) + len(mode_vars)} variables")
        if self.bound_cuts:
            print(f"  branch-and-bound cuts: {self.bound_cuts}")
        if self.wipeouts:
            print(f"  forward-check wipe-outs: {self.wipeouts}")
        if self.rejected:
            print("  values rejected by each constraint (when tried):")
            for name, n in self.rejected.most_common():
                print(f"    {name:22} {n}")
        if self.pruned:
            print("  values pruned ahead of time by each constraint (forward checking):")
            for name, n in self.pruned.most_common():
                print(f"    {name:22} {n}")
        print(f"  time: {self.elapsed():.2f}s")
        print()
```

`is_consistent` tries a value and checks it against every constraint. It uses `first_broken`, which does the same check as `all(constraint(assignment) ...)` but returns the first constraint that fails (or `None`), so the trace can record which one it was. Both searches use it.


```python
def first_broken(constraints, assignment):
    return next((c for c in constraints if not c(assignment)), None)


def is_consistent(var, value, assignment, constraints, depth):
    # Try the value, check every constraint, then undo the try
    assignment[var] = value
    broken = first_broken(constraints, assignment)
    del assignment[var]
    if broken is not None:
        trace.reject(var, value, depth, broken)
    return broken is None
```

A small function prints any solution in a readable form. We will reuse it for every solver.


```python
def show_solution(solution, label, extra=""):
    if solution is None:
        print(f"{label}: no solution found {extra}")
        return
    print(f"{label}: solution found {extra}")
    print("  Nights:", [solution[v] for v in night_vars])
    print("  Travel:", {v: solution[v] for v in mode_vars if solution[v] != "stay"})
    print(f"  Total cost: ${cal_cost(solution)}")
```

## 8. Backtracking + branch and bound (cheapest plan)

Backtracking is depth-first search over partial assignments:

1. Pick an unassigned variable.
2. For each value in its domain, check whether the partial assignment still satisfies every constraint.
3. If it does, assign the value (**choose**) and recurse (**explore**). If the recursion finds a complete plan, return it.
4. Otherwise remove the value (**unchoose**) and try the next one. If no value works, return `None` so the level above tries its next value: that is the *backtrack*.

Variables are picked in their natural order (`night1 … night13`, then `mode1 … mode12`), with no variable-ordering heuristic. The general backtracking code is adapted from [this CSP guide](https://generalistprogrammer.com/tutorials/constraint-satisfaction-problems-complete-guide).

On its own, backtracking stops at the first plan that meets every rule. That plan is within budget, but not necessarily the cheapest. **Branch and bound** turns backtracking into an optimizer. It makes two changes:

- **Branch:** when a complete plan is found, record it if it beats the best so far, then *keep searching* instead of stopping.
- **Bound:** after each choice, compute the cost of the partial plan. Costs only go up as more is assigned, so if the partial cost is already ≥ the best complete plan, nothing below this branch can win, and we skip it.

When the search ends, it has looked at (or ruled out) every branch, so the best plan it kept is **proven optimal**.

The search state lives in module-level globals (`nodes`, `best_solution`, `best_cost`, `trace`), as in the original scripts. `reset_search` sets them back before each run.

`nodes` counts every value tried, so we can compare how much work each algorithm does.


```python
verbose = False             # True prints every decision the search makes (first 300 lines)


def reset_search(name):
    global nodes, best_solution, best_cost, trace
    nodes = 0                   # how many assignments the search has tried
    best_solution = None        # cheapest complete plan found so far
    best_cost = float("inf")    # its cost (infinity until the first plan is found)
    trace = SearchTrace(name, verbose=verbose)


def backtracking_bnb_search(variables, domains, constraints, assignment=None):
    # Branch and bound: search every branch, but skip any branch that
    # already costs as much as the best complete plan found so far.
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

    for value in domains[var]:
        nodes += 1
        trace.try_value(var, value, depth)
        if is_consistent(var, value, assignment, constraints, depth):
            assignment[var] = value                 # CHOOSE
            # BOUND: costs only go up as more is assigned, so if this partial
            # plan already costs >= the best complete plan, nothing below it can win.
            partial_cost = cal_cost(assignment)
            if partial_cost < best_cost:
                backtracking_bnb_search(             # EXPLORE
                    variables, domains, constraints, assignment
                )
            else:
                trace.bound_cut(var, value, depth, partial_cost)
            del assignment[var]                      # UNCHOOSE / backtrack
            trace.backtrack(var, depth)

    return best_solution  # None if no valid plan exists
```


```python
reset_search("backtracking + branch and bound")
solution = backtracking_bnb_search(variables, domains, constraints)
trace.summary()
show_solution(solution, "Backtracking + B&B", f"({nodes} nodes, {trace.elapsed():.2f}s)")
bt_trace = trace     # keep for the comparison in section 11
```

    Starting backtracking + branch and bound search


    Plan #1: cost $3488 (best so far $3488, 5091 nodes, 1006 backtracks, 0.04s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'plane', 'mode10': 'train'}
    Plan #2: cost $3470 (best so far $3470, 5107 nodes, 1011 backtracks, 0.04s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'train', 'mode10': 'plane'}
    Plan #3: cost $3306 (best so far $3306, 5116 nodes, 1014 backtracks, 0.04s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'train', 'mode10': 'train'}
    Plan #4: cost $3268 (best so far $3268, 5165 nodes, 1029 backtracks, 0.04s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'train', 'mode8': 'train', 'mode10': 'train'}


    Plan #5: cost $3230 (best so far $3230, 14815 nodes, 3225 backtracks, 0.15s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode6': 'train', 'mode10': 'plane', 'mode12': 'train'}
    Plan #6: cost $3179 (best so far $3179, 15221 nodes, 3364 backtracks, 0.15s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode7': 'train', 'mode10': 'plane', 'mode12': 'train'}
    Plan #7: cost $3128 (best so far $3128, 15458 nodes, 3450 backtracks, 0.16s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
    
    Search stats for backtracking + branch and bound:
      nodes (values tried): 15576
      plans found:          7
      backtracks:           3507
      max depth:            24 / 25 variables
      branch-and-bound cuts: 259
      values rejected by each constraint (when tried):
        unbroken_blocks        8788
        same_city              1224
        rome_on_night9         852
        most_days_in_paris     539
        diff_city              245
        budget                 197
        every_city_visited     121
        rome_on_night10        68
        leave_from_am          30
        arrive_in_dublin       4
        one_night_in_dublin    1
      time: 0.16s
    
    Backtracking + B&B: solution found (15576 nodes, 0.16s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
      Total cost: $3128


The log shows the search improving step by step. Each new plan is cheaper than the last, and it ends at **$3,128**: Dublin 1 night → plane → Paris 7 → train → Rome 2 → plane → Prague 2 → train → Amsterdam 1.

The per-constraint counts show where the work goes. Most rejected values are thrown out by the counting rules and the route rules, while the budget rule only matters near the end.

Try setting `verbose = True` in the cell above and re-running the search to watch the first 300 decisions one by one.

## 9. Forward checking + branch and bound

Backtracking only finds out that a choice is bad when it *tries* a value that breaks a rule, which may be many levels deeper. **Forward checking** (Haralick & Elliott, 1980) looks ahead. After each choice `var = value`, it goes through every *unassigned* variable and removes from its domain any value that would now break a constraint. If some variable is left with **no** values (a *domain wipe-out*), the choice is a dead end, and we undo it right away. Here we add forward checking to the branch-and-bound search from section 8.

Because forward checking edits the domains, we need to undo those edits when we backtrack. `forward_check` returns the list of `(variable, removed value)` pairs it pruned (and tells the trace which constraint pruned each one), and `restore` puts them back. `restore` also re-sorts each domain into its original order, so forward checking tries values in the same order as backtracking + branch and bound. That keeps the comparison fair.


```python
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
```

The search is the branch-and-bound search from section 8 with one extra step: after a value passes the consistency check, call `forward_check`, and only go on (bound check, then recurse) if no domain was wiped out. Whatever happens, the pruned values are restored before trying the next value.


```python
def forwardchecking_bnb_search(variables, domains, constraints, assignment=None):
    # Forward checking + branch and bound: search every branch, prune values that
    # break a constraint, and skip any branch that already costs as much as the
    # best complete plan found so far.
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
                # BOUND: if this partial plan already costs >= the best complete plan,
                # nothing below it can win.
                partial_cost = cal_cost(assignment)
                if partial_cost < best_cost:
                    forwardchecking_bnb_search(      # EXPLORE
                        variables, domains, constraints, assignment
                    )
                else:
                    trace.bound_cut(var, value, depth, partial_cost)
                del assignment[var]                  # UNCHOOSE / backtrack
                trace.backtrack(var, depth)
            restore(pruned, domains, original_domains)   # put pruned values back

    return best_solution  # None if no valid plan exists
```


```python
reset_search("forward checking + branch and bound")
solution = forwardchecking_bnb_search(variables, copy.deepcopy(domains), constraints)
trace.summary()
show_solution(solution, "Forward checking + B&B", f"({nodes} nodes, {trace.elapsed():.2f}s)")
fc_trace = trace     # keep for the comparison in section 11
```

    Starting forward checking + branch and bound search
    Plan #1: cost $3488 (best so far $3488, 157 nodes, 53 backtracks, 0.06s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'plane', 'mode10': 'train'}
    Plan #2: cost $3470 (best so far $3470, 162 nodes, 58 backtracks, 0.06s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'train', 'mode10': 'plane'}
    Plan #3: cost $3306 (best so far $3306, 165 nodes, 61 backtracks, 0.06s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'plane', 'mode8': 'train', 'mode10': 'train'}
    Plan #4: cost $3268 (best so far $3268, 179 nodes, 74 backtracks, 0.06s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'train', 'mode8': 'train', 'mode10': 'train'}


    Plan #5: cost $3230 (best so far $3230, 1214 nodes, 760 backtracks, 0.32s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode6': 'train', 'mode10': 'plane', 'mode12': 'train'}
    Plan #6: cost $3179 (best so far $3179, 1345 nodes, 861 backtracks, 0.34s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode7': 'train', 'mode10': 'plane', 'mode12': 'train'}
    Plan #7: cost $3128 (best so far $3128, 1431 nodes, 940 backtracks, 0.36s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
    
    Search stats for forward checking + branch and bound:
      nodes (values tried): 1467
      plans found:          7
      backtracks:           994
      max depth:            24 / 25 variables
      branch-and-bound cuts: 113
      forward-check wipe-outs: 469
      values rejected by each constraint (when tried):
        arrive_in_dublin       4
      values pruned ahead of time by each constraint (forward checking):
        unbroken_blocks        1177
        same_city              747
        budget                 512
        diff_city              144
        most_days_in_paris     130
        one_night_in_dublin    12
        every_city_visited     9
        rome_on_night9         3
        rome_on_night10        3
        leave_from_am          3
      time: 0.37s
    
    Forward checking + B&B: solution found (1467 nodes, 0.37s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
      Total cost: $3128


Same optimal plan, same $3,128, found in the same order of improving plans, but with about a tenth of the values tried. The summary also shows that forward checking almost never *rejects* a value when it tries it, because the bad values were already pruned from the domain.

Fewer nodes does not mean faster, though. Each forward-checking step re-tests every remaining value of every unassigned variable against every constraint, so each node costs much more. On this problem forward checking takes longer in wall-clock time than backtracking + branch and bound.

## 10. CP-SAT

[CP-SAT](https://developers.google.com/optimization/cp/cp_solver) is the constraint solver in Google OR-Tools. It combines constraint propagation, SAT-style clause learning and linear-programming bounds. We give it the same variables and rules, written in its modelling language.

The main difference from our hand-written searches: CP-SAT does not accept Python functions as constraints. Every rule has to be written as a *declarative* constraint over integer or boolean variables, and the solver decides how to search.

### 10.1 Variables

CP-SAT only works with integers, so every city and mode is mapped to an index. `city[v]` and `mode[m]` correspond to the CSP's `night{i}` and `mode{i}` variables.

We also add a boolean "one-hot" view: `in_city[v, c]` is true exactly when night `v` is spent in city `c`. Counting nights per city then becomes a sum of booleans.


```python
travellers = 2                                             # fares are per person, cal_cost doubles them

city_index = {c: i for i, c in enumerate(cities)}          # 'dublin' -> 0, ...
mode_names = ["stay"] + modes                              # same order as the CSP domains
mode_index = {m: i for i, m in enumerate(mode_names)}      # 'stay' -> 0, 'plane' -> 1, ...

model = cp_model.CpModel()

# city[v] = index of the city slept in on night v
city = {v: model.new_int_var(0, len(cities) - 1, v) for v in night_vars}
# mode[m] = how we travel between night_vars[j] and night_vars[j+1]
mode = {m: model.new_int_var(0, len(mode_names) - 1, m) for m in mode_vars}

# in_city[v, c] is True exactly when night v is spent in city c
in_city = {}
for v in night_vars:
    for c in cities:
        b = model.new_bool_var(f"{v}_in_{c}")
        model.add(city[v] == city_index[c]).only_enforce_if(b)
        model.add(city[v] != city_index[c]).only_enforce_if(~b)
        in_city[v, c] = b
    model.add_exactly_one(in_city[v, c] for c in cities)

# days[c] = number of nights spent in city c (a linear expression, not a variable)
days = {c: sum(in_city[v, c] for v in night_vars) for c in cities}
```

### 10.2 Fixed nights

`arrive_in_dublin`, `leave_from_am` and the Rome nights become simple equalities.


```python
model.add(city["night1"] == city_index["dublin"])
model.add(city[night_vars[-1]] == city_index["amsterdam"])
for k in rome_nights:
    model.add(city[f"night{k}"] == city_index["rome"])
```

### 10.3 Legs: `same_city` + `diff_city` as one table constraint

A **table constraint** (`add_allowed_assignments`) lists every allowed combination of values. For each leg, the allowed `(from, to, mode, cost)` rows are: stay in the same city for free, or take any route that exists at its price for two. This one constraint covers both `same_city` and `diff_city`, and it also gives us each leg's cost for the budget and the objective.


```python
legal_legs = [(city_index[c], city_index[c], mode_index["stay"], 0) for c in cities]
legal_legs += [(city_index[a], city_index[b], mode_index[m], fare[a, b, m] * travellers) for (a, b, m) in routes]
max_leg_cost = max(cost for *_, cost in legal_legs)

travel_cost = []
for j, m in enumerate(mode_vars):
    before, after = night_vars[j], night_vars[j + 1]
    leg_cost = model.new_int_var(0, max_leg_cost, f"{m}_cost")
    model.add_allowed_assignments([city[before], city[after], mode[m], leg_cost], legal_legs)
    travel_cost.append(leg_cost)

print(len(legal_legs), "allowed rows per leg")
```

    42 allowed rows per leg


### 10.4 Budget and counting rules

The total cost is the same formula as `cal_cost`. The counting rules become linear inequalities over `days`.


```python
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
```

### 10.5 Unbroken blocks

A city's nights form one block exactly when the city is *entered* at most once. `starts[v, c]` is true when night `v` is in `c` but the night before was not, and we require at most one such start per city. Night 1 counts as a start for whichever city it is in.


```python
for c in cities:
    starts = [in_city[night_vars[0], c]]
    for prev, v in zip(night_vars, night_vars[1:]):
        s = model.new_bool_var(f"start_{c}_{v}")
        # s <-> in_city[v, c] and not in_city[prev, c]
        model.add_bool_and([in_city[v, c], ~in_city[prev, c]]).only_enforce_if(s)
        model.add_bool_or([~in_city[v, c], in_city[prev, c]]).only_enforce_if(~s)
        starts.append(s)
    model.add(sum(starts) <= 1)
```

### 10.6 Objective and solving

We ask for the cheapest plan, the same goal as branch and bound. `InterimPlanPrinter` is a callback that CP-SAT calls every time it finds a plan cheaper than the last one, so we can watch it improve the same way as the trace above. It also prints CP-SAT's **lower bound**: the solver's proof that no plan can cost less than this. When the bound meets the best cost, the plan is proven optimal.


```python
model.minimize(total_cost)


def decode(solver):
    # Turn the solver's integers back into the same dict format the other searches use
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
        self.events = []   # one dict per plan found (used in section 11)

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
```

We run CP-SAT on a single thread for a fairer comparison with the other searches. Set `log_search_progress = True` to see CP-SAT's own (long) internal log of presolve, propagation and bounds.


```python
solver = cp_model.CpSolver()
solver.parameters.num_workers = 1                 # single thread, like the other searches
solver.parameters.log_search_progress = False     # True prints CP-SAT's internal search log

cp_printer = InterimPlanPrinter()
status = solver.solve(model, cp_printer)
print()

if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    print(f"No solution found ({solver.status_name(status)}, {solver.num_branches} branches)")
else:
    cp_solution = decode(solver)
    show_solution(cp_solution, "CP-SAT", f"({solver.status_name(status)}, {solver.num_branches} branches, "
                  f"{solver.num_conflicts} conflicts, {solver.wall_time:.2f}s)")
    # sanity check against the hand-written constraint functions
    print("Passes the CSP constraints:", all(c(cp_solution) for c in constraints))
```

    Plan #1: cost $3268 (lower bound $2966, 809 branches, 0.03s)
      Nights: ['dublin', 'prague', 'prague', 'prague', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'amsterdam', 'amsterdam', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode4': 'train', 'mode8': 'train', 'mode10': 'train'}
    Plan #2: cost $3128 (lower bound $2966, 817 branches, 0.03s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
    
    CP-SAT: solution found (OPTIMAL, 819 branches, 4 conflicts, 0.03s)
      Nights: ['dublin', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'paris', 'rome', 'rome', 'prague', 'prague', 'amsterdam']
      Travel: {'mode1': 'plane', 'mode8': 'train', 'mode10': 'plane', 'mode12': 'train'}
      Total cost: $3128
    Passes the CSP constraints: True


CP-SAT finds only a couple of plans on the way and reaches the optimum after a few hundred branches. Its linear-programming lower bound steers it toward cheap regions of the search space from the start. Its answer also passes the hand-written constraint functions from section 6, which is an independent check that the two encodings agree.

## 11. Comparing the solvers

Now we put the four cost-minimizing solvers side by side. This is a short version of `csp/compare_searches.py`, which writes the full report to `csp/search_comparison.md`.

**The units differ.** For the hand-written searches a *node* is one value tried. CP-SAT counts *branches* (decisions), and it also does a lot of work outside them (presolve, propagation, LP bounds). ENHSP counts *expanded states*, where each state is a partial itinerary after one PDDL action. Compare these numbers loosely.


```python
bt_label, fc_label, cp_label, eh_label = "Backtracking + B&B", "Forward checking + B&B", "CP-SAT", "ENHSP (baseline)"
eh_search = enhsp_stats["Search Time (msec)"] / 1000

summary = pd.DataFrame({
    bt_label: [bt_trace.best_cost, bt_trace.nodes, bt_trace.events[0]["nodes"], bt_trace.plans,
         bt_trace.backtracks, round(bt_trace.elapsed(), 2)],
    fc_label: [fc_trace.best_cost, fc_trace.nodes, fc_trace.events[0]["nodes"], fc_trace.plans,
         fc_trace.backtracks, round(fc_trace.elapsed(), 2)],
    cp_label: [int(solver.objective_value), solver.num_branches, cp_printer.events[0]["nodes"],
         len(cp_printer.events), solver.num_conflicts, round(solver.wall_time, 2)],
    eh_label: [enhsp_cost, enhsp_stats["Expanded Nodes"], enhsp_stats["Expanded Nodes"], 1,
         None, round(eh_search, 2)],
}, index=["Cheapest cost ($)", "Search effort (nodes / branches / states)",
          "...until first plan", "Plans found on the way",
          "Backtracks / conflicts", "Search time (s)"], dtype=object)
summary
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>Backtracking + B&amp;B</th>
      <th>Forward checking + B&amp;B</th>
      <th>CP-SAT</th>
      <th>ENHSP (baseline)</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>Cheapest cost ($)</th>
      <td>3128</td>
      <td>3128</td>
      <td>3128</td>
      <td>3128</td>
    </tr>
    <tr>
      <th>Search effort (nodes / branches / states)</th>
      <td>15576</td>
      <td>1467</td>
      <td>819</td>
      <td>456</td>
    </tr>
    <tr>
      <th>...until first plan</th>
      <td>5091</td>
      <td>157</td>
      <td>809</td>
      <td>456</td>
    </tr>
    <tr>
      <th>Plans found on the way</th>
      <td>7</td>
      <td>7</td>
      <td>2</td>
      <td>1</td>
    </tr>
    <tr>
      <th>Backtracks / conflicts</th>
      <td>3507</td>
      <td>994</td>
      <td>4</td>
      <td>None</td>
    </tr>
    <tr>
      <th>Search time (s)</th>
      <td>0.16</td>
      <td>0.37</td>
      <td>0.03</td>
      <td>0.54</td>
    </tr>
  </tbody>
</table>
</div>



### Path to the optimum

Each row is a plan cost that some solver reported, from most to least expensive. Each cell shows how much effort that solver had spent when it found the plan. A blank cell means the solver jumped straight past that cost. ENHSP only ever reports one plan: A* stops at the first goal it reaches, which is already the cheapest.


```python
events = {bt_label: bt_trace.events, fc_label: fc_trace.events, cp_label: cp_printer.events,
          eh_label: [{"cost": enhsp_cost, "nodes": enhsp_stats["Expanded Nodes"]}]}
costs = sorted({e["cost"] for evs in events.values() for e in evs}, reverse=True)

path = pd.DataFrame(
    {name: [next((e["nodes"] for e in evs if e["cost"] == c), None) for c in costs]
     for name, evs in events.items()},
    index=pd.Index(costs, name="Plan cost ($)"))
path.astype("Int64")
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>Backtracking + B&amp;B</th>
      <th>Forward checking + B&amp;B</th>
      <th>CP-SAT</th>
      <th>ENHSP (baseline)</th>
    </tr>
    <tr>
      <th>Plan cost ($)</th>
      <th></th>
      <th></th>
      <th></th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>3488</th>
      <td>5091</td>
      <td>157</td>
      <td>&lt;NA&gt;</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3470</th>
      <td>5107</td>
      <td>162</td>
      <td>&lt;NA&gt;</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3306</th>
      <td>5116</td>
      <td>165</td>
      <td>&lt;NA&gt;</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3268</th>
      <td>5165</td>
      <td>179</td>
      <td>809</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3230</th>
      <td>14815</td>
      <td>1214</td>
      <td>&lt;NA&gt;</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3179</th>
      <td>15221</td>
      <td>1345</td>
      <td>&lt;NA&gt;</td>
      <td>&lt;NA&gt;</td>
    </tr>
    <tr>
      <th>3128</th>
      <td>15458</td>
      <td>1431</td>
      <td>817</td>
      <td>456</td>
    </tr>
  </tbody>
</table>
</div>



### The plans

The helper below turns a plan into a one-line itinerary: City (nights there), with the transport used between cities.


```python
def itinerary(nights, travel):
    # nights ['dublin', 'paris', 'paris', ...] + travel {'mode1': 'plane', ...}
    # -> "Dublin (1) —plane→ Paris (7) —train→ ..."
    blocks = []
    for c in nights:
        if blocks and blocks[-1][0] == c:
            blocks[-1][1] += 1
        else:
            blocks.append([c, 1])
    legs = list(travel.values())     # one leg per change of city, in order
    out = f"{blocks[0][0].title()} ({blocks[0][1]})"
    for (c, k), leg in zip(blocks[1:], legs):
        out += f" —{leg}→ {c.title()} ({k})"
    return out


for e in bt_trace.events:
    stay = sum(lodging[c] for c in e["nights"])
    tag = "   <- optimal" if e["cost"] == costs[-1] else ""
    print(f"${e['cost']:,}: {itinerary(e['nights'], e['travel'])}{tag}")
    print(f"        lodging ${stay:,} + travel ${e['cost'] - stay:,}")
```

    $3,488: Dublin (1) —plane→ Prague (3) —plane→ Paris (4) —plane→ Rome (2) —train→ Amsterdam (3)
            lodging $2,494 + travel $994
    $3,470: Dublin (1) —plane→ Prague (3) —plane→ Paris (4) —train→ Rome (2) —plane→ Amsterdam (3)
            lodging $2,494 + travel $976
    $3,306: Dublin (1) —plane→ Prague (3) —plane→ Paris (4) —train→ Rome (2) —train→ Amsterdam (3)
            lodging $2,494 + travel $812
    $3,268: Dublin (1) —plane→ Prague (3) —train→ Paris (4) —train→ Rome (2) —train→ Amsterdam (3)
            lodging $2,494 + travel $774
    $3,230: Dublin (1) —plane→ Paris (5) —train→ Rome (4) —plane→ Prague (2) —train→ Amsterdam (1)
            lodging $2,702 + travel $528
    $3,179: Dublin (1) —plane→ Paris (6) —train→ Rome (3) —plane→ Prague (2) —train→ Amsterdam (1)
            lodging $2,651 + travel $528
    $3,128: Dublin (1) —plane→ Paris (7) —train→ Rome (2) —plane→ Prague (2) —train→ Amsterdam (1)   <- optimal
            lodging $2,600 + travel $528


### Which constraints did the work

How many candidate values each constraint ruled out. Backtracking only discovers a violation when it *tries* a value. Forward checking removes values from future variables *ahead of time*, so it rarely has to reject a value it tries. CP-SAT compiles constraints into its own internal form, and ENHSP works on PDDL actions, so neither has a per-constraint count.


```python
names = sorted(set(bt_trace.rejected) | set(fc_trace.rejected) | set(fc_trace.pruned),
               key=lambda k: -(bt_trace.rejected[k] + fc_trace.rejected[k] + fc_trace.pruned[k]))
pd.DataFrame({f"{bt_label}: rejected when tried": [bt_trace.rejected[k] for k in names],
              f"{fc_label}: pruned ahead": [fc_trace.pruned[k] for k in names],
              f"{fc_label}: rejected when tried": [fc_trace.rejected[k] for k in names]},
             index=pd.Index(names, name="constraint"))
```




<div>
<style scoped>
    .dataframe tbody tr th:only-of-type {
        vertical-align: middle;
    }

    .dataframe tbody tr th {
        vertical-align: top;
    }

    .dataframe thead th {
        text-align: right;
    }
</style>
<table border="1" class="dataframe">
  <thead>
    <tr style="text-align: right;">
      <th></th>
      <th>Backtracking + B&amp;B: rejected when tried</th>
      <th>Forward checking + B&amp;B: pruned ahead</th>
      <th>Forward checking + B&amp;B: rejected when tried</th>
    </tr>
    <tr>
      <th>constraint</th>
      <th></th>
      <th></th>
      <th></th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <th>unbroken_blocks</th>
      <td>8788</td>
      <td>1177</td>
      <td>0</td>
    </tr>
    <tr>
      <th>same_city</th>
      <td>1224</td>
      <td>747</td>
      <td>0</td>
    </tr>
    <tr>
      <th>rome_on_night9</th>
      <td>852</td>
      <td>3</td>
      <td>0</td>
    </tr>
    <tr>
      <th>budget</th>
      <td>197</td>
      <td>512</td>
      <td>0</td>
    </tr>
    <tr>
      <th>most_days_in_paris</th>
      <td>539</td>
      <td>130</td>
      <td>0</td>
    </tr>
    <tr>
      <th>diff_city</th>
      <td>245</td>
      <td>144</td>
      <td>0</td>
    </tr>
    <tr>
      <th>every_city_visited</th>
      <td>121</td>
      <td>9</td>
      <td>0</td>
    </tr>
    <tr>
      <th>rome_on_night10</th>
      <td>68</td>
      <td>3</td>
      <td>0</td>
    </tr>
    <tr>
      <th>leave_from_am</th>
      <td>30</td>
      <td>3</td>
      <td>0</td>
    </tr>
    <tr>
      <th>one_night_in_dublin</th>
      <td>1</td>
      <td>12</td>
      <td>0</td>
    </tr>
    <tr>
      <th>arrive_in_dublin</th>
      <td>4</td>
      <td>0</td>
      <td>4</td>
    </tr>
  </tbody>
</table>
</div>



**What this shows:**

- All four solvers agree that the cheapest plan costs **$3,128**, and each one proves it optimal.
- Forward checking tries about 10× fewer values than backtracking and reaches its first plan much sooner, but each step does more work, so its wall-clock time is longer.
- CP-SAT needs the fewest decisions among the CSP solvers and is the fastest overall, because its propagation and LP bounds rule out most of the search space before branching.
- ENHSP solves the PDDL directly with no hand encoding. Its search is quick, but the whole call takes longer because it also has to start Java and ground the PDDL.

## 12. Scaling experiments

One problem is not enough to say when each approach works and when it breaks. The `experiments/` folder generates harder versions of the trip and runs every solver on each one.

### 12.1 Generating problems

`experiments/make_instance.py` writes a PDDL problem file from the CSVs. With no options it rebuilds the real trip. The options make bigger or harder versions:

| Option | Effect |
| :--- | :--- |
| `nights` | a longer trip |
| `extra_cities` | add made-up cities (`synth1`, …) with random prices in the range of the real ones |
| `budget` | a different budget, or `None` for no budget goal |
| `rome_nights` | `()` drops the Rome rule, so the problem is looser |
| `drop` | remove this fraction of routes at random |
| `price_noise` | scale every price by a random factor in 1 ± this |

Here we import its `make_problem` function and generate a 16-night trip with one extra city:


```python
sys.path.insert(0, str(root / "experiments"))
from make_instance import make_problem

text = make_problem(nights=16, extra_cities=1, budget=None)
print("\n".join(text.splitlines()[:16]), "\n...")
```

    ; Generated by experiments/make_instance.py: 16 nights, 6 cities, budget none, Rome nights [9, 10], drop_routes=0.0, price_noise=0.0, seed=0
    ; synth1 are made-up cities with random prices, not real data.
    ; Fares are per person (the travel action adds 2 x fare); lodging is per room per night.
    
    (define (problem travel-problem)
      (:domain travel)
    
      (:objects
        travelers - traveler
        dublin amsterdam prague rome paris synth1 - city
        plane train bus - mode
        n0 n1 n2 n3 n4 n5 n6 n7 n8 n9 n10 n11 n12 n13 n14 n15 n16 - night
      )
    
      (:init
        (at travelers dublin) 
    ...


### 12.2 Running a solver on a generated problem

The CSP model above reads `TRAVEL_PROBLEM` when it is built, and the search code keeps its counters in globals. So the experiment harness runs each solver in a **fresh Python process** with `experiments/run_one.py`, which prints one line of JSON. Every plan a solver returns is checked against the CSP constraints (`valid`).

Here we run CP-SAT on the generated problem. The file is written to a temporary folder so the project folder is left unchanged.


```python
import json
import subprocess
import tempfile

tmp = Path(tempfile.mkdtemp())
instance = tmp / "nights16_cities6.pddl"
instance.write_text(text)

out = subprocess.run([sys.executable, str(root / "experiments" / "run_one.py"),
                      "--solver", "cpsat", "--problem", str(instance), "--timeout", "30"],
                     capture_output=True, text=True)
result = json.loads(out.stdout.strip().splitlines()[-1])
{k: result[k] for k in ["status", "cost", "valid", "time_s", "nodes", "nodes_unit"]}
```




    {'status': 'optimal',
     'cost': 3591,
     'valid': True,
     'time_s': 0.053011722000000004,
     'nodes': 387,
     'nodes_unit': 'branches'}



### 12.3 The full experiment run

`experiments/run_experiments.py` varies one thing at a time from the real trip:

- **nights**: longer trips (13 → 60 nights)
- **cities**: 5 → 10 cities
- **budget**: the budget tightened until no plan exists
- **no_rome**: longer trips without the Rome rule
- **routes**: a random fraction of routes removed
- **prices**: every price scaled by ±20%, over several random seeds

To keep the problems as tight as the real one, each problem's budget is set to 1.12× its cheapest cost ($3,500 / $3,128 ≈ 1.12). On the axes where problems grow, a solver that runs out of time is skipped on the bigger problems.

The run writes `experiments/instances/*.pddl`, `experiments/results/results.csv` and `experiments/results/summary.md`. The quick version takes a few minutes, so it is switched off by default. Set `run_experiments = True` to run it.


```python
run_experiments = False

if run_experiments:
    subprocess.run([sys.executable, "run_experiments.py", "--quick", "--timeout", "20"],
                   cwd=root / "experiments", check=True)

results_csv = root / "experiments" / "results" / "results.csv"
if results_csv.exists():
    results = pd.read_csv(results_csv)
    display(results.pivot_table(index=["axis", "label"], columns="solver",
                                values="time_s", aggfunc="median", sort=False).round(2))
else:
    print("No results yet: set run_experiments = True and re-run this cell.")
```

    No results yet: set RUN_EXPERIMENTS = True and re-run this cell.


**Findings from the quick run** (20-second limit per solver):

- CP-SAT solved every problem in under 0.2 s.
- At 8 cities, backtracking, forward checking and ENHSP all ran out of time, while CP-SAT took 0.15 s.
- On longer trips forward checking was *slower* than backtracking + branch and bound (10.9 s vs 1.6 s at 25 nights). Its pruning saves nodes, but each node costs more.
- Once the budget was set below $3,128, every solver proved that no plan exists.

## Summary

- The trip can be written in **PDDL** as a sequence of `stay` and `travel` actions, and solved directly by a numeric planner (ENHSP).
- The same trip can be written as a compact **CSP**: 13 city variables and 12 mode variables, with constraints written as Python functions that work on partial assignments.
- **Backtracking with branch and bound** searches every branch but skips any that already costs too much, so it proves which plan is cheapest. **Forward checking** cuts the number of nodes about 10× but costs more per node.
- **CP-SAT** solves the same model fastest and keeps scaling long after the hand-written searches and the PDDL planner give up.
- All four approaches agree on the cheapest trip, at **$3,128 for two**: Dublin (1 night) → plane → Paris (7) → train → Rome (2) → plane → Prague (2) → train → Amsterdam (1).
