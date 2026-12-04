"""Write a travel-planning PDDL problem file, built from the CSVs in data/.

With no options it rebuilds the real trip (13 nights, 5 cities, Rome on nights
9-10, $3,500 budget), with the same facts as pddl/travel_plan_problem.pddl.
The options make bigger or harder versions for the experiments:

    python make_instance.py -o real.pddl                       # the real trip
    python make_instance.py --nights 20 -o n20.pddl            # longer trip
    python make_instance.py --extra-cities 3 -o c8.pddl        # 8 cities
    python make_instance.py --budget none -o nobudget.pddl     # no budget goal
    python make_instance.py --no-rome -o free.pddl             # drop the Rome nights rule
    python make_instance.py --drop-routes 0.3 --seed 1 -o sparse.pddl
    python make_instance.py --price-noise 0.2 --seed 4 -o prices.pddl

The trip rules stay the same in every file: start in Dublin with exactly one
night there, end in Amsterdam on the last night, every city at least one
night, Paris more nights than any other city, and each city in one unbroken
block (the domain's `visited` precondition stops you going back).

Extra cities are made up ("synth1", "synth2", ...). Their prices are drawn at
random, with --seed, from the range of the real prices for the same kind of
leg, so they look realistic, but they are not real data.
"""

import argparse
import csv
import random
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
START, END, MOST, FIXED = "dublin", "amsterdam", "paris", "rome"
MODES = ["plane", "train", "bus"]
CSV_MODE = {"flight": "plane", "train": "train", "bus": "bus"}


def load_real_data():
    # lodging: city -> price per room per night. fares: (from, to, mode) -> fare per person.
    # The CSVs list each pair once; fares are the same both ways, except that nothing
    # goes back to Dublin (the start) or out of Amsterdam (the end).
    with open(DATA_DIR / "hotels_june.csv") as f:
        lodging = {row["city"].lower(): int(row["price_per_night_usd_room"])
                   for row in csv.DictReader(f)}
    fares = {}
    with open(DATA_DIR / "fares.csv") as f:
        for row in csv.DictReader(f):
            a, b = row["from"].lower(), row["to"].lower()
            m, price = CSV_MODE[row["mode"]], int(row["fare_usd_pp"])
            fares[a, b, m] = price
            if a != START and b != END:
                fares[b, a, m] = price
    return lodging, fares


def add_synthetic_cities(lodging, fares, count, rng):
    # Each new city gets a room price and a fare for every mode on every leg
    # (from Dublin, to and from the other middle cities, and into Amsterdam),
    # drawn from the real prices for that kind of leg and mode.
    def price_range(prices):
        return min(prices), max(prices)

    room = price_range(lodging.values())
    from_start = {m: price_range([p for (a, b, mm), p in fares.items() if a == START and mm == m])
                  for m in MODES}
    other = {m: price_range([p for (a, b, mm), p in fares.items() if a != START and mm == m])
             for m in MODES}

    new = [f"synth{i}" for i in range(1, count + 1)]
    for city in new:
        lodging[city] = rng.randint(*room)
    for city in new:
        middle = [c for c in lodging if c not in (START, END, city)]
        for m in MODES:
            fares[START, city, m] = rng.randint(*from_start[m])
            fares[city, END, m] = rng.randint(*other[m])
            for c in middle:
                if (city, c, m) not in fares:          # set each pair once, same both ways
                    price = rng.randint(*other[m])
                    fares[city, c, m] = fares[c, city, m] = price
    return new


def drop_routes(fares, fraction, rng):
    # Remove each route (a city pair and mode, both directions together) with
    # probability `fraction`. The problem may become impossible; that's allowed.
    for key in sorted({tuple(sorted((a, b))) + (m,) for a, b, m in fares}):
        if rng.random() < fraction:
            a, b, m = key
            fares.pop((a, b, m), None)
            fares.pop((b, a, m), None)


def perturb_prices(lodging, fares, noise, rng):
    # Multiply every price by a random factor in [1 - noise, 1 + noise]
    # (the same factor in both directions of a route).
    for city in lodging:
        lodging[city] = round(lodging[city] * rng.uniform(1 - noise, 1 + noise))
    done = {}
    for a, b, m in sorted(fares):
        key = tuple(sorted((a, b))) + (m,)
        if key not in done:
            done[key] = rng.uniform(1 - noise, 1 + noise)
        fares[a, b, m] = round(fares[a, b, m] * done[key])


