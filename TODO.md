# Final project to-do list

2026-11-15 

**Status as of 2026-11-30:** The data and PDDL are done, and ENHSP (Baseline) solves the real trip optimally for $3,128. The shared CSP model (`csp/csp_model.py`) is done. All three CSP algorithms now work: backtracking and forward checking (both with branch and bound, to find the cheapest plan) and CP-SAT (`csp/run_cp-sat.py`). All cheapest-plan solvers find the same $3,128 plan as ENHSP and prove it optimal. `csp/compare_searches.py` runs the three cheapest-plan searches plus ENHSP and writes `csp/search_comparison.md` (nodes, backtracks, pruning per constraint, path to the optimum). Still to do: writing each plan as a PDDL plan file for VAL, and recording code sources in `AI_usage.md`. Then the Week 3 experiments and writing. The toy problem can wait until after that. The experiment generator and harness (`experiments/`) are built and a quick run works; the full run is still to do. The CP-SAT, search trace, and comparison work isn't committed yet.

The presentation is due **2026-12-03** and the tutorial plus code zip is due by end of day **2026-12-04**, with no late days. This plan finishes the build by Thanksgiving week so the last week goes to results and writing.

## Week 1 (Nov 15–21): pin down the problem, collect data, write the PDDL

- [x] Agree with Mitchell on who owns what (suggestion: one person on data + PDDL, the other on the CSP translator, then swap to review)
- [x] Write down the modeling assumptions in one place: nights 1–13, Rome nights 9–10, Dublin 1 night, budget $3,500, costs for both of you, June average prices booked in November
- [x] Pick the transport modes to include (e.g. flight, train, bus)
- [x] Collect lodging cost per night for each city and save it as a CSV with a source column
- [x] Collect fares for each city pair and mode and save them as a CSV with sources
- [x] Start an AI-use log now (tool, what for, how you checked it), since the tutorial requires an AI Usage section
- [x] Install Python tools: `ortools`, `unified-planning`, plus VAL and ENHSP (or Fast Downward)
  - Note (2026-11-28): `unified-planning`, `up-enhsp`, Java, and `ortools` 9.15 are installed and listed in `requirements.txt`. VAL is built in `~/tools/VAL` and on the PATH as `Validate`: `Validate pddl/travel_plan_domain.pddl pddl/travel_plan_problem.pddl plan.txt`
- [x] Write the PDDL domain: cities, days, modes; `stay` and `travel` actions; numeric fluents for prices, nights per city, and total cost (`travel_plan_domain.pddl`, `travel_plan_problem.pddl`)
- [x] Write a small script that turns the CSVs into the PDDL problem file (`experiments/make_instance.py`; with no options it rebuilds the real trip, checked to give the same facts and goals as the hand-written `pddl/travel_plan_problem.pddl`)
- [ ] Sanity-check the PDDL by running a planner on a 3-city, 5-night version (the full problem already solves; see Baseline)
- [ ] Read Russell & Norvig ch. 6 (CSPs) and skim CPlan and GP-CSP

## Week 2 (Nov 22–28): build and check the CSP solver

Thanksgiving is Nov 26, so aim to finish the core build by Wednesday.

- [x] Parse the PDDL problem with unified-planning's `PDDLReader` (`csp/csp_model.py` reads cities, modes, nights, prices, and routes from `pddl/`)
- [x] Define one shared CSP model (variables, domains, trip rules, cost data) that all three algorithms use, so the comparison is fair (`csp/csp_model.py`: 13 night and 12 mode variables, 11 constraints, `cal_cost`)
- [x] Decide on one goal for all three: cheapest plan, or first valid plan (decided: cheapest plan. Each algorithm first had a first-plan file and a cheapest-plan `_bnb` file; the first-plan files were removed on 2026-11-30)
- [ ] Decode a solver's answer into a PDDL plan, one action per day (shared by all three algorithms) (for now the scripts only print the plan; the two plans checked so far were converted by hand)

### Three CSP algorithms

