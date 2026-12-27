"""Explainable free-food / food-deal classifier.

Every score comes with a list of human-readable reasons. The reasons are
published with each listing and are what the tests assert on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FOODS = [
    "pizza", "pizzas", "snack", "snacks", "refreshments", "lunch", "breakfast", "brunch",
    "dinner", "supper", "bbq", "barbecue", "barbeque", "burgers", "hot dogs", "hotdogs",
    "donuts", "doughnuts", "timbits", "coffee", "tea", "hot chocolate", "cookies",
    "cupcakes", "cake", "ice cream", "popcorn", "pancakes", "waffles", "bagels",
    "sandwiches", "subs", "tacos", "burritos", "nachos", "wings", "fries", "poutine",
    "shawarma", "sushi", "dumplings", "samosas", "soup", "chili", "pasta", "curry",
    "bubble tea", "boba", "smoothies", "fruit", "treats", "baked goods", "candy",
    "chocolate", "food", "meal", "meals", "eats", "grub", "beavertails", "s'mores",
    "smores", "pie", "muffins", "croissants", "drinks", "beverages", "catering",
]
_FOOD_ALT = "|".join(sorted((re.escape(f) for f in FOODS), key=len, reverse=True))
FOOD_RE = re.compile(rf"\b({_FOOD_ALT})\b", re.I)

# "free" that is NOT part of gluten-free / sugar-free / "feel free" / "free admission" etc.
FREE_RE = re.compile(
    r"(?<![-\w])(?<!feel )(?<!toll )(?<!hands )free(?!-)(?! (?:admission|entry|event|workshop|"
    r"registration|tickets?|parking|of charge to attend|wifi|wi-fi|shipping|trial|consultation|"
    r"tutoring|skate|skating|swim|yoga|class|classes|session|sessions)\b)",
    re.I,
)

STRONG_PHRASES = [
    (r"\bfree (?:\w+ ){0,2}(?:%s)\b" % _FOOD_ALT, 3.0, "says 'free <food>'"),
    (r"\b(?:food|lunch|dinner|breakfast|snacks?|refreshments|pizza|drinks|coffee|treats|"
     r"meals?|bbq|catering)\s+(?:will\s+be\s+|is\s+|are\s+)?(?:provided|served|included|on us)\b",
     3.0, "says food is provided/served"),
    (r"\b(?:complimentary|free of charge)\b[^.]{0,40}\b(?:%s)\b" % _FOOD_ALT, 3.0,
     "complimentary food"),
    (r"\b(?:%s)\b[^.]{0,30}\b(?:free of charge|on the house|at no cost|no cost)\b" % _FOOD_ALT,
     3.0, "food at no cost"),
    (r"\bcommunity (?:lunch|dinner|breakfast|meal|soup)\b", 2.5, "community meal"),
    (r"\b(?:providing|serving|supplying|offering)\s+(?:the\s+|some\s+|a\s+|free\s+)?(?:%s)\b" % _FOOD_ALT,
     2.5, "food is being provided"),
    (r"\b(?:enjoy|grab|join us for|there will be|we'?ll have|we will have|come (?:for|get)|stop by for)\s+"
     r"(?:some\s+|a\s+|an\s+)?(?:[\w-]+\s+){0,3}(?:%s)\b" % _FOOD_ALT, 2.5, "food offered at the event"),
    (r"\b(?:soup lunch|pancake breakfast|free bbq|freebies?)\b", 1.5, "classic giveaway event"),
    (r"\bwhile (?:supplies|quantities) last\b", 1.0, "'while supplies last'"),
    (r"\bfirst \d+\s+(?:people|students|attendees)\b", 1.0, "'first N people'"),
    (r"\bgiv(?:e|ing)\s*away\b|\bgiveaway\b", 1.0, "giveaway"),
]
STRONG_RES = [(re.compile(p, re.I), w, why) for p, w, why in STRONG_PHRASES]

NEGATIVE_PHRASES = [
    (r"\bfood (?:drive|donations?)\b|\bdonate (?:non-perishable|food)\b", -4.0, "food drive (donating, not getting)"),
    (r"\bbring (?:a|your own|some) (?:snack|lunch|food|dish)\b|\bbyo[bf]?\b", -3.0, "bring your own"),
    (r"\bpotluck\b", -1.5, "potluck"),
    (r"\bbake sale\b|\bfor sale\b|\bfundraiser\b", -2.0, "selling food"),
    (r"\b(?:tickets?|admission|cover|entry)\b[^.]{0,25}\$\s?\d", -2.0, "paid ticket"),
    (r"\b(?:for|open to)\s+(?:all\s+)?(?:queen'?s\s+)?(?:staff and faculty|faculty and staff|employees)\b|"
     r"\bemployee (?:holiday |appreciation )?(?:reception|party|lunch|event)\b", -4.0, "staff-only event"),
    (r"\bhiring\b|\bjob posting\b|\bnow hiring\b|\bline cook\b", -3.0, "job posting"),
    (r"\b(?:recipe|recipes)\b", -1.0, "recipe content"),
    (r"\bfood (?:insecurity|bank)\b", -0.5, "food access resource"),
]
NEGATIVE_RES = [(re.compile(p, re.I), w, why) for p, w, why in NEGATIVE_PHRASES]

DEAL_PHRASES = [
    (r"\b\d{1,2}\s?% off\b", 2.0, "% off"),
    (r"\b(?:bogo|buy one,? get one|2 for 1|two for one|2-for-1)\b", 2.5, "buy-one-get-one"),
    (r"\bhalf[- ]price\b|\b50% off\b", 2.0, "half price"),
    (r"\bstudent (?:discount|deal|special|pricing)\b|\bwith (?:your |a )?student (?:id|card)\b", 2.0, "student discount"),
    (r"\bhappy hour\b", 1.5, "happy hour"),
    (r"\b(?:daily|weekly|lunch|dinner|late[- ]night) specials?\b", 1.5, "specials"),
    (r"\$\s?\d+(?:\.\d\d)?\s*(?:%s)\b" % _FOOD_ALT, 1.5, "cheap price on food"),
    (r"\b(?:%s)\b[^.]{0,20}(?:for|only|just)\s*\$\s?\d+(?:\.\d\d)?" % _FOOD_ALT, 1.5, "cheap price on food"),
    (r"\b(?:cheap|discount(?:ed)?|deals?|promo|coupon)\b", 0.75, "deal wording"),
]
DEAL_RES = [(re.compile(p, re.I), w, why) for p, w, why in DEAL_PHRASES]

FREE_THRESHOLD = 2.5
DEAL_THRESHOLD = 2.0


@dataclass
class Verdict:
    kind: str | None            # "free_food" | "deal" | None
    score: float
    reasons: list[str] = field(default_factory=list)
    foods: list[str] = field(default_factory=list)


def _foods(text: str) -> list[str]:
    seen: list[str] = []
    for m in FOOD_RE.finditer(text):
        f = m.group(1).lower()
        if f in ("food", "meal", "meals", "eats", "grub", "drinks", "beverages", "catering"):
            continue
        f = {"pizzas": "pizza", "snack": "snacks", "barbecue": "bbq", "barbeque": "bbq",
             "hotdogs": "hot dogs", "doughnuts": "donuts", "smores": "s'mores", "boba": "bubble tea"}.get(f, f)
        if f not in seen:
            seen.append(f)
    return seen[:6]


def classify(title: str, text: str = "") -> Verdict:
    blob = f"{title}\n{text}"
    flat = re.sub(r"\s+", " ", blob)
    if re.search(r"\bno (?:food (?:or|and) (?:drinks?|beverages?)|refreshments)\s+(?:will be |are |is )?(?:provided|served|available)\b", flat, re.I):
        return Verdict(None, 0.0, ["explicitly says food and drinks are not provided"], [])
    if re.search(r"\bno food (?:will be |is )?(?:provided|served|available)\b", flat, re.I) and not re.search(r"\b(?:free|complimentary) (?:hot |soft )?drinks?\b|\b(?:hot|soft) drinks? (?:will be )?provided\b", flat, re.I):
        return Verdict(None, 0.0, ["explicitly says food is not provided"], [])
    score = 0.0
    reasons: list[str] = []

    for rx, w, why in STRONG_RES:
        if rx.search(flat):
            score += w
            if why not in reasons:
                reasons.append(why)

    # "free" near a food word, in either order, within one sentence-ish window.
    if not any(r.startswith("says 'free") for r in reasons):
        for fm in FREE_RE.finditer(flat):
            window = flat[max(0, fm.start() - 60): fm.end() + 60]
            if FOOD_RE.search(window):
                score += 2.0
                reasons.append("'free' near a food word")
                break

    food_hits = len(FOOD_RE.findall(flat))
    if food_hits and score > 0:
        score += min(food_hits, 4) * 0.25

    for rx, w, why in NEGATIVE_RES:
        if rx.search(flat):
            score += w
            reasons.append(f"minus: {why}")

    deal = 0.0
    deal_reasons: list[str] = []
    if FOOD_RE.search(flat):
        for rx, w, why in DEAL_RES:
            if rx.search(flat):
                deal += w
                if why not in deal_reasons:
                    deal_reasons.append(why)

    foods = _foods(flat)
    if score >= FREE_THRESHOLD:
        return Verdict("free_food", round(score, 2), reasons, foods)
    if deal >= DEAL_THRESHOLD and not any("job posting" in r for r in reasons):
        return Verdict("deal", round(deal, 2), deal_reasons, foods)
    return Verdict(None, round(max(score, deal), 2), reasons + deal_reasons, foods)


CAMPUS_WORDS = re.compile(
    r"\b(?:queen'?s|jduc|john deutsch|mitchell hall|stauffer|douglas library|ARC|athletics and recreation|"
    r"stirling|dunning|mackintosh[- ]corry|mac[- ]corry|kingston hall|goodes|biosciences|botterell|"
    r"beamish[- ]munro|ilc|integrated learning|chernoff|jeffery hall|ellis hall|watson hall|"
    r"duncan mcarthur|west campus|leonard hall|ban righ|union gallery|the brew|quic|"
    r"walter light|nicol hall|humphrey hall|harrison[- ]lecaine|theological hall|grant hall|"
    r"summerhill|agnes etherington|isabel|tea room|clark hall|ceilidh|main campus|on campus|"
    r"dupuis|etherington|richardson|miller hall|kinesiology|gordon hall|robert sutherland|"
    r"rose hall|queens centre|queen'?s centre|lazaridis|ellis|chown|victoria hall|"
    r"jean royce|morris hall|brant house|leggett|watts|endaayaan|tkon)\b",
    re.I,
)


def looks_on_campus(*texts: str) -> bool:
    return any(t and CAMPUS_WORDS.search(t) for t in texts)
