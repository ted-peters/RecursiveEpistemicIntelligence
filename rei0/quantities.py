"""Read small cardinal numbers used in local calculations."""

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_NUMBER = {word: i for i, word in enumerate(_SMALL)}
_NUMBER.update({word: 10 * i for i, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})


def parse_count(token: str) -> int | None:
    return int(token) if token.isdigit() else _NUMBER.get(token)
