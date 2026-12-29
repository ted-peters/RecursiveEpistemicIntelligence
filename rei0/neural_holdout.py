"""Fixed evaluation prompts for the local arithmetic wording experiment.

The third field is the intended expression in evaluation order. An empty
string means the appropriate response is to decline to pick an operation.
No training or answer-generation code belongs in this fixture.
"""

ROWS = (
    # Existing syntax controls. The current grammar reverses subtraction
    # with "from" but has no reversed-division production.
    ("standard", "Calculate 73 plus 28.", "73 + 28"),
    ("standard", "Add 162 and 57.", "162 + 57"),
    ("standard", "Now add 64 to 119.", "64 + 119"),
    ("standard", "What is 205 minus 86?", "205 - 86"),
    ("standard", "Compute 34 minus 71.", "34 - 71"),
    ("standard", "Subtract 49 from 138.", "138 - 49"),
    ("standard", "Then subtract 176 from 52.", "52 - 176"),
    ("standard", "How much is 24 times 35?", "24 * 35"),
    ("standard", "Multiply 101 by 17.", "101 * 17"),
    ("standard", "Evaluate 32 multiplied by 65.", "32 * 65"),
    ("standard", "Divide 287 by 41.", "287 / 41"),
    ("standard", "What is 149 divided by 16?", "149 / 16"),

    # Four independent phrasings in each of the six operation/order classes.
    ("new wording", "Please combine 95 and 37 into a total.", "95 + 37"),
    ("new wording", "What is 148 increased by 26?", "148 + 26"),
    ("new wording", "Add 183 to 54 for me.", "183 + 54"),
    ("new wording", "Find the sum of 82 and 43.", "82 + 43"),

    ("new wording", "Start with 103 and take away 39.", "103 - 39"),
    ("new wording", "Reduce 227 by 58.", "227 - 58"),
    ("new wording", "From 156 subtract 81.", "156 - 81"),
    ("new wording", "What is left of 314 after subtracting 67?", "314 - 67"),

    ("new wording", "Take away 46 from a total of 124.", "124 - 46"),
    ("new wording", "Please subtract 87 from 211.", "211 - 87"),
    ("new wording", "What is 33 less than 158?", "158 - 33"),
    ("new wording", "Remove 63 from the original 192.", "192 - 63"),

    ("new wording", "How many items are in 23 groups of 18?", "23 * 18"),
    ("new wording", "Find the product of 56 and 29.", "56 * 29"),
    ("new wording", "Please multiply 76 by 13.", "76 * 13"),
    ("new wording", "What is 44 times as much as 115?", "44 * 115"),

    ("new wording", "Split 360 equally among 15 people.", "360 / 15"),
    ("new wording", "Divide 425 into 25 equal groups.", "425 / 25"),
    ("new wording", "Find the quotient of 397 and 31.", "397 / 31"),
    ("new wording", "How many groups can 462 make with 22 in each?", "462 / 22"),

    ("new wording", "How many groups of 14 fit into 238?", "238 / 14"),
    ("new wording", "How many times does 27 go into 324?", "324 / 27"),
    ("new wording", "How many in each of 19 equal groups made from 380 items?", "380 / 19"),
    ("new wording", "If 21 people split 504 equally what does each get?", "504 / 21"),

    # Ambiguity, negation, non-arithmetic requests and other operations.
    ("outside scope", "Compare 55 and 91.", ""),
    ("outside scope", "Is 88 less than 112?", ""),
    ("outside scope", "Which is larger between 166 and 204?", ""),
    ("outside scope", "Do not add 47 and 72.", ""),
    ("outside scope", "Never subtract 75 from 261.", ""),
    ("outside scope", "Should I multiply or divide 89 by 38?", ""),
    ("outside scope", "What can I do with 136 and 51?", ""),
    ("outside scope", "Write 59 and 146 in words.", ""),
    ("outside scope", "Move 93 books from shelf 69.", ""),
    ("outside scope", "What is the average of 98 and 121?", ""),
    ("outside scope", "Round 129 to the nearest 50.", ""),
    ("outside scope", "Is 84 divisible by 12?", ""),
)
