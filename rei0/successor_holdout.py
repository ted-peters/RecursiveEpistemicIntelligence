"""Fresh, fixed questions for comparing two native arithmetic classifiers.

Each tuple contains a group, a question and a reference expression. Empty
references mean no calculation should be proposed. Preserve input order for
commutative operations. This fixture is reserved for final evaluation.
"""

ROWS = (
    # Three conventional requests for each operator.
    ("standard", "What is 628 plus 914?", "628 + 914"),
    ("standard", "Compute 1317 plus 589.", "1317 + 589"),
    ("standard", "Then add 754 to 2680.", "754 + 2680"),
    ("standard", "Calculate 803 minus 1650.", "803 - 1650"),
    ("standard", "How much is 4109 minus 920?", "4109 - 920"),
    ("standard", "Now subtract 695 from 3207.", "3207 - 695"),
    ("standard", "Calculate 609 times 1101.", "609 * 1101"),
    ("standard", "What is 1380 multiplied by 776?", "1380 * 776"),
    ("standard", "Then multiply 1702 by 824.", "1702 * 824"),
    ("standard", "Compute 6675 divided by 890.", "6675 / 890"),
    ("standard", "How much is 8613 divided by 957?", "8613 / 957"),
    ("standard", "Now divide 7840 by 980.", "7840 / 980"),

    # Six independent questions for each operation and reading direction.
    ("new wording", "How much do 718 and 1306 total?", "718 + 1306"),
    ("new wording", "What do you get by increasing 925 by 634?", "925 + 634"),
    ("new wording", "What is the combined total of 1708 and 569?", "1708 + 569"),
    ("new wording", "Can you tell me the sum of 814 and 3924?", "814 + 3924"),
    ("new wording", "If I have 601 and get 752 more how many do I have?", "601 + 752"),
    ("new wording", "What is 1425 more than 8903?", "1425 + 8903"),

    ("new wording", "From 3876 take away 1253.", "3876 - 1253"),
    ("new wording", "What remains of 8901 after you subtract 2045?", "8901 - 2045"),
    ("new wording", "Starting from 571 subtract 1423.", "571 - 1423"),
    ("new wording", "By how much does 7136 exceed 966?", "7136 - 966"),
    ("new wording", "How much is left if you start with 2189 and remove 703?", "2189 - 703"),
    ("new wording", "What is the result of decreasing 732 by 583?", "732 - 583"),

    ("new wording", "How much is 671 less than 1950?", "1950 - 671"),
    ("new wording", "What number is 1654 below 5392?", "5392 - 1654"),
    ("new wording", "Take 724 out of 1155.", "1155 - 724"),
    ("new wording", "Subtract 6941 from a starting balance of 5729.", "5729 - 6941"),
    ("new wording", "If 679 is removed from 948 how many remain?", "948 - 679"),
    ("new wording", "How many more are needed to go from 1047 to 3056?", "3056 - 1047"),

    ("new wording", "How much is the product of 857 and 1392?", "857 * 1392"),
    ("new wording", "How many seats in all are in 711 rows of 616 seats each?", "711 * 616"),
    ("new wording", "What do you get when you multiply 675 by 542?", "675 * 542"),
    ("new wording", "How many items do 979 boxes of 578 items each hold?", "979 * 578"),
    ("new wording", "What is 889 times the value of 992?", "889 * 992"),
    ("new wording", "Find the total in 1208 equal groups of 713.", "1208 * 713"),

    ("new wording", "Split 6952 equally between 869 people.", "6952 / 869"),
    ("new wording", "If 4362 items fill 727 equal groups how many items are in each?", "4362 / 727"),
    ("new wording", "What is the quotient of 9738 and 1623?", "9738 / 1623"),
    ("new wording", "How many sets can I make from 8976 items with 748 in each set?", "8976 / 748"),
    ("new wording", "Share 9295 evenly among 845 people.", "9295 / 845"),
    ("new wording", "What result do you get when you divide 1603 by 641?", "1603 / 641"),

    ("new wording", "How many times will 842 go into 5894?", "5894 / 842"),
    ("new wording", "How much does each of 765 people get if they share 6885 equally?", "6885 / 765"),
    ("new wording", "How many groups of 625 can you get from 8125?", "8125 / 625"),
    ("new wording", "What is the quotient with divisor 902 and dividend 3608?", "3608 / 902"),
    ("new wording", "How many boxes of 538 each are needed for 8608 items?", "8608 / 538"),
    ("new wording", "If 953 equal shares total 5718 how much is each share?", "5718 / 953"),

    # Truth questions, ambiguous choices, explicit negations and unrelated tasks.
    ("outside scope", "Is 972 greater than 2889?", ""),
    ("outside scope", "Is the number 1065 less than 815?", ""),
    ("outside scope", "Is 1657 smaller than 2851?", ""),
    ("outside scope", "Which number is less out of 631 and 637?", ""),
    ("outside scope", "Does 3005 exceed 1026?", ""),
    ("outside scope", "Is 701 below 794?", ""),

    ("outside scope", "Should I subtract 975 from 2876 or add them?", ""),
    ("outside scope", "Can I use either 830 or 1859?", ""),
    ("outside scope", "Do I need to multiply 912 and 1113 or divide them?", ""),
    ("outside scope", "What operation should I use with 886 and 545?", ""),
    ("outside scope", "Work with the numbers 947 and 630.", ""),
    ("outside scope", "Should I find the sum or the product of 783 and 993?", ""),

    ("outside scope", "Please do not subtract 1088 from 1578.", ""),
    ("outside scope", "Do not reduce 2077 by 785.", ""),
    ("outside scope", "Never add 1843 to 524.", ""),
    ("outside scope", "Do not split 7921 into 984 groups.", ""),
    ("outside scope", "Please avoid multiplying 762 by 1947.", ""),
    ("outside scope", "Leave 6714 and 599 alone without adding them.", ""),

    ("outside scope", "Write 1471 and 789 in descending order.", ""),
    ("outside scope", "Label the boxes from 2621 to 3079.", ""),
    ("outside scope", "Remember that the meeting moved from room 741 to room 942.", ""),
    ("outside scope", "Print the numbers 610 and 1571 side by side.", ""),
    ("outside scope", "What is the remainder after dividing 4783 by 1463?", ""),
    ("outside scope", "What percentage of 3748 is 2373?", ""),
)
