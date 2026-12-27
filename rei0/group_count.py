"""Answer fully specified inventory questions with up to two ordered changes."""

import re
from math import gcd

from .quantities import parse_count as _number

_COUNT = r"(?:[0-9]{1,6}|[a-z]+)"
_NOUN = r"[a-z]+"
_LABELED_COUNTS = re.compile(
    rf"(?:(?:a|an|the) {_NOUN} (?:has|had|holds|held|contains|contained)|there (?:are|were)) "
    rf"({_COUNT}) ({_NOUN})(?: ({_NOUN}))? and ({_COUNT}) ({_NOUN}) ({_NOUN})"
)
_LABEL_ORDER = rf"{_NOUN}/{_NOUN}"
_RATIO_REQUEST = re.compile(
    rf"(?:express the ratio of (?P<first>{_NOUN}) to (?P<second>{_NOUN}) in lowest terms\. use (?P=first)/(?P=second)"
    rf"|give the simplified ratio of (?P<left>{_NOUN}) to (?P<right>{_NOUN}) as (?P=left)/(?P=right))[.!]?"
)
_PAIR_REQUEST = re.compile(
    rf"(?:give|return|report) the (?:two )?counts"
    rf"(?: as (?P<order>{_LABEL_ORDER})(?:\. use (?P=order))?|\. use (?P<format>{_LABEL_ORDER}))[.!]?"
)
_PACKED_STOCK = re.compile(
    rf"(?:a|the) (?:shop|store|stall|warehouse) (?:has|had) "
    rf"(?:({_COUNT})|at least ({_COUNT}) and at most ({_COUNT})) full ({_NOUN}) of ({_NOUN})", re.I
)
_BOUNDED_TOTAL = re.compile(
    rf"give the exact total number of ({_NOUN}) in these ({_NOUN})\. if unknown, reply (?-i:([A-Z][A-Z_]{{1,30}}))[.!]?", re.I
)
_BOUNDED_COMPARISON = re.compile(
    rf"(are|could|do) these ({_NOUN}) (guaranteed to contain|contain) "
    rf"(at least|at most|exactly) ({_COUNT}) ({_NOUN})\? reply (only yes or no|yes, no, or unknown)[.!]?", re.I
)
_ORDER = re.compile(
    rf"is an order of ({_COUNT}) ({_NOUN}) guaranteed to be fillable from those ({_NOUN})\? reply only yes or no[.!]?"
)
_CURRENT_ORDER = re.compile(
    rf"can an order for ({_COUNT}) ({_NOUN}) be filled from those ({_NOUN}) now\? reply only yes or no[.!]?"
)
_TAKE_FROM = re.compile(
    rf"can i take ({_COUNT}) ({_NOUN})(?: home)? from those ({_NOUN})(?: today| now)?\? reply only yes or no[.!]?"
)
_SIDES = {"left": "right", "right": "left", "upper": "lower", "lower": "upper", "top": "bottom", "bottom": "top"}
_SIDE = "|".join(_SIDES)
_POSITIONED_STOCK = re.compile(
    rf"the ({_SIDE}) ({_NOUN}) (?:holds|has|contains) ({_COUNT}) ({_NOUN})"
    rf"(?:; |, and | and |\. )the ({_SIDE})(?: ({_NOUN}))? (?:holds|has|contains) ({_COUNT})(?: ({_NOUN}))?"
    r"\. ", re.I,
)
_AVAILABLE_NOW = re.compile(
    rf"(?:are|is) ({_COUNT}) ({_NOUN}) available (?:right )?now\? reply (only yes or no|yes, no, or unknown)[.!]?"
)
_COUNTED_CONTAINERS = re.compile(rf"({_COUNT}) ({_NOUN}) (?:can|could) each hold ({_COUNT}) ({_NOUN})")
_INDIVIDUAL_COUNTS = re.compile(r"(?:a|the) (?:count|stocktake) (?:found|recorded|counted) (.+)")
_POSITIONS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
_POSITION = "|".join(_POSITIONS)
_OBSERVATION = re.compile(rf"({_COUNT})(?: ({_NOUN}))? in (one|the other|the (?:{_POSITION}))(?: ({_NOUN}))?")
_COUNTED_POSITION = re.compile(
    rf"how many ({_NOUN}) were counted in the ({_POSITION}) ({_NOUN})\? "
    r"(?:give digits only|if unknown, reply (?-i:([A-Z][A-Z_]{1,30})))[.!]?", re.I
)
_COMBINED = re.compile(
    rf"(could the combined stock be|is the combined stock guaranteed to contain|does the combined stock contain) "
    rf"(at least|at most|exactly) ({_COUNT}) ({_NOUN})\? reply (only yes or no|yes, no, or unknown)[.!]?"
)
_PACK_RANGE = re.compile(rf"there are ({_COUNT}) to ({_COUNT}) ({_NOUN})")
_POSSIBLY_EMPTY = re.compile(
    rf"each ({_NOUN}) can hold ({_COUNT}) ({_NOUN}), but all ({_NOUN}) (?:might|could|may) be empty"
)
_SEALED = re.compile(rf"({_COUNT}) sealed ({_NOUN}) each (?:have|hold|contain) ({_COUNT}) ({_NOUN})")
_OPEN = re.compile(
    rf"an open ({_NOUN}) (?:has|holds|contains) between ({_COUNT}) and ({_COUNT}) ({_NOUN}), inclusive"
)
_CAPACITY = re.compile(rf"each ({_NOUN}) (?:can|could) hold ({_COUNT}) ({_NOUN})")
_STOCKTAKE = re.compile(rf"(?:a|the) stocktake counted ({_COUNT}) ({_NOUN}) in each of ({_COUNT}) ({_NOUN})")
_EACH_PACK = re.compile(rf"(?:every|each) ({_NOUN}) (?:holds|contains|held|contained) ({_COUNT}) ({_NOUN})", re.I)
_ONE_PACK = re.compile(rf"how many ({_NOUN}) does one full ({_NOUN}) (?:hold|contain)\? give digits only[.!]?", re.I)
_PACK_REMOVAL = re.compile(
    rf"if ({_COUNT}) ({_NOUN}) (?:was|were) (?:sold|removed|used)"
    rf"(?: from (one|each) ({_NOUN}))?, (?:what would the remaining count be"
    rf"|how many ({_NOUN}) would (?:remain|be left)(?: in (?:total|that ({_NOUN})))?)\? "
    r"(?:give digits only|give the number if possible\. otherwise reply (?-i:([A-Z][A-Z_]{1,30})))[.!]?", re.I
)
_STOCK = re.compile(
    rf"({_COUNT}) ({_NOUN}) (?:(each) )?(?:hold|holds|held|contain|contains|contained) "
    rf"({_COUNT}) ({_NOUN})(?: (each|apiece))?"
)
_CHANGE = re.compile(
    rf"({_COUNT}) (?:(loose|entire|whole|complete) )?({_NOUN}) (?:were |was )?"
    r"(used|removed|taken out|handed out|given away|lost|added|put back)"
)
_RETURN = re.compile(rf"({_COUNT}) (?:was|were) put back")
_TASK = re.compile(
    rf"(?:(?:give|return|report) the (?:number|count|total) of|how many) "
    rf"({_NOUN})(?: (?:are |were )?(?:left|remaining|still on hand)| remain)?"
    r"(?: (after the first change|before the second change))?"
    r"(?: as digits only|\? (?:reply (?:with )?)?digits only)[.!]?"
)
_DIGITS = r"(?: as digits only|\? (?:reply with |give |reply )?digits only)[.!]?"
_TIME_TASK = re.compile(
    rf"how many ({_NOUN})(?: remain| (?:are|were) (?:left|on the ({_NOUN})))? "
    rf"(now|at noon|at lunchtime|by the end of the day){_DIGITS}"
)
_CURRENT_TASK = re.compile(rf"(?:give|return|report) the current (?:count|number|total) of ({_NOUN}) as digits only[.!]?")
_TIMED_CHANGE = re.compile(
    rf"({_COUNT})(?: (loose|entire|whole|complete))?(?: ({_NOUN}))? "
    r"(was|were|might be|may be) (sold|removed|used|added|returned|put back|taken out|given away|lost)"
    r"(?: (in the morning|that morning|in the evening|that evening|tomorrow))?"
)


