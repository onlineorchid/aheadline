"""Which stories are worth your time? Everything stays, but what hardly matters waits behind one click.

A story is loud if it can have an effect beyond the place where it happens, if it is well reported, or if it fits your view.
"""


def why_quiet(s, followed=(), wanted=0):
    """The reason why a story waits in the background, or '' if it belongs into the picture. wanted: how much people search for it."""
    i, c, ai = s["impact"], s["certainty"]["score"], s["ai"] or {}
    named = {t for t, why in s["stocks"].items() if not why}
    if s.get("match") and c >= 30 or named & set(followed) or "mixed" in s.get("fixed", ()):
        return ""
    if s["group"] == "other" and not (s["topic"] == "other" and named):
        return "" if i["score"] >= 50 and s["topic"] != "culture" else "Sport, culture or everyday life"
    if ai.get("importance"):                        # the language model has read it: 1 is trivial, 5 matters worldwide
        if ai["importance"] <= 1 or ai["importance"] == 2 and i["score"] < 50:
            return "Minor, says the language model"
        if ai["importance"] >= 4:
            return ""
    if i["score"] >= 50 or wanted >= 50000:
        return ""
    if s["topic"] == "crime" and s["outlets"] < 25 and not i["theme"]:
        return "Local crime"
    if s["outlets"] <= 1 and not s["raw"].get("official") and not s["event"]:
        # One report is enough only if one of your own feeds has it and it touches prices or supply.
        return "" if i["theme"] and i["score"] >= 25 and max(s["raw"]["outlets"].values(), default=0) >= 3 else "A single report"
    if i["score"] < 25 and s["outlets"] < 12:
        return "Local, no wider effect"
    if s["event"] and i["score"] < 25:
        return "A minor event"
    return ""


def cap(groups, most):
    """However much happens in the world, a person can only look at so much. The rest waits like other minor topics. groups: [[story, ...], ...]"""
    def worth(g):
        return max(s["impact"]["score"] * (0.4 + s["certainty"]["score"] / 160) * (1.5 if s.get("match") else 1) + 4 * bool(s.get("wanted")) for s in g if not s["quiet"])
    loud = sorted((g for g in groups if any(not s["quiet"] for s in g)), key=worth, reverse=True)
    for g in loud[most:]:
        for s in g:
            s["quiet"] = s["quiet"] or f"{most} other topics matter more right now"
