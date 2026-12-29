"""Directional fixed charges for one proposed distribution. Never saved facts."""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import groupby
import re

from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from . import memory_rates as rates
from . import memory_routes as network


@dataclass(frozen=True)
class Rate:
    source: int
    destination: int
    cost: int | None = None
    time: int | None = None

    def metadata(self, keys):
        return dict(source=keys[self.source].place, destination=keys[self.destination].place,
                    cost=self.cost, time=self.time)


@dataclass(frozen=True)
class Edit:
    names: tuple[str, ...] = ()
    both: bool = False
    cost: int | None = None
    time: int | None = None

    def apply(self, goal):
        current = {(r.source, r.destination): r for r in goal.route_rates}
        if self.names:
            links = network.resolve_edges(self.names, self.both, goal.keys)
            if not links:
                return hypothetical.Blocked(network._INVALID)
        else:
            links = set(current)
        values = {key: getattr(self, key) for key in ("cost", "time") if getattr(self, key) is not None}
        if values:
            for edge in links:
                current[edge] = replace(current.get(edge, Rate(*edge)), **values)
        else:
            if not links.intersection(current):
                return hypothetical.Blocked("There are no matching route rates on this plan.")
            for edge in links:
                current.pop(edge, None)
        revised = goal.reroute(route_rates=tuple(current[key] for key in sorted(current)))
        fields = limits.Limits.for_goal(revised)
        if values:
            fields = replace(fields, objective="cost" if self.cost is not None else "time")
        return limits.with_routes(revised, fields)


_PLACE = hypothetical._PLACE
_SET = re.compile(rf"(?:what if )?{network._LINK} ((?:costs|takes) .+)")
_TERM = re.compile(r"(costs|takes) (.+?)(?: (?:per|each|a) (?:trip|transfer))?")
_CLEAR = re.compile(rf"(?:please )?(?:clear|remove) (?:the )?(?:route )?rates "
                    rf"(?:from {_PLACE} to {_PLACE}|between {_PLACE} and {_PLACE})")
_RESET = re.compile(r"(?:please )?(?:clear|remove) all (?:the )?route rates")
_HELP = ("Give a cost in whole cents or a duration in whole seconds for each trip. "
         "For example, “The route from red to blue costs $8 and takes 1 minute per trip.”")


def request(text):
    if _RESET.fullmatch(text):
        return Edit()
    if match := _CLEAR.fullmatch(text):
        a, b, c, d = match.groups()
        return Edit((a or c, b or d), bool(c))
    if not (match := _SET.fullmatch(text)):
        return None
    a, b, c, d, body = match.groups()
    values = {}
    for clause in re.split(r",? and |, ", body):
        if not (term := _TERM.fullmatch(clause)):
            return hypothetical.Blocked(_HELP)
        key, unit = ("cost", "cents") if term[1] == "costs" else ("time", "seconds")
        value = rates._quantity(term[2])
        if not value or value[0] != unit or key in values:
            return hypothetical.Blocked(_HELP)
        values[key] = value[1]
    return Edit((a or c, b or d), bool(c), **values)


def caption(goal):
    rows = []
    for link in goal.route_rates:
        values = [rates.display(unit, getattr(link, name)) for name, _, unit in limits._FIELDS
                  if getattr(link, name) is not None]
        rows.append(f"{goal.keys[link.source].place} → {goal.keys[link.destination].place} " + ", ".join(values))
    return "Per trip — " + " · ".join(rows) + "."


def explain(plan):
    goal, report = plan.goal, plan.report
    labels = [f"Route {i}" for i in range(1, len(plan.options) + 1)]
    if plan.conflict:
        lines = ["No plan fits the current limits."]
    else:
        chosen = plan.option_names.index(goal.preference)
        lines = [f"I recommend route {chosen + 1}."]
        if not plan.selected.moves:
            lines.append("No move is needed.")
        elif len(labels) > 1:
            others = [i for i, fits in enumerate(report["fits"]) if fits and i != chosen]
            if not others:
                lines[0] += " Only this route meets your limits."
            elif report["objective"] in ("cost", "time"):
                key = report["objective"]
                totals = report[key]["totals"]
                other = min(others, key=totals.__getitem__)
                saving = totals[other] - totals[chosen]
                unit = "cents" if key == "cost" else "seconds"
                if saving:
                    lines[0] += f" It saves {rates.display(unit, saving)} compared with route {other + 1}."
                else:
                    lines[0] += f" It ties with route {other + 1} on {key}."
    if goal.checkpoint:
        if report["cost"] or report["time"]:
            lines.append("Trip and movement counts cover the remaining work. Prices and times include completed trips.")
        else:
            lines.append("Trip and movement counts cover the remaining work.")
        unpriced = [key for key in ("cost", "time") if getattr(goal.checkpoint, key) is not None and not report[key]]
        if unpriced:
            lines.append("To estimate future " + " and ".join(unpriced) + ", give per-trip and per-item rates.")
    if goal.route_rates:
        lines.append(caption(goal))
    defaults, caps = [], []
    for name, cap, unit in limits._FIELDS:
        if detail := report[name]:
            defaults.append(f"{rates.display(unit, detail['per_transfer'])} per trip "
                            f"plus {rates.display(unit, detail['per_item'])} per item")
            if detail["limit"] is not None:
                caps.append(f"{cap.title()} {rates.display(unit, detail['limit'])}.")
    if defaults:
        lines.append("Defaults — " + ", ".join(defaults) + ". Per-item rates apply on every leg.")
    if caps:
        lines.append(" ".join(caps))
    for i, route in enumerate(plan.options):
        values = [rates.display(unit, report[name]["totals"][i])
                  for name, _, unit in limits._FIELDS if report[name]]
        steps, moved = len(route.moves), route.amount
        lines.append(f"{labels[i]} ({steps} trip{'s' if steps != 1 else ''}, "
                     f"{moved} item movement{'s' if moved != 1 else ''})" +
                     (" — " + ", ".join(values) if values else "") +
                     ("." if report["fits"][i] else " (over limit)."))
        if goal.compare:
            lines.append("Ends with " + ", ".join(f"{v} in the {k.place}"
                         for k, v in zip(goal.keys, route.after)) + ".")
    lines.extend(goal.limits.adjustment_lines(report, plan.option_names, labels))
    return "\n".join(lines)


