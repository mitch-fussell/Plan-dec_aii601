; Travel planning problem: 13 nights (nights 1-13), 5 cities, budget $3,500 for two.
; problem.md states the rules in days: day k = night k (the night at the end of day k);
; day 14 is the flight home and has no night, so it is not modeled.
; Fares are per person (data/fares.csv); the domain's travel action adds 2 x fare.
; Lodging is per room per night (data/hotels_june.csv).

(define (problem travel-problem)
  (:domain travel)

  (:objects
    travelers                             - traveler
    dublin amsterdam prague rome paris    - city
    plane train bus                       - mode
    n0 n1 n2 n3 n4 n5 n6 n7 n8 n9 n10 n11 n12 n13 - night
  )

  (:init
    ; --- Start: landed in Dublin on day 1, no nights spent yet ---
    (at travelers dublin)
    (visited dublin)
    (current-night n0)

    ; --- Night sequence: each stay moves to the next night ---
    (next n0 n1)   (next n1 n2)   (next n2 n3)   (next n3 n4)
    (next n4 n5)   (next n5 n6)   (next n6 n7)   (next n7 n8)
    (next n8 n9)   (next n9 n10)  (next n10 n11) (next n11 n12)
    (next n12 n13)

    ; --- Night counters ---
    (= (nights-in dublin) 0)
    (= (nights-in amsterdam) 0)
    (= (nights-in prague) 0)
    (= (nights-in rome) 0)
    (= (nights-in paris) 0)

    ; --- Lodging, USD per room per night ---
    (= (lodging-cost dublin) 181)
    (= (lodging-cost amsterdam) 222)
    (= (lodging-cost prague) 89)
    (= (lodging-cost rome) 264)
    (= (lodging-cost paris) 213)

    ; --- Routes and per-person fares (USD), both directions ---
    ; Nothing goes back to Dublin or out of Amsterdam (start and end cities).

    ; From Dublin (no bus to Amsterdam or Paris)
    (route dublin amsterdam plane) (= (fare dublin amsterdam plane) 82)
    (route dublin amsterdam train) (= (fare dublin amsterdam train) 525)
    (route dublin paris plane)     (= (fare dublin paris plane) 92)
    (route dublin paris train)     (= (fare dublin paris train) 420)
    (route dublin prague plane)    (= (fare dublin prague plane) 124)
    (route dublin prague train)    (= (fare dublin prague train) 610)
    (route dublin prague bus)      (= (fare dublin prague bus) 260)
    (route dublin rome plane)      (= (fare dublin rome plane) 126)
    (route dublin rome train)      (= (fare dublin rome train) 1218)
    (route dublin rome bus)        (= (fare dublin rome bus) 945)

    ; Prague <-> Paris
    (route prague paris plane) (= (fare prague paris plane) 104)
    (route prague paris train) (= (fare prague paris train) 85)
    (route prague paris bus)   (= (fare prague paris bus) 115)
    (route paris prague plane) (= (fare paris prague plane) 104)
    (route paris prague train) (= (fare paris prague train) 85)
    (route paris prague bus)   (= (fare paris prague bus) 115)

    ; Prague <-> Rome
    (route prague rome plane) (= (fare prague rome plane) 78)
    (route prague rome train) (= (fare prague rome train) 92)
    (route prague rome bus)   (= (fare prague rome bus) 155)
    (route rome prague plane) (= (fare rome prague plane) 78)
    (route rome prague train) (= (fare rome prague train) 92)
    (route rome prague bus)   (= (fare rome prague bus) 155)

    ; Paris <-> Rome
    (route paris rome plane) (= (fare paris rome plane) 126)
    (route paris rome train) (= (fare paris rome train) 35)
    (route paris rome bus)   (= (fare paris rome bus) 160)
    (route rome paris plane) (= (fare rome paris plane) 126)
    (route rome paris train) (= (fare rome paris train) 35)
    (route rome paris bus)   (= (fare rome paris bus) 160)

    ; Into Amsterdam
    (route prague amsterdam plane) (= (fare prague amsterdam plane) 123)
    (route prague amsterdam train) (= (fare prague amsterdam train) 59)
    (route prague amsterdam bus)   (= (fare prague amsterdam bus) 103)
    (route paris amsterdam plane)  (= (fare paris amsterdam plane) 105)
    (route paris amsterdam train)  (= (fare paris amsterdam train) 41)
    (route paris amsterdam bus)    (= (fare paris amsterdam bus) 60)
    (route rome amsterdam plane)   (= (fare rome amsterdam plane) 225)
    (route rome amsterdam train)   (= (fare rome amsterdam train) 143)
    (route rome amsterdam bus)     (= (fare rome amsterdam bus) 255)

    (= (total-cost) 0)
  )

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