- [x] **Algorithm 1: Backtracking** (`csp/run_backtracking_bnb.py`, cheapest plan with branch and bound; adapted from code found online)
  - [x] Make the changes from the review list (constraints, variables, domains, modes and fares, data loading, cheapest plan vs. first plan, entry point); plan output still to do (see the decoder item above)
  - [ ] Record where the original code came from, in the file and in `AI_usage.md` (it's in the file; not in `AI_usage.md` yet). Also log any AI help on `run_cp-sat.py`, `search_trace.py`, and `compare_searches.py`
  - [x] Count search nodes (assignments tried) as well as solve time
- [x] **Algorithm 2: Forward checking** (`csp/run_forwardchecking_bnb.py`): the backtracking code plus pruning of the variables not yet assigned after each choice
  - [x] Reuse the backtracking code so the pruning step is the only difference (checked before the first-plan versions were removed: with pruning turned off, it tried the same 5,091 values as backtracking)
  - [x] Count search nodes the same way as backtracking
- [x] **Algorithm 3: CP-SAT** (OR-Tools) (`csp/run_cp-sat.py`, single worker for a fairer comparison)
  - [x] Build the CP-SAT model: city, mode, and fare variables per night, plus your trip rules (city and mode integer variables per night, one-hot `in_city` booleans, a table constraint for legal legs and their fares, and "start" booleans for unbroken blocks)
  - [x] Minimize total cost (proves $3,128 optimal; the decoded plan also passes every constraint function in `csp_model.py`)
- [x] Shared search trace (`csp/search_trace.py`) for the two branch-and-bound runners: plans found, backtracks, branch-and-bound cuts, forward-checking wipe-outs, and values rejected or pruned by each constraint
- [x] Side-by-side comparison of the three cheapest-plan searches (`csp/compare_searches.py` writes `csp/search_comparison.md`)
- [ ] Validate every algorithm's plan with VAL against `pddl/` (it should cost $3,128 if optimal) (done by hand so far: the $3,128 plan and the $3,488 first plan from the removed first-plan scripts both pass VAL, and CP-SAT returns the same $3,128 plan; needs the decoder to automate it)
- [ ] Hand-solve the 3-city toy version and confirm all three algorithms get the same answer
- [ ] Solve the real trip with each algorithm and record the itinerary, total cost, solve time, and search nodes (all three done; times vary a little from run to run). Results as of 2026-11-30:

  | File | Goal | Nodes | Time | Cost |
  |---|---|---|---|---|
  | `run_backtracking_bnb.py` | Cheapest | 15,576 | 0.15s | $3,128 |
  | `run_forwardchecking_bnb.py` | Cheapest | 1,467 | 0.38s | $3,128 |
  | `run_cp-sat.py` | Cheapest | 819 branches | 0.08s | $3,128 |

  CP-SAT counts branches, not values tried, so its count is only roughly comparable with the others (see `search_comparison.md`).

  - Cheapest plan ($3,128, same as ENHSP): Dublin 1 night, Paris 7, Rome 2, Prague 2, Amsterdam 1; plane, train, plane, train
- [x] Baseline: a PDDL planner (ENHSP) on the same PDDL files (`pddl/run_enhsp.py`; enhsp-opt solved it optimally in 4.5s on 2026-11-28 with a cost of $3,128, which matches the brute-force check in `data/README.md`)
- [ ] Stretch: the generic encoding (one 0/1 variable per ground action per night) to compare with the compact model
- [ ] Start drafting the tutorial's Related Work (5+ published papers) and Technique sections while the details are fresh (for forward checking, cite Haralick & Elliott 1980 after checking the details)

## Week 3 (Nov 29–Dec 3): experiments, figures, presentation

- [ ] Define the metric as an equation for the tutorial (e.g. total cost, gap to the CSP optimum, solve time, constraints satisfied)
- [x] Compare backtracking, forward checking, CP-SAT, and the PDDL planner on the real trip (`csp/compare_searches.py` runs all four and writes `csp/search_comparison.md`)
- [ ] Scaling runs: more cities, longer trips, looser date rules (expect backtracking to slow down first). Harness built: `cd experiments && python run_experiments.py` (axes: nights, cities, budget, no_rome, routes, prices; results in `experiments/results/`). A quick run (`--quick --timeout 20`) worked; still to do: the full run
  - Quick run findings: CP-SAT solved everything in under 0.2s. At 8 cities, backtracking, forward checking and ENHSP all ran out of time (20s) while CP-SAT took 0.15s. Forward checking is slower than plain backtracking on longer trips (10.9s vs 1.6s at 25 nights). All solvers proved "no plan" once the budget was below $3,128
- [ ] Price scenarios: vary prices by plus or minus 20% and re-solve several times (the `prices` axis of `run_experiments.py`: 10 seeds, real $3,500 budget)
- [ ] Make the figures: cost by method, solve time vs. problem size, the final itinerary as a timeline
- [ ] Write down when the approach works and when it breaks (e.g. where the PDDL planner fails or the CSP slows down)
- [ ] Build the slides: 2 min motivation, 2 min technique (with one equation or pseudocode), 6 min results
- [ ] Rehearse together to 10 minutes
- [ ] Present in class on Dec 3, or upload the recorded video to Canvas by Dec 3

## Dec 3–4: finish and submit the tutorial

No late days, and one minute late costs 20%, so plan to submit the night of Dec 3.

- [ ] Introduction and motivation: why planning this trip is hard and who would use the tutorial (10%)
- [ ] Related work with at least 5 published papers, verified titles and years (10%)
- [ ] Technique, problem formulation, and metric equation: teach CSPs and the PDDL-to-CSP encoding using your trip, and say how it differs from class (15%)
- [ ] Approach, implementation, results, and analysis: how to run your code, install links, figures, what you built vs. what came from libraries or AI, and how you checked correctness (40%)
- [ ] Future work: a few sentences
- [ ] AI Usage section, written from your log
- [ ] Clarity pass: cut anything not needed, check every figure has a caption (10%)
- [ ] Clean the code, add a short README, zip it
- [ ] Export to PDF or HTML and check it opens
- [ ] Submit tutorial and code zip on Canvas
