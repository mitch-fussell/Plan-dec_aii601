Scenario: European Vacation

The trip is 14 days, numbered 1 to 14.

How days are counted: day k is spent in the city where you sleep at the end of it (night k).
A travel day counts for the city you arrive in. Days 1-13 each end with a night in a hotel;
day 14 is the flight home from Amsterdam, with no hotel, and does not count toward any city.
The planning model (PDDL, CSP) tracks the 13 nights directly; "day k" and "night k" are the same thing.

Constraints (plain words):
1. 14 days in total: arrive on day 1, fly home on day 14 (13 hotel nights)
2. Land in Dublin on day 1, so day 1 is in Dublin
3. Fly out of Amsterdam on day 14, so day 13 is in Amsterdam
4. Visit each place once, no repeats: Dublin, Amsterdam, Prague, Rome, Paris. Each city's days are one unbroken block.
5. Max budget for travel (flights, trains, buses) and lodging: $3,500 total for both travelers
6. Spend the most days in Paris (more than any other city)
7. Spend at most 1 day in Dublin (with rule 2, that means exactly day 1)
8. Must be in Rome on days 9 and 10