def _plural(singular):
    return singular + ("es" if singular.endswith(("s", "x", "z", "ch", "sh")) else "s")


def _labeled_pair(text):
    facts, _, request = text.lower().partition(". ")
    order = _PAIR_REQUEST.fullmatch(request)
    ratio = _RATIO_REQUEST.fullmatch(request)
    stock = _LABELED_COUNTS.fullmatch(facts)
    if not (order or ratio) or not stock:
        return None
    first, first_label, first_item, second, second_label, second_item = stock.groups()
    first_count, second_count = _number(first), _number(second)
    if first_count is None or second_count is None or first_label == second_label:
        return None
    if second_item == "ones" and first_item:
        second_item = first_item
    if first_item and first_item != second_item:
        if not ((first_count == 1 and _plural(first_item) == second_item)
                or (second_count == 1 and _plural(second_item) == first_item)):
            return None
    if order:
        labels = (order["order"] or order["format"]).split("/")
    else:
        labels = [ratio["first"] or ratio["left"], ratio["second"] or ratio["right"]]
    counts = {first_label: first_count, second_label: second_count}
    if set(labels) != counts.keys():
        return None
    values = [counts[label] for label in labels]
    audit = {"unit": first_item or second_item, "counts_by_label": counts, "requested_order": labels}
    if ratio:
        if values[1] == 0:
            return None
        divisor = gcd(*values)
        values = [n // divisor for n in values]
        audit["common_divisor"] = divisor
    return {**audit, "value": "/".join(map(str, values))}


def _bounds_answer(smallest, largest, step, container, item, question):
    exact = _BOUNDED_TOTAL.fullmatch(question)
    if exact and (exact[1].lower(), exact[2].lower()) == (item, container):
        return smallest if smallest == largest else exact[3]

    question = question.lower()
    comparison = _BOUNDED_COMPARISON.fullmatch(question)
    guaranteed_order = _ORDER.fullmatch(question)
    order = guaranteed_order or _CURRENT_ORDER.fullmatch(question) or _TAKE_FROM.fullmatch(question)
    combined = _COMBINED.fullmatch(question)
    available = _AVAILABLE_NOW.fullmatch(question)
    if comparison:
        mode, packs, predicate, relation, number, contents, output_format = comparison.groups()
        if packs != container or (mode == "are") != (predicate == "guaranteed to contain"):
            return None
    elif order:
        number, contents, packs = order.groups()
        if packs != container:
            return None
        mode = "are" if guaranteed_order else "do"
        relation, output_format = "at least", "only yes or no"
    elif combined:
        phrase, relation, number, contents, output_format = combined.groups()
        mode = {"could the combined stock be": "could", "is the combined stock guaranteed to contain": "are",
                "does the combined stock contain": "do"}[phrase]
    elif available:
        number, contents, output_format = available.groups()
        mode, relation = "do", "at least"
    else:
        return None
    target = _number(number)
    if target is None or (contents != item and not (target == 1 and _plural(contents) == item)):
        return None
    if relation == "at least":
        certain, possible = smallest >= target, largest >= target
    elif relation == "at most":
        certain, possible = largest <= target, smallest <= target
    else:
        certain = smallest == largest == target
        possible = smallest <= target <= largest and (step == 0 or (target - smallest) % step == 0)
    if mode == "do" and possible and not certain:
        return "UNKNOWN" if output_format != "only yes or no" else None
    holds = possible if mode == "could" else certain
    return "YES" if holds else "NO"


def _bounded_count(low, high, size, container, item, question):
    smallest, largest = low * size, high * size
    value = _bounds_answer(smallest, largest, size, container, item, question)
    if value is None:
        return None
    return {"unit": item, "value": value, "expression": f"n * {size}",
            "group_count_bounds": [low, high], "total_bounds": [smallest, largest]}


def _positioned_stock(text):
    facts = _POSITIONED_STOCK.match(text)
    if not facts:
        return None
    side, pack, first, item, other, other_pack, second, other_item = (
        word.lower() if word else None for word in facts.groups()
    )
    first, second = _number(first), _number(second)
    if first is None or second is None or _SIDES[side] != other or other_pack not in (None, pack):
        return None
    if first == 1:
        item = _plural(item)
    if other_item and other_item != item and not (second == 1 and _plural(other_item) == item):
        return None
    if item in (pack, _plural(pack)):
        return None
    total = first + second
    value = _bounds_answer(total, total, 1, _plural(pack), item, text[facts.end():])
    if value is None:
        return None
    return {"unit": item, "value": value, "observed_counts": {side: first, other: second},
            "total_bounds": [total, total], "expression": f"{first} + {second}"}


def _individual_stocktake(intro, detail, question):
    capacity = _COUNTED_CONTAINERS.fullmatch(intro.lower())
    counts = _INDIVIDUAL_COUNTS.fullmatch(detail.lower())
    if not capacity or not counts:
        return None
    pack_word, container, limit_word, item = capacity.groups()
    packs, limit = _number(pack_word), _number(limit_word)
    if packs is None or limit is None or container in (item, _plural(item)):
        return None

    observed = {}
    for entry in re.split(r", (?:and )?| and ", counts[1]):
        fact = _OBSERVATION.fullmatch(entry)
        if not fact:
            return None
        amount_word, unit, location, named_pack = fact.groups()
        amount = _number(amount_word)
        if amount is None or amount > limit or (unit is None and not observed):
            return None
        if unit and unit != item and not (amount == 1 and _plural(unit) == item):
            return None
        if named_pack and container not in (named_pack, _plural(named_pack)):
            return None
        position = location.removeprefix("the ")
        # An unnamed container need not be the first one. Mixing those references
        # could count one physical container twice.
        if position == "one":
            if observed:
                return None
        elif position == "other":
            if packs != 2 or "one" not in observed:
                return None
        elif "one" in observed or _POSITIONS.index(position) >= packs:
            return None
        if position in observed:
            return None
        observed[position] = amount

    unchecked = packs - len(observed)
    if unchecked < 0:
        return None
    known = sum(observed.values())
    maximum = known + unchecked * limit
    scope = _COUNTED_POSITION.fullmatch(question)
    if scope:
        unit, position, named_pack, fallback = scope.groups()
        position = position.lower()
        if (unit.lower() != item or container not in (named_pack.lower(), _plural(named_pack.lower()))
                or _POSITIONS.index(position) >= packs or "one" in observed):
            return None
        value = observed.get(position, fallback)
    else:
        value = _bounds_answer(known, maximum, 1, container, item, question)
    if value is None:
        return None
    return {"unit": item, "value": value, "requested_container": scope[2].lower() if scope else "all",
            "observed_counts": observed, "unchecked_containers": unchecked,
            "capacity_per_container": limit, "total_bounds": [known, maximum]}


def _partial_stock_count(intro, detail, question):
    packs = _PACK_RANGE.fullmatch(intro.lower())
    sealed = _SEALED.fullmatch(intro.lower())
    if packs:
        fill = _POSSIBLY_EMPTY.fullmatch(detail.lower())
        if not fill:
            return None
        singular, size_word, item, named_packs = fill.groups()
        low, high = _number(packs[1]), _number(packs[2])
        size, container = _number(size_word), packs[3]
        if (None in (low, high, size) or low > high or container != _plural(singular)
                or named_packs != container or item in (singular, container)):
            return None
        smallest, largest = 0, high * size
        audit = {"group_count_bounds": [low, high], "capacity_per_container": size,
                 "expression": f"0 <= total <= {high} * {size}"}
    elif sealed:
        opened = _OPEN.fullmatch(detail.lower())
        # With both sealed and open containers, require the user to ask about
        # their combined stock before adding them together.
        if not opened or not _COMBINED.fullmatch(question.lower()):
            return None
        count, container, size, item = sealed.groups()
        count, size = _number(count), _number(size)
        singular, low, high, contents = opened.groups()
        low, high = _number(low), _number(high)
        if (None in (count, size, low, high) or low > high or container != _plural(singular)
                or contents != item or item in (singular, container)):
            return None
        smallest, largest = count * size + low, count * size + high
        audit = {"sealed_count": count, "items_per_sealed_container": size, "open_container_bounds": [low, high],
                 "expression": f"{count} * {size} + open_count"}
    else:
        capacity = _CAPACITY.fullmatch(intro.lower())
        if not capacity:
            return None
        observed = _STOCKTAKE.fullmatch(detail.lower())
        if not observed:
            return None
        singular, limit_word, item = capacity.groups()
        fill_word, contents, count_word, container = observed.groups()
        limit, fill, count = _number(limit_word), _number(fill_word), _number(count_word)
        if (None in (limit, fill, count) or fill > limit or container != (singular if count == 1 else _plural(singular))
                or (contents != item and not (fill == 1 and _plural(contents) == item))):
            return None
        smallest = largest = count * fill
        audit = {"observed_container_count": count, "observed_per_container": fill,
                 "capacity_per_container": limit, "expression": f"{count} * {fill}"}
    # These stock shapes permit every integer between the two bounds.
    value = _bounds_answer(smallest, largest, 1, container, item, question)
    if value is None:
        return None
    return {"unit": item, "value": value, "total_bounds": [smallest, largest], **audit}


def _packed_count(intro, per_pack, question):
    """Resolve exactly which quantity depends on the number of packs."""
    stock = _PACKED_STOCK.fullmatch(intro.lower())
    each = _EACH_PACK.fullmatch(per_pack.lower())
    if not stock or not each:
        return None
    group_word, lower_word, upper_word, container, item = stock.groups()
    singular, size_word, contents = each.groups()
    plural = _plural(singular)
    size = _number(size_word)
    if contents != item or item in (singular, plural) or size is None:
        return None
    if lower_word is not None:
        low, high = _number(lower_word), _number(upper_word)
        if low is None or high is None or low > high or container != (singular if high == 1 else plural):
            return None
        return _bounded_count(low, high, size, container, item, question)
    groups = _number(group_word)
    if container != (singular if groups == 1 else plural) or (groups is None and group_word not in ("some", "several")):
        return None
    single = _ONE_PACK.fullmatch(question.lower())
    if single:
        if single.groups() != (item, singular) or groups == 0:
            return None
        return {"unit": item, "value": size, "expression": str(size)}
    sale = _PACK_REMOVAL.fullmatch(question)
    if not sale:
        return None
    amount_word, moved, source, source_unit, target, target_pack, fallback = sale.groups()
    amount = _number(amount_word.lower())
    if amount is None or moved.lower() != item or (target and target.lower() != item):
        return None
    if source_unit and (source_unit.lower() != singular or size < amount or groups == 0):
        return None
    source = source.lower() if source else None
    if target_pack:
        if source != "one" or target_pack.lower() != singular:
            return None
        return {"unit": item, "value": size - amount, "expression": f"{size} - {amount}"}

    # A removal from each pack changes the per-pack quantity. A sale from
    # one pack, or from stock as a whole, is subtracted exactly once.
    per_group = size - amount if source == "each" else size
    deducted = 0 if source == "each" else amount
    if groups is None and per_group:
        if fallback is None:
            return None
        return {"unit": item, "value": fallback, "missing_quantity": f"number of {container}",
                "expression": f"n * {per_group} - {deducted}"}
    # With an unknown group count, only a zero per-group quantity reaches here.
    value = -deducted if groups is None else groups * per_group - deducted
    if value < 0:
        return None
    return {"unit": item, "value": value, "expression": f"{groups if groups is not None else 'n'} * {per_group} - {deducted}"}


def _parse_change(clause, previous_unit):
    returned = _RETURN.fullmatch(clause)
    if returned and previous_unit:
        return _number(returned[1]), None, previous_unit, "put back"
    change = _CHANGE.fullmatch(clause)
    if change:
        amount, modifier, unit, verb = change.groups()
        return _number(amount), modifier, unit, verb
    return None


def _timed_changes(clauses, when, groups, container, item, ordered):
    events = []
    previous_unit = None
    last_period = -1
    for clause in clauses:
        match = _TIMED_CHANGE.fullmatch(clause)
        if not match:
            return None
        number, modifier, unit, tense, verb, clock = match.groups()
        amount = _number(number)
        if amount is None:
            return None
        if not unit:
            unit = previous_unit
            # On the first move, a sale larger than the number of containers
            # can only refer to their contents.
            if unit is None and verb == "sold" and amount > groups and tense in ("was", "were"):
                unit = item
        verb = {"sold": "removed", "returned": "put back"}.get(verb, verb)
        if unit == container:
            if modifier not in ("whole", "entire", "complete") or verb in ("added", "put back"):
                return None
        elif unit != item or modifier not in (None, "loose"):
            return None
        previous_unit = unit
        proposed = tense in ("might be", "may be")
        if proposed != (clock == "tomorrow"):
            return None
        if proposed:
            if when != "now":
                return None
            period = 3
        elif clock is None:
            if when != "now":
                return None
            period = 1
        else:
            period = 2 if "evening" in clock else 0
        if ordered and period < last_period:
            return None
        last_period = period
        if not proposed:
            events.append((period, (amount, modifier, unit, verb)))

    # A completed change with no time cannot be sorted against a dated one.
    periods = {period for period, _ in events}
    if 1 in periods and len(periods) > 1:
        return None
    events.sort(key=lambda event: event[0])
    cutoff = 0 if when in ("at noon", "at lunchtime") else 2
    return [change for _, change in events], sum(period <= cutoff for period, _ in events)


def group_count(text: str) -> dict | None:
    """Check all stated changes, then read the requested unit at the requested time."""
    normalized = " ".join(text.split())
    pair = _labeled_pair(normalized)
    if pair is not None:
        return pair
    positioned = _positioned_stock(normalized)
    if positioned is not None:
        return positioned
    parts = normalized.split(". ", 2)
    if len(parts) == 3:
        individual = _individual_stocktake(*parts)
        if individual is not None:
            return individual
        packed = _packed_count(*parts)
        if packed is not None:
            return packed
        partial = _partial_stock_count(*parts)
        if partial is not None:
            return partial
    sentences = re.split(r"\.\s+", normalized.lower())
    if not 2 <= len(sentences) <= 4:
        return None
    stock = _STOCK.fullmatch(sentences[0])
    task = _TASK.fullmatch(sentences[-1])
    timed = _TIME_TASK.fullmatch(sentences[-1])
    current = _CURRENT_TASK.fullmatch(sentences[-1])
    if not stock or not (task or timed or current):
        return None
    groups_word, container, each_before, size_word, item, each_after = stock.groups()
    if bool(each_before) == bool(each_after) or container == item:
        return None
    groups, size = _number(groups_word), _number(size_word)
    target = (task or timed or current)[1]
    if groups is None or size is None or target not in (container, item):
        return None

    clauses = sentences[1:-1]
    if len(clauses) == 1:
        clauses = re.split(r" and (?:then )?", clauses[0])
    elif len(clauses) == 2:
        clauses[1] = clauses[1].removeprefix("then ")
    if len(clauses) > 2:
        return None

    if task:
        if task[2] and len(clauses) != 2:
            return None
        changes = []
        for clause in clauses:
            change = _parse_change(clause, changes[-1][2] if changes else None)
            if not change:
                return None
            changes.append(change)
        read_after = 1 if task[2] else len(changes)
    else:
        if timed and timed[2] and (timed[2] != container or target != item):
            return None
        ordered = any(" and then " in s or s.startswith("then ") for s in sentences[1:-1])
        timeline = _timed_changes(clauses, timed[3] if timed else "now", groups, container, item, ordered)
        if timeline is None:
            return None
        changes, read_after = timeline

    items = groups * size
    group_expr, item_expr = str(groups), f"{groups} * {size}"
    previous_unit = None
    snapshots = [(groups, group_expr) if target == container else (items, item_expr)]
    for amount, modifier, changed_unit, verb in changes:
        if amount is None:
            return None
        if changed_unit == container and modifier in ("whole", "entire", "complete"):
            # After loose items move, the contents of a removed container can vary.
            if verb in ("added", "put back") or previous_unit == item:
                return None
            groups -= amount
            items -= amount * size
            group_expr += f" - {amount}"
            item_expr += f" - {amount} * {size}"
        elif changed_unit == item and modifier in (None, "loose"):
            adding = verb in ("added", "put back")
            items += amount if adding else -amount
            item_expr += f" {'+' if adding else '-'} {amount}"
        else:
            return None
        if min(groups, items) < 0:
            return None
        previous_unit = changed_unit
        snapshots.append((groups, group_expr) if target == container else (items, item_expr))

    value, expression = snapshots[read_after]
    return {"unit": target, "value": value, "expression": expression}
