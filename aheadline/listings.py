"""Which companies are listed, so that a new giant such as SpaceX does not go unnoticed.

The built-in list knows about 1,700 companies worldwide. Once a week the Pi compares it with the public list of all US
listings and adds what is large and unknown. Most global players are listed there, at least a second time.
"""
import re

NOT_A_SHARE = re.compile(r"Depositary Shares(?! \(ADS\))|Preferred|Pfd|Notes|Units? |Units$|Fund\b|Rate Series|Debenture|Warrant|%|ZONES|Mandatory|\bETF\b|Rights|Trust Shares|Registry|Series [BC]\b", re.I)
TAIL = re.compile(r"\s*\b(class [a-z]\b.*|common (stock|shares?|units?).*|ordinary shares?.*|american depos.*|ads\b.*|adr\b.*|capital stock.*|depositary.*|sponsored.*|subordinate.*|voting.*|registered.*|\(.*)$", re.I)
FORM = re.compile(r"[,.]?\s+(inc|corp|corporation|plc|p\.l\.c|ltd|limited|company|co|n\.?v|s\.?a|ag|se|holdings?|group|l\.?p|p\.?b\.?c|s\.?p\.?a|the|incorporated|trust|reit|b\.?v|tbk|a/s|s\.a\.b\.? de c\.v)\.?$", re.I)


def short(name):
    """'Cloudflare Inc. Class A Common Stock' is Cloudflare."""
    name = TAIL.sub("", name).strip(" ,.")
    while (less := FORM.sub("", name)) != name:
        name = less.strip(" ,.")
    return re.sub(r"^The ", "", name)


def key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def unknown(rows, companies, least):
    """{ticker: entry} for listings worth at least `least` dollars that the list does not have, largest first."""
    names, out = {key(a) for c in companies.values() for a in (c["n"], *c["a"])}, {}
    worth = lambda r: float(r.get("marketCap") or 0)
    for r in sorted(rows, key=worth, reverse=True):
        ticker = str(r["symbol"]).strip().replace("/", "-")
        if worth(r) < least:
            break
        if NOT_A_SHARE.search(r["name"]) or ticker in companies or not re.fullmatch(r"[A-Z.-]{1,6}", ticker):
            continue
        name = short(r["name"])
        k = key(name)
        if len(k) < 2 or k in names or any(len(k) > 6 and (n.startswith(k) or len(n) > 6 and k.startswith(n)) for n in names):
            continue
        names.add(k)
        # One word, or few letters, can mean many things: 'Toast', 'Block', 'ATI'. Those count only next to business words.
        vague = " " not in name and (len(name) < 6 or name.lower() in ORDINARY or name.isupper())
        out[ticker] = {"n": name, "c": COUNTRY.get(r.get("country") or "", ""), "s": r.get("industry") or r.get("sector") or "", "a": [name], "w": [name] if vague else [], "worth": round(worth(r) / 1e9)}
    return out


ORDINARY = set("""affirm alphabet apple arch block bloom boston carvana celsius chime coherent compass confluent corning crane crown
elastic equitable everest flex freedom graco icon incyte kinetik linde life markel medline merit moog navan nova okta oracle
penumbra pinterest pool popular popular progressive reddit rocket roku root samsara snap somnigroup spire square summit target toast twist
unity unum upstart vertex viking visa vylor wise woodward zeta zoom acuity rubrik donaldson carlisle toro""".split())
COUNTRY = {"United States": "US", "United Kingdom": "GB", "Canada": "CA", "Japan": "JP", "South Korea": "KR", "Taiwan": "TW", "India": "IN", "Germany": "DE", "France": "FR", "Netherlands": "NL",
           "Switzerland": "CH", "Ireland": "IE", "Israel": "IL", "Brazil": "BR", "Mexico": "MX", "Spain": "ES", "Italy": "IT", "Denmark": "DK", "Sweden": "SE", "Finland": "FI", "Belgium": "BE", "Norway": "NO",
           "Australia": "AU", "South Africa": "ZA", "Singapore": "SG", "Luxembourg": "LU", "China": "CN", "Hong Kong": "HK", "Argentina": "AR", "Chile": "CL", "Peru": "PE", "Colombia": "CO", "Indonesia": "ID",
           "Kazakhstan": "KZ", "Turkey": "TR", "Greece": "GR", "Bermuda": "BM", "Poland": "PL", "Portugal": "PT", "Philippines": "PH", "Thailand": "TH", "New Zealand": "NZ"}
