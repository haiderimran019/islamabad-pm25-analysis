"""Turn a PM2.5 number into plain words, and find the hours of the day that are usually cleanest.

Only two outside sources are used, both from the World Health Organization:
  WHO_LEVELS   the 24-hour guideline and interim targets, Global air quality guidelines, 2021
  WHO_ADVICE   "whenever possible, people should adapt the timing and location of physical activity"
Everything about hours comes from this project's own hourly readings.
"""
from __future__ import annotations

from calendar import month_name

WHO_LEVELS = "https://www.who.int/publications/i/item/9789240034228"
WHO_ADVICE = "https://www.who.int/news-room/questions-and-answers/item/air-pollution-personal-interventions-and-risk-communication"
GUIDELINE = 15
TARGETS = [25, 37.5, 50, 75]            # interim targets 4 to 1, µg/m³, 24-hour mean
BLOCK = 3                               # hours in a "cleanest" or "worst" stretch
DAYTIME = range(7, 18)                  # a daytime stretch starts between 07:00 and 17:00, so it ends by 20:00


def whole(x: float) -> int:
    """Round halves up, as the page does."""
    return int(x + 0.5)


def level(pm: float) -> str:
    """Where a daily mean stands against the WHO guideline."""
    times = whole(pm) / GUIDELINE
    if times <= 1:
        return f"Within the WHO daily guideline of {GUIDELINE}"
    if times < 1.5:
        return f"Above the WHO daily guideline of {GUIDELINE}"
    return f"About {times:.0f} times the WHO daily guideline of {GUIDELINE}" if times >= 3 else f"About {times:.1f} times the WHO daily guideline of {GUIDELINE}"


def detail(pm: float, lo: float | None = None, hi: float | None = None) -> str:
    """The same number against WHO's interim targets, then what the forecast range adds."""
    v, out = whole(pm), []
    if v > TARGETS[-1]:
        out.append(f"That is above all four of WHO's interim targets, the steps it sets for places far from the guideline. The highest is {TARGETS[-1]}.")
    elif v > GUIDELINE:
        reached = next(t for t in TARGETS if v <= t)
        out.append(f"That meets WHO's interim target of {reached:g}, a step on the way to the guideline, but not the guideline itself.")
    if lo is not None and whole(lo) > GUIDELINE:
        out.append(f"Even the low end of the likely range, {whole(lo)}, is above the guideline.")
    elif hi is not None and v <= GUIDELINE < whole(hi):
        out.append(f"The high end of the likely range, {whole(hi)}, would be above it.")
    return " ".join(out)


def clock(hour: int) -> str:
    h = hour % 24
    return {0: "midnight", 12: "noon"}.get(h, f"{h % 12} {'am' if h < 12 else 'pm'}")


def stretch(start: int) -> str:
    return f"{clock(start)} to {clock(start + BLOCK)}"


def usual_hours(profile: list, month: int) -> dict:
    """Cleanest and worst 3-hour stretches of a month. `profile` holds (month, hour, mean PM2.5) rows."""
    by_hour = {h: v for m, h, v in profile if m == month}
    if len(by_hour) != 24:
        raise ValueError(f"Need all 24 hours for month {month}, got {len(by_hour)}")
    mean = {a: sum(by_hour[(a + i) % 24] for i in range(BLOCK)) / BLOCK for a in range(24)}
    return {"hours": [by_hour[h] for h in range(24)], "mean": {a: round(v, 1) for a, v in mean.items()},
            "cleanest": min(mean, key=mean.get), "daytime": min(DAYTIME, key=mean.get), "worst": max(mean, key=mean.get)}


def explain(pm: float, lo: float | None, hi: float | None, profile: list, month: int) -> dict:
    """Everything the "What this means" part of the page shows."""
    u, name = usual_hours(profile, month), month_name[month]
    best, day, worst = u["cleanest"], u["daytime"], u["worst"]
    text = f"In {name} the air is usually cleanest from {stretch(best)} (about {whole(u['mean'][best])} µg/m³)"
    if day != best:
        text += f". In the daytime the best stretch is {stretch(day)} (about {whole(u['mean'][day])})"
    text += f". It is usually worst from {stretch(worst)} (about {whole(u['mean'][worst])})."
    if min(u["hours"]) > GUIDELINE:
        text += " Cleaner does not mean clean: every hour averages above the WHO guideline."
    return {"level": level(pm), "detail": detail(pm, lo, hi), "hours_text": text,
            "advice": "WHO's advice is to change the time and place of exercise, where you can, to breathe in less pollution. "
                      f"In {name} that points to {stretch(day)}, not {stretch(worst)}.",
            "month": name, "hours": u["hours"], "block": BLOCK, "cleanest": best, "daytime": day, "worst": worst,
            "guideline": GUIDELINE, "targets": TARGETS}
