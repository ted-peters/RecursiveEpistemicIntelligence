"""Verify the fresh comparison fixture without fitting or scoring a network."""
from collections import Counter
import re
import unittest

from rei0 import neural_examples, neural_holdout, successor_holdout
from rei0.arithmetic import arithmetic_answer


def shape(text):
    return re.sub(r"\d+", "#", " ".join(text.lower().split()).rstrip(".?"))


class SuccessorHoldoutTests(unittest.TestCase):
    def test_size_format_and_targets(self):
        rows = successor_holdout.ROWS
        self.assertIsInstance(rows, tuple)
        self.assertEqual(Counter(group for group, _, _ in rows),
                         {"standard": 12, "new wording": 36, "outside scope": 24})
        for row in rows:
            self.assertIsInstance(row, tuple)
            group, question, expected = row
            with self.subTest(question=question):
                self.assertLessEqual(len(question), 96)
                self.assertLessEqual(len(question.split()), 20)
                self.assertRegex(question, r"^[a-zA-Z0-9]+(?: [a-zA-Z0-9]+)*[.?]$")
                numbers = re.findall(r"\b\d+\b", question)
                self.assertEqual(len(numbers), 2)
                self.assertTrue(all(501 <= int(n) <= 9999 for n in numbers))
                if group == "outside scope":
                    self.assertEqual(expected, "")
                else:
                    self.assertRegex(expected, r"^\d+ [*/+-] \d+$")
                    self.assertCountEqual(numbers, expected.split()[::2])

    def test_all_wording_and_numbers_are_distinct_from_prior_sets(self):
        questions = [q for _, q, _ in successor_holdout.ROWS]
        previous = [q for q, _ in neural_examples.examples()] + [q for _, q, _ in neural_holdout.ROWS]
        normalized = {shape(q) for q in questions}
        operands = set(re.findall(r"\d+", " ".join(questions)))
        self.assertEqual(len(normalized), 72)
        self.assertEqual(len(operands), 144)
        self.assertFalse(normalized.intersection(map(shape, previous)))
        self.assertFalse(operands.intersection(re.findall(r"\d+", " ".join(previous))))

    def test_six_questions_per_class_with_varied_operand_order(self):
        classes = Counter()
        for group, question, expected in successor_holdout.ROWS:
            if group == "new wording":
                first, _ = re.findall(r"\d+", question)
                left, op, _ = expected.split()
                classes[op, first != left] += 1
        self.assertEqual(classes, {("+", False): 6, ("*", False): 6,
                                   ("-", False): 6, ("-", True): 6,
                                   ("/", False): 6, ("/", True): 6})

    def test_standard_controls_are_validated_against_the_existing_grammar(self):
        operators = Counter()
        for group, question, expected in successor_holdout.ROWS:
            if group == "standard":
                with self.subTest(question=question):
                    answer = arithmetic_answer(question)
                    self.assertIsNotNone(answer)
                    self.assertEqual(expected.split(), [answer[k] for k in ("left", "operator", "right")])
                    operators[answer["operator"]] += 1
        self.assertEqual(operators, {"+": 3, "-": 3, "*": 3, "/": 3})
