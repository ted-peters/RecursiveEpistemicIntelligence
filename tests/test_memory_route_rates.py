"""Exact route comparisons checked independently by enumerating individual trips."""
from itertools import permutations, product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_counts import Stock
from rei0.memory_distribution import Distribution
from rei0.memory_limits import Limits
from rei0.memory_rates import Rates
from rei0.memory_route_rates import Rate
from rei0.memory_route_search import solve
from rei0.memory_routes import Issue
from test_memory_routes_safety import SETUP, MOVE


EDGES = tuple(permutations(range(3), 2))
STOCKS = tuple(row for row in product(range(4), repeat=3) if sum(row) == 3)
KEYS = tuple(Stock(name + " box", "bolts") for name in ("red", "blue", "green"))
FEES = {(0, 1): (12, 1), (1, 2): (0, 6), (2, 0): (1, 17), (0, 2): (7, 0)}


def enumerate_trips(start, edges, capacity):
    """Retain even cyclic paths. Three items can need at most six movements:
    any path with more repeats a node for some item and can be improved.
    """
    layer = {(start, 0, 0, 0)}
    reachable = {state: set() for state in STOCKS}
    for step in range(7):
        following = set()
        for state, amount, price, seconds in layer:
            reachable[state].add((step, amount, price, seconds))
            for i, j in edges:
                cost, time = FEES.get((i, j), (2, 2))
                for n in range(1, min(state[i], capacity or 3, 6 - amount) + 1):
                    values = list(state)
                    values[i] -= n
                    values[j] += n
                    following.add((tuple(values), amount + n, price + cost + n, seconds + time + 2 * n))
        layer = following
    return reachable


def frontier(scores):
    best = []
    for score in sorted(scores):
        if not any(all(x <= y for x, y in zip(other, score)) for other in best):
            best.append(score)
    return best


class RouteRateTests(unittest.TestCase):
    def test_all_three_box_directed_graphs_and_three_item_distributions(self):
        for mask, capacity in product(range(64), (None, 1, 2)):
            closed = tuple(edge for i, edge in enumerate(EDGES) if mask & (1 << i))
            edges = set(EDGES) - set(closed)
            goal = Distribution(KEYS, blocked_routes=closed, capacity=capacity,
                                route_rates=tuple(Rate(*edge, *fee) for edge, fee in FEES.items()),
                                limits=Limits(Rates("cents", 2, 1), Rates("seconds", 2, 2)))
            for start in STOCKS:
                for target, scores in enumerate_trips(start, edges, capacity).items():
                    results = solve(goal, start, target, target)
                    if not scores:
                        self.assertIsInstance(results, Issue)
                        self.assertEqual(results.reason, "disconnected")
                        continue
                    actual = []
                    for after, moves in results:
                        stock = list(start)
                        amount = price = seconds = 0
                        for i, j, n in moves:
                            self.assertIn((i, j), edges)
                            self.assertTrue(0 < n <= min(stock[i], capacity or 3))
                            stock[i] -= n
                            stock[j] += n
                            cost, time = FEES.get((i, j), (2, 2))
                            amount += n
                            price += cost + n
                            seconds += time + 2 * n
                        self.assertEqual(tuple(stock), after)
                        self.assertEqual(after, target)
                        actual.append((len(moves), amount, price, seconds))
                    self.assertEqual(actual, frontier(scores), (mask, capacity, start, target))

    def test_inline_quote_and_a_split_delivery_that_is_the_only_fit(self):
        reader = Memory()
        question = SETUP + " " + MOVE[:-1] + " if the route from red to blue costs $8 and takes 1 minute per trip?"
        self.assertIn("default cost and time", reader.apply(question, 1)[0])
        answer, audit = reader.apply("$1 per transfer and $0 per item, 2 minutes per transfer and 0 seconds per item.", 3)
        self.assertIn("saves $6.00 compared with route 1.", answer)
        self.assertEqual(audit["goal"]["request_turn"], 1)
        reader.apply("Set capacity to 3 items per trip.", 5)
        answer, audit = reader.apply("Check a budget of $10 and a deadline of 5 minutes.", 7)
        self.assertIn("Only this route meets your limits.", answer)
        goal = audit["goal"]
        self.assertEqual((goal["preference"], goal["amount"]), ("route_2", 9))
        self.assertEqual(goal["limits"]["cost"]["totals"], [1600, 1000, 400])
        self.assertEqual(goal["limits"]["time"]["totals"], [120, 300, 480])
        self.assertEqual(goal["limits"]["fits"], [False, True, False])
        self.assertEqual(goal["leg_totals"], [dict(cost=800, time=60)] + [dict(cost=100, time=120)] * 2)

    def test_two_way_rates_can_be_amended_or_removed_in_one_direction(self):
        reader = Memory()
        reader.apply(SETUP + " " + MOVE, 1)
        reader.apply("The route between red and blue costs $8 per trip.", 3)
        _, result = reader.apply("$1 per trip and $0 per item.", 5)
        self.assertEqual([r["cost"] for r in result["goal"]["route_rates"]], [800, 800])
        _, revised = reader.apply("The route from red to blue costs $0 per trip.", 7)
        self.assertEqual([r["cost"] for r in revised["goal"]["route_rates"]], [0, 800])
        _, result = reader.apply("Clear the rates from blue to red.", 9)
        self.assertEqual(result["goal"]["route_rates"], [dict(source="red box", destination="blue box",
                                                               cost=0, time=None)])
        _, cleared = reader.apply("Clear the rates between red and blue.", 11)
        self.assertNotIn("route_rates", cleared["goal"])

    def test_largest_comparison_still_fits_the_chat_message_bound(self):
        reader = Memory()
        reader.apply((SETUP + " " + MOVE).replace("6", "11"), 1)
        reader.apply("Set capacity to 1 item per trip.", 3)
        reader.apply("The route from red to blue costs $999999 and takes 1 second per trip.", 5)
        reader.apply("$1 per trip and $0 per item, 99999 minutes per trip and 0 seconds per item.", 7)
        for i, text in enumerate(("Compare all plans.", "Check a budget of $0 and a deadline of 0 seconds.",
                                  "Use the limits for route 12.")):
            answer, audit = reader.apply(text, 9 + 2 * i)
            self.assertLessEqual(len(answer), 3000)
            self.assertIn("Route 12", answer)
            self.assertEqual(len(audit["goal"]["options"]), 12)
        self.assertEqual(audit["goal"]["preference"], "route_12")
        self.assertEqual(len(audit["goal"]["transfers"]), 22)
