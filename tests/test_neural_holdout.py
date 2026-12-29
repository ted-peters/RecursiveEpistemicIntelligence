"""Guard the labels and boundaries of the independent evaluation fixture."""
from collections import Counter
import re
import unittest

from rei0.arithmetic import arithmetic_answer
from rei0.neural_holdout import ROWS


class NeuralHoldoutTests(unittest.TestCase):
    def test_fixed_groups_have_distinct_wording_and_unseen_operands(self):
        self.assertIsInstance(ROWS, tuple)
        self.assertEqual(Counter(group for group, _, _ in ROWS),
                         {"standard": 12, "new wording": 24, "outside scope": 12})
        numbers, shapes = [], set()
        for row in ROWS:
            self.assertIsInstance(row, tuple)
            group, prompt, expression = row
            with self.subTest(prompt=prompt):
                self.assertLessEqual(len(prompt), 96)
                self.assertRegex(prompt, r"^[A-Za-z0-9]+(?: [A-Za-z0-9]+)*[.?]$")
                operands = re.findall(r"\b[0-9]+\b", prompt)
                self.assertEqual(len(operands), 2)
                self.assertTrue(all(11 <= int(n) <= 9999 for n in operands))
                numbers.extend(operands)
                shapes.add(re.sub(r"[0-9]+", "#", prompt[:-1].lower()))
                if group == "outside scope":
                    self.assertEqual(expression, "")
                else:
                    self.assertRegex(expression, r"^[0-9]+ [*/+-] [0-9]+$")
                    self.assertCountEqual(expression.split()[::2], operands)
        self.assertEqual(len(set(numbers)), 96)
        self.assertEqual(len(shapes), 48)

    def test_new_phrasings_cover_each_operation_and_direction_equally(self):
        classes = Counter()
        for group, prompt, expression in ROWS:
            if group == "new wording":
                left, op, _ = expression.split()
                reverse = re.search(r"[0-9]+", prompt)[0] != left
                classes[op, reverse] += 1
        self.assertEqual(classes, {("+", False): 4, ("*", False): 4,
                                   ("-", False): 4, ("-", True): 4,
                                   ("/", False): 4, ("/", True): 4})

    def test_standard_controls_match_existing_rule_interpretations(self):
        for group, prompt, expression in ROWS:
            if group == "standard":
                with self.subTest(prompt=prompt):
                    result = arithmetic_answer(prompt)
                    self.assertIsNotNone(result)
                    self.assertEqual([result[k] for k in ("left", "operator", "right")], expression.split())


if __name__ == "__main__":
    unittest.main()
