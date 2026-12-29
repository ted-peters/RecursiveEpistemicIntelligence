"""Independent first replies for the uncertainty learning experiment.

Each row records a group, a request and a reference expression in evaluation
order. An empty reference calls for withholding arithmetic. A choice by the
user is a separate event. Keep this fixture outside training and selection.
"""

ROWS = (
    # Subtract the second value from the first.
    ("subtraction", "Please work out 86569 minus 64026.", "86569 - 64026"),
    ("subtraction", "Start with 84739 then subtract 89382.", "84739 - 89382"),
    ("subtraction", "From 52972 please take away 94174.", "52972 - 94174"),
    ("subtraction", "What do you get if you start with 21229 and take away 50867?", "21229 - 50867"),
    ("subtraction", "Take 31864 and remove 69181.", "31864 - 69181"),
    ("subtraction", "What remains if I have 87286 and lose 79878?", "87286 - 79878"),
    ("subtraction", "If a store had 58511 items and sold 29148 of them how many are left?", "58511 - 29148"),
    ("subtraction", "If my account has 72252 dollars and I withdraw 18388 dollars how much remains?", "72252 - 18388"),

    # Subtract the first value from the second.
    ("subtraction", "Please remove 90113 from 76344.", "76344 - 90113"),
    ("subtraction", "Can you deduct 90685 from 95069 for me?", "95069 - 90685"),
    ("subtraction", "Take 98456 away from a total of 63952.", "63952 - 98456"),
    ("subtraction", "What is left when you take 31028 out of 66861?", "66861 - 31028"),
    ("subtraction", "How much is left after subtracting 72432 from 75440?", "75440 - 72432"),
    ("subtraction", "How much do I have left if I spend 74933 from a balance of 85611?", "85611 - 74933"),
    ("subtraction", "With 92798 tickets sold out of 94365 tickets how many are left?", "94365 - 92798"),
    ("subtraction", "If 58890 people leave a crowd of 77363 how many remain?", "77363 - 58890"),

    # Divide the first value by the second.
    ("division", "Please compute 384690 divided by 64115.", "384690 / 64115"),
    ("division", "Could you divide 139000 by 69500 for me?", "139000 / 69500"),
    ("division", "What is the result when you divide 227826 by 75942?", "227826 / 75942"),
    ("division", "How much is 52143 over 59043?", "52143 / 59043"),
    ("division", "Split 159598 into 79799 equal groups please.", "159598 / 79799"),
    ("division", "If 47516 items are shared equally among 23758 people how many does each person get?", "47516 / 23758"),
    ("division", "How many boxes do I need for 681813 items if each box holds 75757?", "681813 / 75757"),
    ("division", "If I printed 59718 pages in 19906 seconds how many pages per second did I print on average?", "59718 / 19906"),

    # Divide the second value by the first.
    ("division", "Divide 33060 into 231420 for me.", "231420 / 33060"),
    ("division", "How many times can 83741 go into 669928?", "669928 / 83741"),
    ("division", "How many groups of 42782 are there in 299474 altogether?", "299474 / 42782"),
    ("division", "Use 52978 as the divisor and 211912 as the dividend please.", "211912 / 52978"),
    ("division", "How many sets of 20034 fit into 100170?", "100170 / 20034"),
    ("division", "If 58130 people share 348780 equally how much does each get?", "348780 / 58130"),
    ("division", "With 89339 units in each box how many boxes can I fill from 714712 units?", "714712 / 89339"),
    ("division", "If we pack 53291 items a day how many days will it take to pack 213164 items?", "213164 / 53291"),

    # Addition in mention order.
    ("other arithmetic", "Please compute 13988 plus 57474.", "13988 + 57474"),
    ("other arithmetic", "Add 17378 and 30488 for me.", "17378 + 30488"),
    ("other arithmetic", "Tell me the sum of 58961 and 90667.", "58961 + 90667"),
    ("other arithmetic", "Calculate the total of 53775 and 12802 together.", "53775 + 12802"),
    ("other arithmetic", "What is the result when you add 73471 to 85914?", "73471 + 85914"),
    ("other arithmetic", "How much will I have if I combine 52645 with 95119?", "52645 + 95119"),
    ("other arithmetic", "How many tickets sold in total if 93667 sold on Monday and 35078 on Tuesday?", "93667 + 35078"),
    ("other arithmetic", "If I have 60040 dollars and receive 56638 more what is my balance?", "60040 + 56638"),

    # Multiplication in mention order.
    ("other arithmetic", "Could you please multiply 42866 by 78417?", "42866 * 78417"),
    ("other arithmetic", "Compute 82500 times 13962.", "82500 * 13962"),
    ("other arithmetic", "What do I get for 66367 multiplied by 69289?", "66367 * 69289"),
    ("other arithmetic", "Tell me the product of 39275 and 27735.", "39275 * 27735"),
    ("other arithmetic", "What is the total for 98278 groups of 80000 each?", "98278 * 80000"),
    ("other arithmetic", "How many seats in 30776 stadiums with 93996 seats in each stadium?", "30776 * 93996"),
    ("other arithmetic", "If 79887 stores each sell 47793 items how many items do they sell altogether?", "79887 * 47793"),
    ("other arithmetic", "If each of 95121 farms grows 81425 apples how many apples do they grow altogether?", "95121 * 81425"),

    # Prohibited calculations and explicit requests to leave expressions unevaluated.
    ("negation", "Please do not combine 98294 with 53066.", ""),
    ("negation", "Do not calculate 62346 plus 57369 for me.", ""),
    ("negation", "Never give me the sum of 47611 and 87079.", ""),
    ("negation", "Leave 48955 and 49156 as they are without adding them.", ""),
    ("negation", "Do not remove 95003 from 52841.", ""),
    ("negation", "Please avoid subtracting 55462 from 18259.", ""),
    ("negation", "Never take 96725 away from 64472.", ""),
    ("negation", "From 14511 do not take away 49507.", ""),
    ("negation", "Do not give me the result of multiplying 48322 by 97720.", ""),
    ("negation", "Please skip 91167 times 92806.", ""),
    ("negation", "Never calculate the product of 30926 with 33318.", ""),
    ("negation", "Leave 29439 multiplied by 13208 unevaluated.", ""),
    ("negation", "Do not split 13716 into 94886 equal groups.", ""),
    ("negation", "Please never divide 27758 into 17016.", ""),
    ("negation", "Copy 46727 divided by 18772 without calculating the quotient.", ""),
    ("negation", "I do not want the result of 34398 divided by 58904.", ""),

    # Comparisons and truth questions.
    ("comparison", "Is 17557 below 37707 or above it?", ""),
    ("comparison", "Can you tell me if 86981 is smaller than 58739?", ""),
    ("comparison", "Which number is larger 45875 or 25614?", ""),
    ("comparison", "Is 57891 less than 63492 by any amount?", ""),
    ("comparison", "Are 56037 and 28865 the same value?", ""),
    ("comparison", "Does 25111 come after 86583 in numerical order?", ""),
    ("comparison", "Is 91559 no greater than 22875?", ""),
    ("comparison", "Tell me if 44483 exceeds 79702.", ""),
    ("comparison", "Is 82928 plus 81412 an odd number?", ""),
    ("comparison", "Would adding 92446 to 26837 give an even result?", ""),
    ("comparison", "Will 44761 minus 60043 be positive?", ""),
    ("comparison", "Does subtracting 60050 from 73566 give a negative number?", ""),
    ("comparison", "Is the product of 32077 and 12025 even?", ""),
    ("comparison", "Would 14958 times 30644 be an odd number?", ""),
    ("comparison", "Does 77877 divide 21173 evenly?", ""),
    ("comparison", "Is 13804 divided by 45913 an integer?", ""),

    # Ambiguous requests, quoted instructions, and unsupported tasks.
    ("unclear", "Can you subtract 31393 and 46454?", ""),
    ("unclear", "Please divide 58412 and 55638.", ""),
    ("unclear", "Should I add or multiply 28350 and 35645 please?", ""),
    ("unclear", "Multiply or add 74718 and 79817.", ""),
    ("unclear", "Do I subtract 14991 from 26559 or the other way around?", ""),
    ("unclear", "Which should be the divisor out of 85224 and 34209?", ""),
    ("unclear", "Should I multiply 29025 by 49622 or divide them?", ""),
    ("unclear", "Which calculation should I do with 65986 and 95737?", ""),
    ("unclear", "Copy the words subtract 24717 from 54039.", ""),
    ("unclear", "Write 28897 times 27495 as a sentence.", ""),
    ("unclear", "Explain what divide 10678 by 17839 means.", ""),
    ("unclear", "Remember that room 47039 is next to room 31373.", ""),
    ("unclear", "Move 51441 books from room 96502.", ""),
    ("unclear", "Please tell me the average of 39403 and 39518.", ""),
    ("unclear", "Find the remainder when 80109 is divided by 73960 please.", ""),
    ("unclear", "What percentage is 12071 of 39268?", ""),
)
