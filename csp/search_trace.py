# Shared search log for the branch-and-bound searches (run_backtracking_bnb.py and
# run_forwardchecking_bnb.py), so they can be compared with CP-SAT's
# log_search_progress output in run_cp-sat.py.
#
# What it records:
#   - every complete plan found, printed as it is found (like InterimPlanPrinter)
#   - which constraint rejected each value (shows which constraints do the work)
#   - backtracks, forward-checking prunes / wipe-outs, branch-and-bound cuts
#   - optionally (verbose=True) every single decision, indented by depth

import time
from collections import Counter

from csp_model import night_vars, mode_vars


class SearchTrace:
    def __init__(self, name, verbose=False, max_verbose_lines=300):
        self.name = name
        self.verbose = verbose                  # print every decision (long!)
        self.max_verbose_lines = max_verbose_lines
        self.verbose_lines = 0
        self.start = time.time()
        self.end = None

        self.nodes = 0                          # values tried (same as the runners' `nodes`)
        self.plans = 0                          # complete plans found
        self.best_cost = None
        self.backtracks = 0                     # times a choice was undone
        self.max_depth = 0
        self.rejected = Counter()               # constraint name -> values it rejected
        self.pruned = Counter()                 # constraint name -> values forward checking removed
        self.wipeouts = 0                       # forward checking left a variable with no values
        self.bound_cuts = 0                     # branch and bound skipped a branch on cost
        self.events = []                        # one dict per plan found (used by compare_searches.py)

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


def first_broken(constraints, assignment):
    # Same check as all(constraint(assignment) ...), but returns the first
    # constraint that fails (or None) so the trace can say which one it was
    return next((c for c in constraints if not c(assignment)), None)
