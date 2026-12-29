"""Run a short, isolated Independent arithmetic conversation in the browser."""

from rei0.arithmetic import ArithmeticContext

REQUESTS = ("Add them", "Multiply them", "Subtract them", "Divide them")
SELECTIONS = {
    "Subtract them": ("second from first", "first from second"),
    "Divide them": ("first by second", "second by first"),
}


def compare(first, second, request, order=""):
    """Recompute the two source answers each time. Never trust a displayed value."""
    if request not in REQUESTS or order not in ("", *SELECTIONS.get(request, ())):
        raise ValueError("Unknown follow-up or selection")
    conversation = ArithmeticContext()
    steps = []
    for turn, text in enumerate((first, second), 1):
        # Both questions must stand alone. A reference can occur only in
        # the fixed follow-up, so editing one source cannot change the other.
        normalized = text.translate(str.maketrans("×÷−", "*/-"))
        step = None
        if len(text) <= 48 and normalized.isascii() and normalized.isprintable():
            step = ArithmeticContext().answer(normalized, turn)
        if step is None:
            return {"error": f"Try a short calculation in row {turn}, such as 8 + 4."}
        if step["operator"] == "/" and step["right"] == "0":
            return {"error": f"Division by zero in row {turn} is undefined. Change the divisor."}
        conversation.confirm(step, step["value"], turn)
        steps.append(step)

    response = conversation.answer(request, 3)
    result = {"steps": steps, "request": request, "response": response}
    if "candidate_answer_turns" in response:
        if not order:
            result["choices"] = SELECTIONS[request]
        else:
            result["selection"] = order
            result["answer"] = conversation.answer(order, 4)
    else:
        result["answer"] = response
    return result
