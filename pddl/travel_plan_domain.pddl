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
