"""Check group arithmetic against exhaustive assignments of individual people."""
import unittest
from itertools import combinations_with_replacement, product

from rei0.group_knowledge import Bounds, Test as CountTest


def intervals(size):
    return combinations_with_replacement(range(size + 1), 2)


def questions(size):
    yield CountTest("all"), all
    yield CountTest("any"), any
    yield CountTest("none"), lambda people: not any(people)
    yield CountTest("majority"), lambda people: people.count(True) > people.count(False)
    for n in range(size + 2):
        yield CountTest("all but", n), lambda people, n=n: people.count(False) == n
        yield CountTest("exactly", n), lambda people, n=n: sum(people) == n
        yield CountTest("at least", n), lambda people, n=n: sum(people) >= n
        yield CountTest("at most", n), lambda people, n=n: sum(people) <= n
        yield CountTest("more than", n), lambda people, n=n: sum(people) > n
        yield CountTest("fewer than", n), lambda people, n=n: sum(people) < n


class GroupBoundsTests(unittest.TestCase):
    def test_questions_and_decisions(self):
        for size in range(6):
            assignments = list(product((False, True), repeat=size))
            for question, holds in questions(size):
                with self.subTest(size=size, question=question):
                    counts = {sum(p) for p in assignments if holds(p)}
                    lo, hi = question.interval(size)
                    self.assertEqual({n for n in range(size + 1) if lo <= n <= hi}, counts)
                    if counts:
                        self.assertEqual(question.bounds(size), Bounds(size, min(counts), max(counts)))
                    else:
                        self.assertRaises(ValueError, question.bounds, size)

                    for low, high in intervals(size):
                        answers = [holds(p) for p in assignments if low <= sum(p) <= high]
                        expected = "YES" if all(answers) else "UNKNOWN" if any(answers) else "NO"
                        bounds = Bounds(size, low, high)
                        self.assertEqual(bounds.decide(question), expected, bounds)

    def test_subset_and_complement(self):
        for size in range(5):
            for known in product((True, False, None), repeat=size):
                choices = [(True, False) if p is None else (p,) for p in known]
                assignments = list(product(*choices))
                # Every subset can be put first by permuting the people.
                for k in range(size + 1):
                    inside, outside = known[:k], known[k:]
                    evidence = dict(inside_yes=inside.count(True), inside_no=inside.count(False),
                                    outside_yes=outside.count(True), outside_no=outside.count(False))
                    for low, high in intervals(size):
                        bounds = Bounds(size, low, high)
                        with self.subTest(bounds=bounds, known=known, subset=k):
                            possible = [p[:k] for p in assignments if low <= sum(p) <= high]
                            if not possible:
                                self.assertRaises(ValueError, bounds.subset, k, **evidence)
                                continue
                            projected = bounds.subset(k, **evidence)
                            yes = [p.count(True) for p in possible]
                            no = [p.count(False) for p in possible]
                            self.assertEqual(projected, Bounds(k, min(yes), max(yes)))
                            self.assertEqual(projected.complement(), Bounds(k, min(no), max(no)))

    def test_invalid_counts_and_partitions(self):
        for low, high in [(-1, 1), (2, 1), (1, 3)]:
            self.assertRaises(ValueError, Bounds, 2, low, high)
        bounds = Bounds(2, 0, 2)
        for size in (-1, 3):
            self.assertRaises(ValueError, bounds.subset, size)
        for field in ("inside_yes", "inside_no", "outside_yes", "outside_no"):
            self.assertRaises(ValueError, bounds.subset, 1, **{field: -1})
        self.assertRaises(ValueError, bounds.subset, 1, inside_yes=1, inside_no=1)
        self.assertRaises(ValueError, bounds.subset, 1, outside_yes=1, outside_no=1)
