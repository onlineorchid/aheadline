"""What if a country, a sea route or a material drops out? Follows the loss through the supply chains, step by step.

A map of dependencies, not a forecast. The shares of the makers come from public statistics; how strongly one step passes on to
the next is an estimate (see supply.py). What really happened in similar cases stands next to it, from cases.py.
"""
from . import analyse, cases, supply
from .impact import SHORES
from .sources.sea_passages import PASSAGES

BEHIND = {6: {"SA"}}     # not on the shore, but most of what it exports leaves this way
ROUTE = 0.6             # how strongly a blocked route counts if ships can go around it, later and dearer


def routes():
    """Sea routes that matter for at least one material: {number: name}."""
    used = {n for t in supply.things().values() for n in t["straits"]}
    return {n: name(n) for n in sorted(used, key=name)}


def name(n):
    return PASSAGES[n][0] if n in PASSAGES else {22: "Gulf of Mexico, past Cuba"}.get(n, f"Passage {n}")


def options():
    known, things = analyse.countries(), supply.things()
    makers = {}
    for t in things.values():
        for cc, share in t["made"].items():
            if share >= 8 and cc in known:
                makers.setdefault(cc, []).append((share, t["n"]))
    return {"countries": sorted(({"id": cc, "name": known[cc]["n"], "makes": [n for _, n in sorted(v, reverse=True)][:3]} for cc, v in makers.items()), key=lambda c: c["name"]),
            "routes": [{"id": str(n), "name": label} for n, label in routes().items()],
            "things": sorted(({"id": i, "name": t["n"], "kind": t["k"]} for i, t in things.items()), key=lambda t: t["name"])}


def first(kind, what, loss):
    """What is missing right away: {thing: (share of the world's supply that is gone in percent or None, how strongly it counts 0 to 1, why)}."""
    things, known, out = supply.things(), analyse.countries(), {}
    if kind == "country" and what in known:
        for i, t in things.items():
            share = t["made"].get(what, 0) * loss / 100
            if share >= 4:
                out[i] = (round(share), min(1.0, share / 45), f"{known[what]['n']} makes {t['made'][what]}% of it")
    elif kind == "route" and what.isdigit() and int(what) in routes():
        # The Gulf has no second way out by sea. Around the others one can sail, later and dearer.
        hold = 1.0 if what == "6" else ROUTE
        for i, t in things.items():
            if share := t["via"].get(what, 0):
                out[i] = (None, min(1.0, 0.15 + share / 40) * hold * loss / 100, f"About {share}% of the world's trade goes through here ({t['via_src']})")
    elif kind == "thing" and what in things:
        out[what] = (round(loss), loss / 100, "Assumed")
    return out


def run(kind, what, loss, names, prefer=()):
    """{first, later, firms, story}: what is hit at once, what follows how many steps later, and which companies feel it."""
    things, known = supply.things(), analyse.countries()
    direct = first(kind, what, loss)
    if not direct:
        return None
    doubt, best = {}, {}
    for i, (_, strong, _) in direct.items():
        for j, (s, path) in supply.reach(i).items():
            hit = strong * s
            doubt[j] = doubt.get(j, 1.0) * (1 - hit)
            if hit > best.get(j, (0,))[0]:
                best[j] = (hit, path)
    # Several ways to the same product add up only in part, because they go back to the same cause. And nothing is hit harder than its source.
    most = max(strong for _, strong, _ in direct.values())
    total = {j: min(0.95 * most, best[j][0] + 0.3 * (1 - d - best[j][0])) for j, d in doubt.items()}
    later = [{"id": j, "name": things[j]["n"], "kind": things[j]["k"], "score": round(total[j], 2), "steps": len(best[j][1]) - 1, "path": [things[k]["n"] for k in best[j][1]], "mine": j in prefer}
             for j in doubt if j not in direct and total[j] >= 0.08]
    later.sort(key=lambda x: (-x["score"], x["steps"]))
    firms, where = {}, [what] if kind == "country" else sorted((SHORES.get(int(what), set()) | BEHIND.get(int(what), set())) & known.keys()) if kind == "route" else []
    for i, (_, strong, _) in direct.items():
        for f in supply.firms(i, names, 10):
            score, home = strong * f["strong"], analyse.companies().get(f["ticker"], {}).get("c")
            if home in where and f["way"] >= 0:             # who sits where it fails, or behind the blocked route, earns nothing from the shortage
                f, score = {**f, "way": -2}, max(score, strong)
            if score > firms.get(f["ticker"], {"score": 0})["score"]:
                firms[f["ticker"]] = {"ticker": f["ticker"], "name": f["name"], "way": f["way"], "by": f["by"], "score": round(score, 2)}
    rows = []
    for i, (share, strong, why) in sorted(direct.items(), key=lambda x: -x[1][1]):
        others = [f"{known[cc]['n']} {x}%" for cc, x in things[i]["made"].items() if cc in known and cc not in where][:3]
        rows.append({"id": i, "name": things[i]["n"], "kind": things[i]["k"], "gone": share, "score": round(strong, 2), "why": why, "others": others, "src": things[i]["src"]})
    title = {"country": lambda: known[what]["n"], "route": lambda: name(int(what)), "thing": lambda: things[what]["n"]}[kind]()
    return {"title": title, "first": rows, "later": later[:26], "firms": sorted(firms.values(), key=lambda f: -f["score"])[:14], "where": where}


def before(db, kind, what, result, folder=""):
    """Past cases that fit the question, and what followed."""
    goods, where = {r["id"] for r in result["first"]}, set(result["where"])
    rows = []
    for c in cases.known(folder):
        there, same = bool(where & set(c["places"])), len(goods & set(c["goods"]))
        fits = {"country": there and (same or set(c["kinds"]) & {"war", "quake", "sanction", "unrest", "export"}), "route": "strait" in c["kinds"] or there and "war" in c["kinds"], "thing": same > 0}[kind]
        if fits:
            rows.append({**{k: c[k] for k in ("date", "day", "title", "kind", "places", "goods", "own")}, "score": 0.5 + 0.3 * there + 0.2 * min(1, same), "why": [cases.NAMES[c["kind"]]], "shared": sorted(goods & set(c["goods"]))})
    rows.sort(key=lambda c: (-c["score"], -c["day"]))
    kept = []
    for c in rows:
        if all(abs(c["day"] - k["day"]) > 4 for k in kept):
            kept.append(c)
    kept = kept[:10]
    past = cases.history(db)
    done = cases.followed(past, kept) if len(kept) >= cases.LEAST else []
    return {"cases": kept, "followed": cases.summary(done), "tested": len({x["ticker"] for x in done}), "history": bool(past), "least": cases.LEAST}
