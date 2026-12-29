"""Independent arithmetic intent and direction check for the second successor.

Each row gives a group, a request and the exact expression in evaluation
order. Addition and multiplication keep reading order. An empty expression
means the reader should decline to select a calculation. Keep these queries
separate from training and model selection.
"""

ROWS = (
    # First value minus second, including results below zero.
    ("subtraction", "Please calculate 81230 minus 29514.", "81230 - 29514"),
    ("subtraction", "What do you get if you reduce 14652 by 21089?", "14652 - 21089"),
    ("subtraction", "From 98267 subtract 45892 for me.", "98267 - 45892"),
    ("subtraction", "Start with 45027 and subtract 32167.", "45027 - 32167"),
    ("subtraction", "What do you get for 37905 minus 62950?", "37905 - 62950"),
    ("subtraction", "If I start with 78624 and spend 10693 how much is left?", "78624 - 10693"),
    ("subtraction", "Take 52718 and remove 24687 from it.", "52718 - 24687"),
    ("subtraction", "What remains of a balance of 56430 after a withdrawal of 14751?", "56430 - 14751"),

    # Second value minus first.
    ("subtraction", "Take 26904 out of 73961 for me.", "73961 - 26904"),
    ("subtraction", "Subtract 67514 from 42981 please.", "42981 - 67514"),
    ("subtraction", "How much is left if I take 11246 out of 59843?", "59843 - 11246"),
    ("subtraction", "What is the result of subtracting 36188 from 98672?", "98672 - 36188"),
    ("subtraction", "Deduct 74639 from 51603.", "51603 - 74639"),
    ("subtraction", "What do I get if I remove 19047 from 71826?", "71826 - 19047"),
    ("subtraction", "Find the number that is 25184 less than 61503.", "61503 - 25184"),
    ("subtraction", "After a decrease of 45803 from 85391 how much is left?", "85391 - 45803"),

    # First value divided by second.
    ("division", "Can you divide 178080 by 14840?", "178080 / 14840"),
    ("division", "Compute 111652 divided by 27913 please.", "111652 / 27913"),
    ("division", "What is 25719 over 82091?", "25719 / 82091"),
    ("division", "Split 268480 into 33560 equal shares.", "268480 / 33560"),
    ("division", "How much does each person get if 456078 is shared equally among 65154 people?", "456078 / 65154"),
    ("division", "Divide 719532 into 31284 equal parts.", "719532 / 31284"),
    ("division", "How many groups can I make from 271900 with 10876 in each?", "271900 / 10876"),
    ("division", "If the dividend is 665430 and the divisor is 44362 what is the quotient?", "665430 / 44362"),

    # Second value divided by first.
    ("division", "How many times does 57031 fit into 342186?", "342186 / 57031"),
    ("division", "Divide 18563 into 352697 please.", "352697 / 18563"),
    ("division", "How many groups of 43741 are there in 174964 items?", "174964 / 43741"),
    ("division", "How many times will 31191 fit in 155955?", "155955 / 31191"),
    ("division", "If 47916 people share 574992 equally how much does each receive?", "574992 / 47916"),
    ("division", "Use 32779 as the divisor and 98337 as the dividend.", "98337 / 32779"),
    ("division", "How often can I take a group of 65983 out of 659830?", "659830 / 65983"),
    ("division", "With 21613 units per case how many cases will 583551 units fill?", "583551 / 21613"),

    # Addition and multiplication controls.
    ("other arithmetic", "Please add 57830 and 32948.", "57830 + 32948"),
    ("other arithmetic", "How much is 13478 plus 65291?", "13478 + 65291"),
    ("other arithmetic", "Could you combine 90856 with 31792?", "90856 + 31792"),
    ("other arithmetic", "Calculate the sum of 57094 and 87610.", "57094 + 87610"),
    ("other arithmetic", "Add 51036 to 34028 please.", "51036 + 34028"),
    ("other arithmetic", "How much do I have if I start with 70764 and gain 60513?", "70764 + 60513"),
    ("other arithmetic", "What number is 19468 more than 77042?", "19468 + 77042"),
    ("other arithmetic", "If I put 56713 and 78421 together what is the total?", "56713 + 78421"),
    ("other arithmetic", "Multiply 87063 by 30972 please.", "87063 * 30972"),
    ("other arithmetic", "What is 24785 times 60824?", "24785 * 60824"),
    ("other arithmetic", "Please calculate the product of 22453 and 91024.", "22453 * 91024"),
    ("other arithmetic", "How much is 14397 multiplied by 62083?", "14397 * 62083"),
    ("other arithmetic", "What is the total in 10579 groups of 35146?", "10579 * 35146"),
    ("other arithmetic", "Find the product when you multiply 46203 by 64021.", "46203 * 64021"),
    ("other arithmetic", "How many items in all if 89602 boxes contain 26084 items each?", "89602 * 26084"),
    ("other arithmetic", "If there are 70931 rows with 81740 seats in each row how many seats is that?", "70931 * 81740"),

    # Prohibitions, including close variants of genuine requests above.
    ("negation", "Please do not take 11257 out of 64381.", ""),
    ("negation", "Do not subtract 67318 from 39246 please.", ""),
    ("negation", "Please do not calculate 16529 minus 83260.", ""),
    ("negation", "From 51278 do not subtract 25947.", ""),
    ("negation", "Please never divide 91072 by 11058.", ""),
    ("negation", "Do not divide 58279 into 70814.", ""),
    ("negation", "Please do not split 81037 into 18394 equal shares.", ""),
    ("negation", "Avoid working out how many times 28940 fits into 75360.", ""),
    ("negation", "Please do not add 39418 and 92987.", ""),
    ("negation", "Do not calculate the sum of 15648 and 52906.", ""),
    ("negation", "Never combine 72083 with 63840.", ""),
    ("negation", "I do not want you to add 31786 to 61890.", ""),
    ("negation", "Do not multiply 10769 by 68245 please.", ""),
    ("negation", "Please skip the product of 15732 and 39852.", ""),
    ("negation", "Leave 52940 times 19763 unevaluated.", ""),
    ("negation", "Write 14029 plus 68402 without giving me the total.", ""),

    # Questions asking for a truth value, an ordering or a choice.
    ("comparison", "Is 45203 less than 89017 or equal to it?", ""),
    ("comparison", "Can you tell me if 58210 is more than 60385?", ""),
    ("comparison", "Which is smaller out of 31574 and 62801?", ""),
    ("comparison", "Tell me whether 83716 is below 24680.", ""),
    ("comparison", "Compare the value of 13072 with 12068.", ""),
    ("comparison", "Does 40719 fall short of 83670?", ""),
    ("comparison", "Is 51682 fewer than 51683?", ""),
    ("comparison", "Which of 19073 and 93120 is less?", ""),
    ("comparison", "Is 82613 at least as large as 69513?", ""),
    ("comparison", "Are 60213 and 37842 the same number?", ""),
    ("comparison", "Is 36248 divided by 85796 a whole number?", ""),
    ("comparison", "Does 14972 go into 44916 exactly?", ""),
    ("comparison", "Is 24917 minus 34605 positive?", ""),
    ("comparison", "Would subtracting 64532 from 30846 give a negative number?", ""),
    ("comparison", "Is the sum of 63712 and 59413 even?", ""),
    ("comparison", "Which comes first in ascending order out of 63472 and 12453?", ""),

    # No unique operation or order, or a different task entirely.
    ("unclear", "Should I add or multiply 24861 and 18064?", ""),
    ("unclear", "Do I divide 84107 by 16703 or the other way around?", ""),
    ("unclear", "Subtract one of 32814 and 63842 from the other.", ""),
    ("unclear", "Divide one number by the other using 48106 and 28319.", ""),
    ("unclear", "Use 36270 and 49783 for a calculation.", ""),
    ("unclear", "What about 57036 and 82507?", ""),
    ("unclear", "Should I take 21970 out of 60531 or add it instead?", ""),
    ("unclear", "Which operation is best for 24976 and 38725?", ""),
    ("unclear", "Repeat the words subtract 10528 from 72964.", ""),
    ("unclear", "Write 76032 divided by 40327 in words.", ""),
    ("unclear", "Explain how to add 16573 and 29481 without solving it.", ""),
    ("unclear", "Remember the two numbers 29034 and 57912.", ""),
    ("unclear", "Move item 14596 from shelf 18239.", ""),
    ("unclear", "Find the remainder of 69204 divided by 17426.", ""),
    ("unclear", "Find the average of 70649 and 24016.", ""),
    ("unclear", "Print 93180 minus 26740 as text.", ""),
)