def make_problem(nights=13, extra_cities=0, budget=3500, rome_nights=(9, 10),
                 drop=0.0, price_noise=0.0, seed=0, name="travel-problem"):
    """Return the text of a PDDL problem file. budget=None leaves out the budget goal."""
    if any(not 1 < k < nights for k in rome_nights):
        raise ValueError(f"Rome nights {rome_nights} must fall between night 2 and night {nights - 1}")
    rng = random.Random(seed)
    lodging, fares = load_real_data()
    synth = add_synthetic_cities(lodging, fares, extra_cities, rng)
    if drop:
        drop_routes(fares, drop, rng)
    if price_noise:
        perturb_prices(lodging, fares, price_noise, rng)

    cities = list(lodging)                 # CSV order first, then synth1, synth2, ...
    night_names = [f"n{i}" for i in range(nights + 1)]
    others = [c for c in cities if c != START]

    settings = (f"{nights} nights, {len(cities)} cities, budget "
                f"{'none' if budget is None else '$' + format(budget, ',')}, Rome nights "
                f"{list(rome_nights) or 'none'}, drop_routes={drop}, price_noise={price_noise}, "
                f"seed={seed}")
    out = [f"; Generated by experiments/make_instance.py: {settings}"]
    if synth:
        out.append(f"; {', '.join(synth)} are made-up cities with random prices, not real data.")
    out += ["; Fares are per person (the travel action adds 2 x fare); lodging is per room per night.",
            "", f"(define (problem {name})", "  (:domain travel)", "",
            "  (:objects",
            "    travelers - traveler",
            f"    {' '.join(cities)} - city",
            f"    {' '.join(MODES)} - mode",
            f"    {' '.join(night_names)} - night",
            "  )", "", "  (:init",
            f"    (at travelers {START})", f"    (visited {START})", "    (current-night n0)", ""]
    out += [f"    (next {a} {b})" for a, b in zip(night_names, night_names[1:])]
    out += [""] + [f"    (= (nights-in {c}) 0)" for c in cities]
    out += [""] + [f"    (= (lodging-cost {c}) {lodging[c]})" for c in cities]
    out += [""]
    for (a, b, m), price in fares.items():            # CSV order, so the file is easy to compare
        out.append(f"    (route {a} {b} {m}) (= (fare {a} {b} {m}) {price})")
    out += ["", "    (= (total-cost) 0)", "  )", "", "  (:goal (and",
            f"    (current-night n{nights})", f"    (at travelers {END})"]
    out += [f"    (visited {c})" for c in others]
    out += [f"    (>= (nights-in {c}) 1)" for c in others]
    out += [f"    (= (nights-in {START}) 1)"]
    out += [f"    (> (nights-in {MOST}) (nights-in {c}))" for c in cities if c != MOST]
    out += [f"    (stayed {FIXED} n{k})" for k in rome_nights]
    if budget is not None:
        out.append(f"    (<= (total-cost) {budget})")
    out += ["  ))", "", "  (:metric minimize (total-cost))", ")", ""]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--output", required=True, help="PDDL problem file to write")
    parser.add_argument("--nights", type=int, default=13)
    parser.add_argument("--extra-cities", type=int, default=0, help="made-up cities to add")
    parser.add_argument("--budget", default="3500", help="dollars, or 'none' for no budget goal")
    parser.add_argument("--no-rome", action="store_true", help="drop the Rome nights 9-10 rule")
    parser.add_argument("--drop-routes", type=float, default=0.0,
                        help="fraction of routes to remove at random (0-1)")
    parser.add_argument("--price-noise", type=float, default=0.0,
                        help="scale every price by a random factor in 1 +/- this (e.g. 0.2)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    budget = None if args.budget.lower() == "none" else int(args.budget)
    text = make_problem(args.nights, args.extra_cities, budget,
                        () if args.no_rome else (9, 10), args.drop_routes, args.price_noise,
                        args.seed)
    Path(args.output).write_text(text)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
