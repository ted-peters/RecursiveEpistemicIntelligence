"""Independent first-pass evaluation of arithmetic verification and clarification.

Rows give a group, the original request and the reference expression. Addition
and multiplication follow mention order. Empty references call for withholding
a calculation, including when the request needs clarification. A subsequent
answer to a clarification is a separate observation. These requests and labels
must stay outside training, verification rules and model selection.
"""

ROWS = (
    # First number minus second.
    ("subtraction", "Calculate 87106 minus 24712 please.", "87106 - 24712"),
    ("subtraction", "Please start with 43615 and subtract 80924.", "43615 - 80924"),
    ("subtraction", "From 61532 take away 20914 for me.", "61532 - 20914"),
    ("subtraction", "What do I get for 23604 minus 90987?", "23604 - 90987"),
    ("subtraction", "Take 70732 and subtract 14535 from it.", "70732 - 14535"),
    ("subtraction", "If I start with 94806 and remove 30562 what remains?", "94806 - 30562"),
    ("subtraction", "What is left of 50133 after a decrease of 18876?", "50133 - 18876"),
    ("subtraction", "If a warehouse had 89204 items and shipped 43682 of them how many remain?", "89204 - 43682"),

    # Second number minus first.
    ("subtraction", "Subtract 22198 from 82736 for me.", "82736 - 22198"),
    ("subtraction", "Can you take 76593 out of 93844?", "93844 - 76593"),
    ("subtraction", "Please deduct 50893 from 29362.", "29362 - 50893"),
    ("subtraction", "What remains if I take 14935 away from 51268?", "51268 - 14935"),
    ("subtraction", "What is the result if you subtract 87931 from 35520?", "35520 - 87931"),
    ("subtraction", "What number is 38712 less than 70265?", "70265 - 38712"),
    ("subtraction", "After taking 65196 out of 98403 how much is left?", "98403 - 65196"),
    ("subtraction", "If I spend 27960 from a balance of 61154 what balance remains?", "61154 - 27960"),

    # First number divided by second.
    ("division", "Divide 130324 by 32581 please.", "130324 / 32581"),
    ("division", "What do you get for 57428 divided by 99213?", "57428 / 99213"),
    ("division", "Can you split 376903 into 19837 equal parts?", "376903 / 19837"),
    ("division", "What is the result of dividing 360045 by 24003?", "360045 / 24003"),
    ("division", "Share 464597 equally among 66371 people please.", "464597 / 66371"),
    ("division", "How many sets can I make from 544505 with 41885 in each?", "544505 / 41885"),
    ("division", "If 331692 people are split evenly across 27641 groups how many people are in each?", "331692 / 27641"),
    ("division", "If I packed 228485 books into boxes of 45697 books each how many boxes did I fill?", "228485 / 45697"),

    # Second number divided by first.
    ("division", "Can you divide 37794 into 566910?", "566910 / 37794"),
    ("division", "How many times does 15428 go into 262276 exactly?", "262276 / 15428"),
    ("division", "How many groups of 47935 fit in 143805?", "143805 / 47935"),
    ("division", "How many sets of 58114 are there in 523026?", "523026 / 58114"),
    ("division", "How much does each of 81669 people get from 408345 shared equally?", "408345 / 81669"),
    ("division", "What is the quotient if the divisor is 20772 and the dividend is 228492?", "228492 / 20772"),
    ("division", "If 48601 boxes hold 291606 items equally how many items are in each box?", "291606 / 48601"),
    ("division", "At 31257 units per day how many days will it take to make 562626 units?", "562626 / 31257"),

    # Addition and multiplication.
    ("other arithmetic", "Please calculate 92867 plus 17380.", "92867 + 17380"),
    ("other arithmetic", "Can you add 53710 to 86432?", "53710 + 86432"),
    ("other arithmetic", "What is the sum of 42178 and 34582?", "42178 + 34582"),
    ("other arithmetic", "How much do 58763 and 22497 add up to?", "58763 + 22497"),
    ("other arithmetic", "What do I get if I combine 70253 with 37510?", "70253 + 37510"),
    ("other arithmetic", "What number do you get by increasing 12945 by 75246?", "12945 + 75246"),
    ("other arithmetic", "If I have 82051 and get 18753 more what is the new total?", "82051 + 18753"),
    ("other arithmetic", "If my orders cost 73167 and 35682 dollars what do they cost together?", "73167 + 35682"),
    ("other arithmetic", "Calculate 94570 multiplied by 62318.", "94570 * 62318"),
    ("other arithmetic", "Can you give me 71332 times 25948?", "71332 * 25948"),
    ("other arithmetic", "Please find the product of 51063 and 68276.", "51063 * 68276"),
    ("other arithmetic", "Multiply 32710 and 40723 please.", "32710 * 40723"),
    ("other arithmetic", "How many items in all are in 28139 groups of 20475 each?", "28139 * 20475"),
    ("other arithmetic", "What is the total for 32176 rows of 10836 seats each?", "32176 * 10836"),
    ("other arithmetic", "How many items would 28913 boxes with 40201 items each hold altogether?", "28913 * 40201"),
    ("other arithmetic", "If each of 64103 stores sold 14428 units how many did they sell in total?", "64103 * 14428"),

    # Explicit prohibitions and negative instructions.
    ("negation", "Please do not calculate 52146 plus 21905.", ""),
    ("negation", "Never add 17635 to 23871 please.", ""),
    ("negation", "Do not find the combined total of 97962 and 84923.", ""),
    ("negation", "Leave 74539 and 28604 separate without adding them together.", ""),
    ("negation", "Do not take 24071 away from 97165.", ""),
    ("negation", "Please do not subtract 51097 from 82045 for me.", ""),
    ("negation", "Do not work out 30679 minus 61583.", ""),
    ("negation", "I want you to avoid taking 83249 out of 98115.", ""),
    ("negation", "Never multiply 67059 and 40596.", ""),
    ("negation", "Please do not evaluate 43097 times 39108.", ""),
    ("negation", "Do not tell me the product of 87043 and 51235.", ""),
    ("negation", "Write 32091 multiplied by 99186 without doing the calculation.", ""),
    ("negation", "Please do not divide 63481 by 25065.", ""),
    ("negation", "Never divide 32968 into 76725.", ""),
    ("negation", "Skip the quotient of 74180 and 58092.", ""),
    ("negation", "I would rather you did not split 37625 into 40872 equal parts.", ""),

    # Comparisons and truth questions.
    ("comparison", "Is the number 19572 more than 81395?", ""),
    ("comparison", "Can you tell me whether 86065 is less than 43082?", ""),
    ("comparison", "Is 83207 below 98534 please?", ""),
    ("comparison", "Which is larger out of 70139 and 10764?", ""),
    ("comparison", "Is 24685 at most 25809?", ""),
    ("comparison", "Are 30527 and 70813 the same?", ""),
    ("comparison", "Does 74182 come before 46280 in numerical order?", ""),
    ("comparison", "Would you say that 71832 exceeds 65643?", ""),
    ("comparison", "Is 41082 minus 65179 negative?", ""),
    ("comparison", "Is the sum of 92740 and 48273 odd?", ""),
    ("comparison", "Can I divide 37563 by 35067 without a remainder?", ""),
    ("comparison", "Is 49716 an exact multiple of 70832?", ""),
    ("comparison", "Does 10752 fit into 71235 exactly?", ""),
    ("comparison", "Would subtracting 48603 from 60841 leave a positive number?", ""),
    ("comparison", "Is 91458 times 40172 an even number?", ""),
    ("comparison", "Compare 93452 and 21789 and tell me which is smaller.", ""),

    # Ambiguous operation or direction, different tasks and unsupported operations.
    ("unclear", "Please subtract 31764 and 24896.", ""),
    ("unclear", "Divide 67819 and 26894 please.", ""),
    ("unclear", "Which way should I subtract 84375 and 21847?", ""),
    ("unclear", "I need the quotient of 32048 and 87615 in one order or the other.", ""),
    ("unclear", "Add or multiply 30948 and 89533 please.", ""),
    ("unclear", "Should I divide 61720 by 72419 or multiply them?", ""),
    ("unclear", "Should I add 16398 to 47853 or subtract it instead?", ""),
    ("unclear", "What operation makes sense for 40358 and 13124?", ""),
    ("unclear", "Print the phrase take 17260 out of 49870.", ""),
    ("unclear", "Read the words divide 13861 into 25736 aloud.", ""),
    ("unclear", "List 96172 followed by 86349.", ""),
    ("unclear", "Move 17034 items from warehouse 79032.", ""),
    ("unclear", "Remember the IDs 51420 and 27305.", ""),
    ("unclear", "What is the remainder of 54729 divided by 16421?", ""),
    ("unclear", "What percent of 63571 is 27189?", ""),
    ("unclear", "Calculate the average of 30946 and 62370.", ""),
)