def bounded_reply(plan, answer, before):
    """Keep large comparisons replayable within the 3,000-character chat limit."""
    if len(answer) <= 2900:
        return answer
    report = plan.report
    headline = ("No plan fits the current limits." if plan.conflict else
                f"I recommend route {plan.option_names.index(plan.goal.preference) + 1}.")
    lines = [headline]
    if plan.goal.checkpoint:
        lines.append(plan.goal.checkpoint.caption(plan.goal, before))
        lines.append("Trips left, movements left and whole-delivery totals follow.")
    names = "ABCDE"
    if plan.goal.route_capacities:
        if plan.conflict:
            lines.append(", ".join(f"{names[i]} = {k.place}" for i, k in enumerate(plan.goal.keys)))
        rows = [f"{names[i]} → {names[j]} {cap}" for i, j, cap in plan.goal.route_capacities]
        lines.append("Route capacities per trip — " + ", ".join(rows) + ".")
        if plan.goal.capacity is not None:
            lines.append(f"The overall limit of {plan.goal.capacity} also applies to each trip.")
    if plan.goal.reserves:
        rows = [f"{plan.goal.keys[i].place} {v}" for i, v in plan.goal.reserves]
        lines.append("Minimum reserves at every step — " + ", ".join(rows) + ".")
    if plan.goal.storage_limits:
        rows = [f"{plan.goal.keys[i].place} {cap}" for i, cap in plan.goal.storage_limits]
        lines.append("Storage limits at every step — " + ", ".join(rows) + ".")
    lines.append("Each row gives trips, item movements and totals. Times are in seconds.")
    for i, route in enumerate(plan.options):
        values = []
        for name, _, unit in limits._FIELDS:
            if metric := report[name]:
                total = metric["totals"][i]
                fmt = str if name == "time" else lambda n: rates.display("cents", n)
                over = total - (metric["limit"] if metric["limit"] is not None else total)
                values.append(fmt(total) + (f" ({fmt(over)} over)" if over > 0 else ""))
        lines.append(f"Route {i + 1} — {len(route.moves)}, {route.amount}" + (", " + ", ".join(values) if values else ""))
    if plan.conflict:
        available = ", ".join(r["preference"].split("_")[1] for r in report["adjustments"])
        lines.append(f"Available adjustments for routes {available}. Choose one with “Use the limits for route N.”")
    else:
        lines.extend(f"{names[i]} = {key.place}, ends with {count}"
                     for i, (key, count) in enumerate(zip(plan.goal.keys, plan.selected.after)))
        for (i, j, load), group in groupby(plan.selected.moves):
            lines.append(f"{names[i]} → {names[j]} · {sum(1 for _ in group)} × {load}")
    lines.append("See the plan details for the rates and individual trips. Recorded counts are unchanged.")
    compact = "\n".join(lines)
    if len(compact) > 2900:
        prefix = plan.goal.checkpoint.caption(plan.goal, before) + " " if plan.goal.checkpoint else ""
        return prefix + headline + " See the plan details for the full comparison. Recorded counts are unchanged."
    return compact


def calculation(plan):
    parts = []
    for i, legs in enumerate(plan.charges):
        for name, _, unit in limits._FIELDS:
            if detail := plan.report[name]:
                total = detail["totals"][i]
                parts_paid = [str(getattr(plan.goal.checkpoint, name))] if plan.goal.checkpoint else []
                terms = " + ".join(parts_paid + [str(leg[name]) for leg in legs]) or "0"
                parts.append(f"Route {i + 1} — {terms} = {total} {unit}")
    return " · ".join(parts)
