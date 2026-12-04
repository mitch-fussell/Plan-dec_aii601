# Talk script: tutorial sections 1 to 5 (about 3.5 minutes)

Timings are rough. Text in italics is a cue for what to show.

## [0:00 – 0:45] 1. The problem
*Show the 8 rules.*

"Our project plans a 14-day European vacation for two travelers. They visit five cities: Dublin, Amsterdam, Prague, Rome and Paris. There are eight rules. They land in Dublin on day 1 and fly home from Amsterdam on day 14. Each city is visited once, in one unbroken block. Paris gets more nights than any other city. Dublin gets at most one night. They must be in Rome on days 9 and 10. The total for lodging and transport can't go over $3,500.

To keep it simple, we count nights. That gives 13 hotel nights, and day 14 is just the flight home. Among all the plans that follow the rules, we want the cheapest one."

## [0:45 – 1:05] 2. Setup

"The setup is light. We use three Python packages: unified-planning to read PDDL, up-enhsp for the planner, which needs Java, and OR-Tools for CP-SAT, which we use later. Everything installs from one requirements file."

## [1:05 – 2:00] 3. The data
*Show the hotel and fare tables.*

"Everything the planner knows about cost comes from two CSV files. The first has one hotel price per night for each city. It's the average 3-star price from Skyscanner, and it covers one room for both travelers. The second has one fare per person for every city pair and every mode. Flights come from KAYAK, trains from Trainline and buses from Rome2Rio. We treat fares as the same in both directions. Where a mode doesn't exist, like a bus from Dublin to Paris, we leave the row out and the models treat it as unavailable.

The cost rule is:

total cost = sum of the lodging price for each night + 2 × sum of the fare on each leg, and it must be at most 3,500.

The 2 is there because fares are per person. We used AI to gather these prices, and we say so in the notebook."

## [2:00 – 2:50] 4. The problem in PDDL
*Show the domain file.*

"Next we write the problem in PDDL, the standard language for AI planning. It has two files. The domain says how the world works, and it's the same for any trip. It defines two actions. Stay spends a night in the current city and adds that city's hotel price to the total cost. Travel moves to a new city that hasn't been visited yet, and adds twice the fare. The problem file lists the cities, the modes and the 13 nights, plus all the prices and routes. The starting state and the goal encode the rules. So the trip becomes a sequence of stay and travel actions that reaches the goal."

## [2:50 – 3:35] 5. Baseline: ENHSP
*Show the plan output.*

"We need something to compare against, so our baseline solves the PDDL as written, with no hand-made encoding. We use ENHSP, a planner for numeric PDDL. In its optimal mode it runs A* with an admissible heuristic, so the first plan it returns is guaranteed to be the cheapest. It solved the problem optimally in about 1.1 seconds, and the plan costs $3,128 for two: one night in Dublin, a flight to Paris, seven nights there, a train to Rome for two nights, a flight to Prague for two, and a train to Amsterdam for the last night. That $3,128 is the number every other method has to match.

Next we'll build the same problem as a constraint satisfaction problem and see how different solvers compare."

## Delivery notes

- If you run long, cut the Setup section to one sentence and trim the data sources in section 3.
- If you run short, add a line in section 5 saying the optimal plan puts 7 of the 13 nights in Paris, because rule 6 forces Paris to be the longest stay.
- The ENHSP time of 1.1 s comes from the notebook's output, so re-run it before presenting if your machine is slower.
