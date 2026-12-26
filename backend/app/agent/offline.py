"""A rule-based brain: keyword and pattern matching, no model calls.

It exists for three reasons: the app runs without credentials, tests and CI are
deterministic, and every model step has something to fall back to. It is also the
baseline the eval compares the model against. It understands explicit constraints
("automatic SUV under 25k, max 80,000 km") and nothing subtler than that.
"""

import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from app.agent.schemas import (
    FilterContext,
    FilterExtraction,
    ListingReport,
    RankContext,
    RankedPick,
    Ranking,
    ReportContext,
    TurnContext,
    TurnDecision,
)
from app.listings.filters import RANGES, SearchFilters, describe
from app.listings.models import BODY_TYPES, FUEL_TYPES, Facets, Listing, eur, km

# ------------------------------------------------------------------ vocabulary

_NUM = r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)"
_THOUSAND = r"(k|tsd|thousand|grand)?"
# What comes right after one of these is rejected: "no diesel", "petrol instead of electric".
_NEGATION = re.compile(
    r"\b(?:no|not|without|except|avoid|never|don'?t want|anything but|instead of|rather than)"
    r"(?:\s+(?:a|an|any|the))?\s*$"
)

_BODY_WORDS: dict[str, tuple[str, ...]] = {
    "suv": ("suv", "suvs", "crossover", "off-roader", "offroader"),
    "estate": ("estate", "wagon", "station wagon", "kombi", "touring", "avant"),
    "hatchback": ("hatchback", "hatch", "compact car", "small car", "city car"),
    "sedan": ("sedan", "saloon", "limousine"),
    "coupe": ("coupe", "coupé"),
    "convertible": ("convertible", "cabrio", "cabriolet", "roadster", "soft-top"),
    "van": ("van", "minivan", "mpv", "people carrier", "people mover"),
}
_FUEL_WORDS: dict[str, tuple[str, ...]] = {
    "plug_in_hybrid": ("plug-in hybrid", "plug in hybrid", "plug-in", "phev"),
    "electric": ("electric", "ev", "bev", "battery electric", "fully electric"),
    "hybrid": ("hybrid",),
    "diesel": ("diesel", "tdi"),
    "petrol": ("petrol", "gasoline", "benzin"),
}
_FEATURE_WORDS: dict[str, tuple[str, ...]] = {
    "navigation": ("navigation", "sat nav", "satnav", "navi", "gps"),
    "heated_seats": ("heated seats", "heated seat", "seat heating"),
    "parking_sensors": ("parking sensors", "park sensors", "pdc"),
    "rear_camera": ("rear camera", "reversing camera", "backup camera", "rear view camera"),
    "adaptive_cruise": ("adaptive cruise", "acc", "distance control"),
    "carplay": ("carplay", "android auto"),
    "led_headlights": ("led headlights", "led lights", "led"),
    "panoramic_roof": ("panoramic roof", "pano roof", "panorama roof", "sunroof", "glass roof"),
    "leather_seats": ("leather seats", "leather interior", "leather"),
    "tow_bar": ("tow bar", "towbar", "tow hitch", "trailer hitch", "towing hitch"),
    "keyless_entry": ("keyless",),
    "lane_assist": ("lane assist", "lane keeping"),
    "heat_pump": ("heat pump",),
    "isofix": ("isofix",),
}
# Body-style suffixes of model names: "Octavia" should find the "Octavia Combi".
_BODY_SUFFIX = re.compile(
    r"\s+(?:variant|sportback|avant|coup[eé]|touring sports|touring|estate|sports tourer"
    r"|turnier|combi|e-tron)$",
    re.IGNORECASE,
)

# Seats that are not about how many the car has: "two child seats", "the rear seats".
_OTHER_SEATS = r"(?<!child )(?<!car )(?<!baby )(?<!booster )(?<!rear )(?<!back )(?<!front )"

# What the buyer calls a constraint when taking it back ("forget the budget").
_FIELD_NOUNS: dict[str, tuple[str, ...]] = {
    "budget|price limit|price cap|price": ("price_min_eur", "price_max_eur"),
    "mileage limit|mileage|kilometres|kilometers": ("mileage_max_km",),
    "fuel type|fuel|engine type": ("fuel_types",),
    "gearbox|transmission": ("transmission",),
    "body type|body style|body": ("body_types",),
    "brand|make|manufacturer": ("makes", "models"),
    "model": ("models",),
    "city|location|region|area": ("cities",),
    "age limit|age|year": ("year_min", "year_max"),
    "range requirement|range": ("electric_range_min_km",),
    "equipment|extras|features": ("features",),
    "seller type|seller": ("seller_type",),
    "power|horsepower": ("power_min_kw",),
    rf"seat count|number of seats|{_OTHER_SEATS}seats": ("seats_min",),
}
# "Don't forget the budget" keeps it.
_KEPT = r"(?<!n['’]t\s)(?<!nt\s)(?<!not\s)(?<!never\s)"
_DROP_TEMPLATES = (
    _KEPT + r"\b(?:forget|drop|remove|ignore|skip|scrap|never mind|nevermind)\s+(?:about\s+)?"
    r"(?:the\s+|my\s+|that\s+)?(?:min(?:imum)?\s+|max(?:imum)?\s+)?(?:{noun})\b(?!\s+to\b)",
    r"\bany\s+(?:{noun})\b",
    r"\bno\s+(?:{noun})\s+(?:limit|restriction|requirement|preference)\b",
    r"\b(?:{noun})\s+(?:(?:does|do)\s*n[o']?t|doesnt|dont|(?:is|are)\s*n[o']?t|is not|are not"
    r"|does not|do not)\s+(?:matter|important)\b",
    r"\b(?:do\s*n[o']?t|do not)\s+care\s+about\s+(?:the\s+)?(?:{noun})\b",
)
_ANYWHERE = re.compile(r"\b(?:anywhere|all of germany|whole of germany|nationwide)\b")
_ADDITIVE = re.compile(r"\b(?:too|also|as well|in addition|additionally)\b")
_LIST_FIELDS = ("makes", "models", "body_types", "fuel_types", "features", "cities")

_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
_NUMBER_WORDS |= {"nine": 9}
_COUNT = rf"(\d|{'|'.join(_NUMBER_WORDS)})"
# How many people the car has to carry: "a family of four", "the five of us".
_HEAD_COUNT = (rf"\b(?:family|household)\s+of\s+{_COUNT}\b", rf"\b{_COUNT}\s+of\s+us\b")
# Two ways of taking the seats back, beyond "forget the seats". "The seats are not a
# priority" says they do not matter. "We don't need that many seats" says fewer will do,
# and fewer than what only the whole conversation can tell. Child seats, the rear seats,
# a "no" about what the seats are like and the brand ("a Seat Leon") are neither.
_NOT = r"(?:no|not|never|(?:do|does|did|is|are|was|were|would|should|need|wo|ca)n['’]?t)"
_WORD = r"(?:\s+(?!(?:and|but|with|plus)\b)[^\s,.;!?]+)"
_SEATS = rf"{_OTHER_SEATS}(?:seats|seaters?|seating)"
_NOT_NEEDING = rf"{_NOT}{_WORD}?\s+(?:need|want|require)\w*\s+"
_SEATS_DO_NOT_MATTER = re.compile(
    rf"\b(?:{_NOT_NEEDING}(?:(?:the|any)\s+)?{_SEATS}"
    rf"|{_SEATS}{_WORD}{{0,2}}?\s+{_NOT}{_WORD}{{0,2}}?\s+"
    r"(?:priority|important|needed|necessary|required|essential|must|matter)"
    rf"|{_SEATS}{_WORD}{{0,2}}?\s+(?:unimportant|irrelevant|optional)"
    r"|no\s+seat(?:s|ing)?\s+(?:count\s+)?(?:requirement|limit|minimum|restriction|preference)"
    r")\b"
)
_MANY = r"(?:that|this|so|as|those|these|more|extra|additional|many|much|a\s+lot\s+of|lots\s+of)"
_FEWER_SEATS = re.compile(
    rf"\b(?:{_NOT_NEEDING}(?:(?:an?\s+|the\s+)?(?:car|vehicle|one)\s+with\s+)?"
    rf"(?:(?:the|all|any)\s+)*(?:{_MANY}\s+)+{_SEATS}"
    rf"|(?:{_NOT}\s+(?:that|so)|too)\s+many\s+{_SEATS}"
    rf"|(?:fewer|less)\s+{_SEATS})\b"
)
# "The car is just for me" ends a head count the same way: how many seats one person
# wants is for the whole conversation to tell. "Just me and my wife" is more than one
# person, "maybe it's just me, but" is not about the car, and neither is "the report is
# just for me".
_ONLY = r"(?:just|only|solely)"
_ME = r"(?:me|myself|one\s+person)\b(?!\s*&|\s+(?:and|plus|with|or|to)\b)"
_CAR = r"\b(?:car|vehicle|one|it)"
_JUST_FOR_ME = re.compile(
    rf"\b(?:car|vehicle)\s+{_ONLY}\s+for\s+{_ME}"
    rf"|{_CAR}(?:['’]?s|['’]ll\s+be|\s+(?:is|was|(?:will|would|should)\s+be))\s+"
    rf"(?:(?:now|really|actually)\s+)?(?:{_ONLY}\s+for\s+{_ME}|for\s+{_ME}\s+(?:alone|only)\b)"
    rf"|{_CAR}(?:['’]ll|['’]d|\s+will|\s+would)\s+{_ONLY}\s+be\s+for\s+{_ME}"
    rf"|\b{_ONLY}\s+{_ME}\s+(?:now|from\s+now\s+on|these\s+days|any\s?more|alone|driving"
    r"|in\s+the\s+car)\b"
)
# A number of seats the buyer does not want: "we don't need 7 seats", "7 seats is too
# many". Like "not that many seats" it says fewer will do, without saying how many.
# "Forget the 7 seats" takes the seats back altogether, and "5 seats are not enough"
# asks for more than five. "Number 2 doesn't have 7 seats" is about a car shown, and
# "don't forget the 7 seats" keeps them.
_SEAT_NUMBER = rf"\b{_COUNT}\s*[- ]?\s*(?:seats?|seater|people|persons|passengers)\b"
_THE = r"(?:(?:a|an|the|all|any|that|those|these|my|our|full)\s+)*$"
_TO_HAVE = r"to\s+(?:be|have|seat|carry|fit|get|buy|pay\s+for)\s+"
_UNWANTED_BEFORE = re.compile(
    rf"(?:\b{_NOT}{_WORD}?\s+(?:(?:need|want|require)\w*\s+(?:{_TO_HAVE})?|have\s+{_TO_HAVE})"
    r"|\bno\s+need\s+for\s+"
    r"|(?<!why\s)(?<!has\s)(?<!have\s)(?<!had\s)(?<!got\s)\b(?:no|not|aren['’]?t)\s+)"
    r"(?:(?:room|space|seating|seats|(?:(?:an?|the)\s+)?(?:car|van|vehicle|one)|something)"
    rf"\s+(?:for|with)\s+)?{_THE}"
)
_IS = r"\s*(?:(?:is|are|was|were|will|would|might|may|seems?|sounds?)\s+)?(?:be\s+)?"
_UNWANTED_AFTER = re.compile(
    rf"{_IS}(?:{_NOT}\s+(?:be\s+)?(?:really\s+)?"
    r"(?:needed|necessary|required|essential|a\s+must|important|a\s+priority)"
    r"|too\s+(?:many|much|big|large)|unnecessary|overkill)\b"
)
_TOO_FEW_AFTER = re.compile(
    rf"{_IS}(?:{_NOT}\s+(?:be\s+)?(?:quite\s+|really\s+)?enough|too\s+(?:few|little))\b"
)
_TAKEN_BACK_BEFORE = re.compile(
    rf"{_KEPT}\b(?:forget|drop|skip|scrap|remove|ditch)\s+(?:about\s+)?{_THE}"
)
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "1st": 1, "2nd": 2}
_ORDINALS |= {"3rd": 3, "4th": 4, "5th": 5}

_END = re.compile(
    r"^\s*(?:ok(?:ay)?[,.! ]*)?(?:(?:thanks?|thank you)[,.! ]*)?"
    r"(?:end|quit|exit|stop|bye|goodbye|done|i'?m done|that'?s (?:all|it)|no,? thanks?)[\s.!]*$"
)
_INSPECT_INTENT = re.compile(
    r"\b(?:details?|more (?:about|on|info)|tell me|show me|look at|inspect|check out"
    r"|what about|how about|interested in|open|view)\b"
)
# Model names that are also everyday words only count when their brand is named too.
_AMBIGUOUS_MODELS = {"focus", "born", "cabrio", "500"}
# Brand names that are also everyday words must be capitalised to count.
_AMBIGUOUS_MAKES = {"seat", "mini"}
_GREETING = re.compile(r"^\s*(?:hi|hello|hey|hallo|good (?:morning|afternoon|evening))\b[\s.!,]*$")
_CAR_TOPIC = re.compile(
    r"\b(?:car|cars|auto|vehicle|drive|driving|buy|buying|listing|listings|dealer|mileage"
    r"|engine|commut\w*|family|kids|budget|price|lease|leasing|insurance|reliab\w*)\b"
)


def _number(raw: str, suffix: str | None) -> int:
    grouped = re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw)
    value = float(re.sub(r"[.,]", "", raw)) if grouped else float(raw.replace(",", "."))
    if suffix:
        value *= 1000
    return round(value)


def _count(raw: str) -> int:
    return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]


class _Scanner:
    """Finds patterns in a message and blanks them out so numbers are read only once."""

    def __init__(self, text: str) -> None:
        self.original = text
        self.text = text.lower()

    def take(self, pattern: str, group: int = 0) -> re.Match[str] | None:
        """Find a pattern and blank it out, or only one of its groups."""
        match = re.search(pattern, self.text)
        if match:
            start, end = match.span(group)
            self.text = self.text[:start] + " " * (end - start) + self.text[end:]
        return match

    def _find(self, phrase: str) -> re.Match[str] | None:
        return re.search(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", self.text)

    def has_word(self, phrase: str) -> tuple[bool, bool]:
        """Return (found, negated) for a whole-word phrase."""
        match = self._find(phrase)
        if not match:
            return False, False
        return True, bool(_NEGATION.search(self.text[: match.start()]))

    def state(self, *phrases: str) -> bool | None:
        """True if any phrase is asked for, False if only rejected, None if absent."""
        states = [negated for found, negated in map(self.has_word, phrases) if found]
        if not states:
            return None
        return not all(states)

    def remove_word(self, phrase: str) -> None:
        while match := self._find(phrase):
            start, end = match.span()
            self.text = self.text[:start] + " " * (end - start) + self.text[end:]

    def is_capitalised(self, phrase: str) -> bool:
        match = self._find(phrase)
        return bool(match) and self.original[match.start()].isupper()


def parse_preferences(text: str, facets: Facets, today: date) -> tuple[dict[str, Any], dict]:
    """Extract explicit constraints from one message.

    Returns (hard, soft): `hard` holds only the filter fields the message mentions;
    `soft` holds defaults implied by usage words ("family car"), which apply only
    when the buyer never names the same thing explicitly.
    """
    scan = _Scanner(text)
    hard: dict[str, Any] = {}
    soft: dict[str, Any] = {}

    # --- numbers with units, most specific first -----------------------------
    if (m := scan.take(rf"(?:range|reichweite)\D{{0,25}}?{_NUM}\s*{_THOUSAND}\s*km")) or (
        m := scan.take(rf"{_NUM}\s*{_THOUSAND}\s*km\s*(?:of\s+)?(?:electric\s+)?range")
    ):
        hard["electric_range_min_km"] = _number(m[1], m[2])

    if m := scan.take(rf"{_NUM}\s*(k|tsd|t)?\s*(?:km\b|kilomet\w*|tkm\b)"):
        hard["mileage_max_km"] = _number(m[1], m[2])

    if m := scan.take(rf"{_NUM}\s*(ps|hp|bhp|horsepower|kw)\b"):
        value = _number(m[1], None)
        hard["power_min_kw"] = value if m[2] == "kw" else round(value * 0.7355)

    # Every number of seats is read: "we don't need 7 seats, 5 seats are enough" asks
    # for five, and a number the buyer does not want is no requirement.
    unwanted_seats = seats_taken_back = False
    too_few: int | None = None
    while m := scan.take(_SEAT_NUMBER):
        # The words next to the number decide, so a long message stays quick to read.
        before = scan.text[max(0, m.start() - 80) : m.start()]
        after = scan.text[m.end() : m.end() + 40]
        if _TAKEN_BACK_BEFORE.search(before):
            seats_taken_back = True
        elif _UNWANTED_BEFORE.search(before) or _UNWANTED_AFTER.match(after):
            unwanted_seats = True
        elif _TOO_FEW_AFTER.match(after):
            too_few = _count(m[1])
        elif "seats_min" not in hard:
            hard["seats_min"] = _count(m[1])
    if too_few is not None:
        hard.setdefault("seats_min", too_few + 1)
    # A head count asks for as many seats unless the buyer states a number of seats
    # themselves. Only the number is taken, so that "family" stays a usage hint.
    for pattern in _HEAD_COUNT:
        if m := scan.take(pattern, group=1):
            soft["seats_min"] = _count(m[1])
            break

    # --- model year ----------------------------------------------------------
    if m := scan.take(
        r"(?:max(?:imum)?|at most|no more than|under|less than)\s+(\d{1,2})\s+years?"
    ):
        hard["year_min"] = today.year - int(m[1])
    if m := scan.take(r"(?:after|newer than|built after)\s+((?:19|20)\d{2})\b"):
        hard["year_min"] = int(m[1]) + 1
    year_from = r"(?:from|since|not older than|year)\s+((?:19|20)\d{2})\b"
    if (m := scan.take(year_from)) or (
        m := scan.take(r"\b((?:19|20)\d{2})\s*(?:or|and)\s*(?:newer|later|younger|up)\b")
    ):
        hard["year_min"] = int(m[1])
    if m := scan.take(r"(?:before|older than|until)\s+((?:19|20)\d{2})\b"):
        hard["year_max"] = int(m[1])
    # A bare year is not a price: remove it so "2019 Golf under 20000" reads correctly.
    while scan.take(r"\b(?:19|20)\d{2}\b(?!\s*(?:€|eur|k\b))"):
        pass

    # --- price ---------------------------------------------------------------
    cur = r"(?:€|eur(?:o|os)?\b)"
    if m := scan.take(
        rf"(?:between\s+)?€?\s*{_NUM}\s*{_THOUSAND}\s*{cur}?\s*(?:and|to|-|–)\s*"
        rf"€?\s*{_NUM}\s*{_THOUSAND}\s*{cur}?"
    ):
        low, high = _number(m[1], m[2]), _number(m[3], m[4])
        if m[4] and not m[2] and low < 1000:
            low *= 1000  # "15-20k" means 15,000 to 20,000
        if high >= 500:
            hard["price_min_eur"], hard["price_max_eur"] = sorted((low, high))
    elif m := scan.take(
        r"(?:under|below|max(?:imum)?|up to|at most|no more than|less than|cheaper than"
        r"|not over|within|budget(?:\s+(?:is|of|to|at))?)\s*(?:of\s+)?"
        r"(?:about\s+|around\s+|roughly\s+)?"
        rf"€?\s*{_NUM}\s*{_THOUSAND}"
    ):
        if (value := _number(m[1], m[2])) >= 500:
            hard["price_max_eur"] = value
    elif m := scan.take(
        rf"(?:around|about|roughly|approx\w*|circa|ca\.?)\s*€?\s*{_NUM}\s*{_THOUSAND}"
    ):
        if (value := _number(m[1], m[2])) >= 500:
            hard["price_max_eur"] = int(round(value * 1.1, -2))
    elif m := scan.take(
        rf"(?:over|above|more than|at least|min(?:imum)?)\s*€\s*{_NUM}\s*{_THOUSAND}"
    ):
        hard["price_min_eur"] = _number(m[1], m[2])
    elif m := scan.take(rf"€\s*{_NUM}\s*{_THOUSAND}") or scan.take(
        rf"{_NUM}\s*{_THOUSAND}\s*{cur}"
    ):
        if (value := _number(m[1], m[2])) >= 500:
            hard["price_max_eur"] = value
    elif m := scan.take(rf"\b{_NUM}\s*(k|grand)\b"):
        hard["price_max_eur"] = _number(m[1], m[2])

    # --- vocabulary ----------------------------------------------------------
    bodies = _matching(scan, _BODY_WORDS)
    if bodies:
        hard["body_types"] = bodies
    elif unwanted := _matching(scan, _BODY_WORDS, negated=True):
        hard["body_types"] = [body for body in BODY_TYPES if body not in unwanted]

    fuels, excluded = [], []
    for fuel, words in _FUEL_WORDS.items():
        for word in words:
            found, negated = scan.has_word(word)
            if found:
                (excluded if negated else fuels).append(fuel)
                # "plug-in hybrid" must not also count as "hybrid".
                scan.remove_word(word)
                break
    if fuels:
        hard["fuel_types"] = fuels
    elif excluded:
        hard["fuel_types"] = [f for f in FUEL_TYPES if f not in excluded]

    wants_automatic = scan.state("automatic", "dsg", "auto gearbox", "automatic gearbox")
    wants_manual = scan.state("manual", "stick shift", "manual gearbox")
    if wants_automatic or wants_manual is False:
        hard["transmission"] = "automatic"
    elif wants_manual or wants_automatic is False:
        hard["transmission"] = "manual"

    if scan.state(
        "awd", "4x4", "4wd", "all-wheel drive", "all wheel drive", "four-wheel drive",
        "quattro", "xdrive", "4matic", "4motion",
    ):  # fmt: skip
        hard["drivetrain"] = "awd"

    features = _matching(scan, _FEATURE_WORDS, remove=True)
    if features:
        hard["features"] = features
    # Read here, before "no seat requirement" is taken for a rejection of the brand.
    seats_do_not_matter = seats_taken_back or bool(_SEATS_DO_NOT_MATTER.search(scan.text))
    fewer_seats = unwanted_seats or bool(
        _FEWER_SEATS.search(scan.text) or _JUST_FOR_ME.search(scan.text)
    )

    if re.search(r"\b(?:from a dealer|dealer only|dealers only|dealership)\b", scan.text):
        hard["seller_type"] = "dealer"
    elif re.search(r"\bprivate (?:seller|sale|party)\b", scan.text):
        hard["seller_type"] = "private"
    if re.search(r"\b(?:accident[- ]free|no accidents?|unfallfrei)\b", scan.text):
        hard["accident_free_only"] = True
    if re.search(r"\b(?:one|1|single|first)[- ]owner\b", scan.text):
        hard["owners_max"] = 1
    elif m := re.search(
        r"\b(?:max(?:imum)?|at most)\s+(\d)\s+(?:previous\s+)?owners?\b", scan.text
    ):
        hard["owners_max"] = int(m[1])

    if re.search(r"\b(?:cheapest|lowest price)\b", scan.text):
        hard["sort_by"] = "price_asc"
    elif re.search(r"\b(?:lowest|least) mileage\b", scan.text):
        hard["sort_by"] = "mileage_asc"
    elif re.search(r"\bnewest\b", scan.text):
        hard["sort_by"] = "year_desc"

    # --- inventory vocabulary: brands, models, cities ------------------------
    aliases = {"vw": "Volkswagen", "mercedes": "Mercedes-Benz", "benz": "Mercedes-Benz"}
    brand_words = {make.lower(): make for make in facets.makes} | aliases
    makes: list[str] = []
    for word, make in brand_words.items():
        found, rejected = scan.has_word(word)
        if rejected:
            # Blanked out, so that the rejection also reaches the model named after it:
            # "a Superb instead of a VW Golf".
            scan.remove_word(word)
        elif (
            found
            and make not in makes
            and (word not in _AMBIGUOUS_MAKES or scan.is_capitalised(word))
        ):
            makes.append(make)
    if makes:
        hard["makes"] = makes

    scope = makes or list(facets.makes)
    all_models = sorted(
        {m for make in scope for m in facets.makes.get(make, [])}, key=lambda m: (len(m), m)
    )
    # Every model answers to its full name and to its family name without the body
    # style: "Octavia" finds the "Octavia Combi", "Golf" finds "Golf" and "Golf Variant".
    families: dict[str, set[str]] = {}
    for model in all_models:
        families.setdefault(model.lower(), set()).add(model)
        families.setdefault(_BODY_SUFFIX.sub("", model).lower(), set()).add(model)
    found_models: set[str] = set()
    for name in sorted(families, key=lambda n: (-len(n), n)):  # longest names first
        needs_brand = len(name) < 3 or name.replace(" ", "").isdigit() or name in _AMBIGUOUS_MODELS
        if needs_brand and not makes:
            continue
        spelled = re.escape(name).replace(r"\-", "[- ]?")  # "c class" for "C-Class"
        match = scan.take(rf"(?<![\w-]){spelled}(?![\w-])")
        if match and not _NEGATION.search(scan.text[: match.start()]):
            found_models |= families[name]
    if found_models:
        hard["models"] = sorted(found_models)

    cities = [city for city in facets.cities if scan.has_word(city.lower()) == (True, False)]
    if cities:
        hard["cities"] = cities

    # --- usage hints ---------------------------------------------------------
    if re.search(r"\b(?:family|kids|children|pram|stroller)\b", scan.text):
        soft["body_types"] = ["estate", "suv", "van"]

    # --- constraints the buyer takes back ("forget the budget", "any fuel") ---
    # A value stated in the same message wins: "drop the budget to 20k" sets a budget.
    dropped = _dropped_fields(scan.text)
    if fewer_seats and not seats_do_not_matter and "seats_min" not in dropped:
        # The rules drop the seats. The empty default tells settle_seats that this
        # was "fewer" or "just for me", which a brain may read as fewer than a car just
        # shown, or as a small car.
        soft["seats_min"] = None
    if fewer_seats or seats_do_not_matter:
        dropped.append("seats_min")
    for field in dropped:
        hard.setdefault(
            field, SearchFilters.model_fields[field].get_default(call_default_factory=True)
        )

    return hard, soft


def settle_seats(asked: int | None, messages: list[str], facets: Facets, today: date) -> int | None:
    """The minimum number of seats: what a brain asked for, held to what the buyer said.

    Where the buyer was plain, their words decide and not the brain:
    - seats they took back stay out, until they speak of seats or of how many people
      there are again;
    - a head count ("a family of four") is the number of seats when the brain leaves
      the seats out.
    A number of seats the buyer stated, "fewer seats" without saying how many, and
    "the car is just for me" are for the brain to read: its answer stands.
    """
    people: int | None = None
    stated = taken_back = False
    for message in messages:
        hard, soft = parse_preferences(message, facets, today)
        if "seats_min" in hard:
            stated = hard["seats_min"] is not None
            fewer = "seats_min" in soft and soft["seats_min"] is None
            taken_back = not stated and not fewer
            if not stated:
                people = None
        elif "seats_min" in soft and not stated:
            people, taken_back = soft["seats_min"], False
    if taken_back:
        return None
    return asked if asked is not None or stated else people


def _dropped_fields(text: str) -> list[str]:
    dropped: list[str] = []
    for nouns, fields in _FIELD_NOUNS.items():
        if any(re.search(template.format(noun=nouns), text) for template in _DROP_TEMPLATES):
            dropped += fields
    if _ANYWHERE.search(text):
        dropped.append("cities")
    return dropped


def _matching(
    scan: _Scanner,
    vocabulary: dict[str, tuple[str, ...]],
    *,
    remove: bool = False,
    negated: bool = False,
) -> list[str]:
    """Entries the message asks for — or, with `negated`, the ones it only rejects."""
    found = []
    for key, words in vocabulary.items():
        hits = [word for word in words if scan.has_word(word)[0]]
        wanted = any(scan.has_word(word) == (True, False) for word in hits)
        if hits and wanted != negated:
            found.append(key)
        if remove:
            # "heated seats" must not later be read as the brand SEAT.
            for word in hits:
                scan.remove_word(word)
    return found


def _unwanted_features(text: str) -> list[str]:
    """Equipment a message only rejects: "without the tow bar"."""
    return _matching(_Scanner(text), _FEATURE_WORDS, negated=True)


def merge_preferences(messages: list[str], facets: Facets, today: date) -> SearchFilters:
    """Combine every message: later statements override earlier ones, per field."""
    hard: dict[str, Any] = {}
    soft: dict[str, Any] = {}
    for message in messages:
        message_hard, message_soft = parse_preferences(message, facets, today)
        # "diesel is fine too" widens the earlier choice instead of replacing it, and
        # equipment wishes always add up. An emptied list means "taken back".
        additive = bool(_ADDITIVE.search(message.lower()))
        for field in _LIST_FIELDS:
            new, old = message_hard.get(field), hard.get(field)
            if new and old and (additive or field == "features"):
                message_hard[field] = list(dict.fromkeys([*old, *new]))
        # Because they add up, an equipment wish only goes away when the buyer rejects
        # it: "without the tow bar", "navigation instead of leather seats".
        if unwanted := _unwanted_features(message):
            wishes = message_hard.get("features", hard.get("features", []))
            message_hard["features"] = [wish for wish in wishes if wish not in unwanted]
        hard.update(message_hard)
        # A new bound that contradicts the older end of its range replaces that end:
        # "between 20k and 30k", then "under 15k" means up to 15k, not 15k to 20k.
        for low, high in RANGES:
            stated = [end for end in (low, high) if message_hard.get(end) is not None]
            floor, ceiling = hard.get(low), hard.get(high)
            if len(stated) == 1 and floor is not None and ceiling is not None and floor > ceiling:
                del hard[high if stated == [low] else low]
        # A head count given after the seats were taken back counts again.
        again = message_soft.get("seats_min") is not None and "seats_min" not in message_hard
        if again and hard.get("seats_min", 0) is None:
            del hard["seats_min"]
        soft.update(message_soft)
    return SearchFilters.model_validate({**soft, **hard})


_NEED_PREFIX = {
    "makes": "Brand",
    "models": "Model",
    "body_types": "Body type",
    "fuel_types": "Fuel",
    "transmission": "Gearbox",
    "drivetrain": "Drivetrain",
    "price_max_eur": "Budget",
    "price_min_eur": "Budget",
    "year_min": "Year",
    "year_max": "Year",
    "mileage_max_km": "Mileage",
    "power_min_kw": "Power",
    "seats_min": "Seats",
    "electric_range_min_km": "Electric range",
    "features": "Must have",
    "seller_type": "Seller",
    "accident_free_only": "History",
    "owners_max": "History",
    "cities": "Location",
}


def needs_from_filters(filters: SearchFilters) -> list[str]:
    return [
        f"{_NEED_PREFIX[chip.key]}: {chip.label.removesuffix(' gearbox')}"
        for chip in describe(filters)
    ]


def find_listing_reference(text: str, shown: list[Listing]) -> int | None:
    """Work out which on-screen listing a message refers to (1-based), if any."""
    low = text.lower()
    number: int | None = None
    if (m := re.search(r"(?:#|\bno\.?|\bnumber|\blisting|\boption|\bcar)\s*(\d{1,2})\b", low)) or (
        m := re.fullmatch(r"\s*(\d)\s*[.!]?\s*", low)
    ):
        number = int(m[1])
    elif m := re.search(
        rf"\b({'|'.join(_ORDINALS)})\s+(?:one|listing|car|option|result)\b", low
    ) or (_INSPECT_INTENT.search(low) and re.search(rf"\b({'|'.join(_ORDINALS)})\b", low)):
        number = _ORDINALS[m[1]]
    elif re.search(r"\blast (?:one|listing|car|option|result)\b", low):
        number = len(shown)
    elif _INSPECT_INTENT.search(low) and len(shown) == 1:
        number = 1
    elif _INSPECT_INTENT.search(low):
        for attribute in ("model", "make"):
            hits = [
                index
                for index, listing in enumerate(shown, start=1)
                if re.search(rf"(?<![\w-]){re.escape(getattr(listing, attribute).lower())}\b", low)
            ]
            if len(hits) == 1:
                number = hits[0]
                break
    return number if number is not None and 1 <= number <= len(shown) else None


# ------------------------------------------------------------------------ brain


class OfflineBrain:
    name = "offline-rules"

    def __init__(self, facets: Callable[[], Awaitable[Facets]]) -> None:
        self._facets = facets

    async def decide(self, ctx: TurnContext) -> TurnDecision:
        latest = ctx.user_messages[-1] if ctx.user_messages else ""
        low = latest.lower().strip()
        facets = await self._facets()
        today = date.today()

        if _END.match(low):
            return TurnDecision(
                action="end_conversation",
                needs=ctx.needs,
                listing_number=None,
                reply=(
                    "Good luck with the purchase — start a new chat any time you want "
                    "to search again."
                ),
            )

        if ctx.shown and (number := find_listing_reference(latest, ctx.shown)):
            return TurnDecision(
                action="inspect_listing",
                needs=ctx.needs,
                listing_number=number,
                reply=f"Taking a closer look at number {number}.",
            )

        latest_hard, latest_soft = parse_preferences(latest, facets, today)
        merged = merge_preferences(ctx.user_messages, facets, today)
        needs = needs_from_filters(merged)

        if not latest_hard and not latest_soft and not _unwanted_features(latest):
            if _GREETING.match(low) or _CAR_TOPIC.search(low) or "?" in low:
                return TurnDecision(
                    action="ask_user",
                    needs=needs or ctx.needs,
                    listing_number=None,
                    reply=(
                        "I'm running in offline mode, so I only understand concrete search "
                        "criteria. Tell me things like your budget, body type, fuel, gearbox, "
                        "maximum mileage or a brand — for example “automatic SUV under "
                        "€25,000 with less than 80,000 km”."
                    ),
                )
            return TurnDecision(
                action="off_topic",
                needs=needs or ctx.needs,
                listing_number=None,
                reply=(
                    "I can only help with finding a car in this inventory. "
                    "What are you looking for — budget, body type, fuel?"
                ),
            )

        has_budget = merged.price_max_eur is not None
        enough = has_budget or len(describe(merged)) >= 2 or len(ctx.user_messages) >= 2
        if not enough:
            return TurnDecision(
                action="ask_user",
                needs=needs,
                listing_number=None,
                reply="Noted. What is your budget, and is there anything else that matters — "
                "gearbox, fuel, maximum mileage?",
            )
        return TurnDecision(
            action="search",
            needs=needs,
            listing_number=None,
            reply="Searching the inventory with those criteria.",
        )

    async def extract_filters(self, ctx: FilterContext) -> FilterExtraction:
        merged = merge_preferences(ctx.user_messages, ctx.facets, ctx.today)
        return FilterExtraction.from_filters(merged)

    async def rank(self, ctx: RankContext) -> Ranking:
        picks = [
            RankedPick(listing_id=listing.id, reason=_reason(listing, ctx.filters))
            for listing in ctx.candidates[: ctx.limit]
        ]
        plural = "listing matches" if ctx.total == 1 else "listings match"
        order = {
            "best_match": "the best overall value (price, mileage and age combined)",
            "price_asc": "the cheapest",
            "price_desc": "the most expensive",
            "mileage_asc": "the lowest mileage",
            "year_desc": "the newest",
            "newest_listed": "the most recently listed",
        }[ctx.filters.sort_by]
        return Ranking(
            summary=f"{ctx.total} {plural} your criteria. These are {order}.",
            picks=picks,
        )

    async def report(self, ctx: ReportContext) -> ListingReport:
        listing, facts = ctx.listing, ctx.facts
        balance = len(facts.strengths) - len(facts.concerns)
        tone = (
            "looks like a solid candidate"
            if balance > 0
            else "has as many question marks as plus points"
            if balance == 0
            else "needs a careful look before you commit"
        )
        gaps = list(facts.gaps)
        if ctx.evidence:
            gaps.append(
                "Offline mode does not interpret web results — the sources below are "
                "listed for you to read, not summarised"
            )
        return ListingReport(
            verdict=(
                f"On the data available, this {listing.make} {listing.model} {tone}: "
                f"{eur(listing.price_eur)} for a {listing.year} car with {km(listing.mileage_km)}."
            ),
            strengths=facts.strengths,
            concerns=facts.concerns,
            known_issues=[],
            questions_for_seller=_seller_questions(listing),
            evidence_gaps=gaps,
        )


def _reason(listing: Listing, filters: SearchFilters) -> str:
    notes = []
    if filters.price_max_eur is not None and listing.price_eur <= filters.price_max_eur:
        notes.append(f"{eur(filters.price_max_eur - listing.price_eur)} under your budget")
    notes.append(f"{km(listing.mileage_km)} on the clock")
    if listing.owners == 1:
        notes.append("one previous owner")
    if not listing.accident_free:
        notes.append("has repaired accident damage")
    text = ", ".join(notes)
    return text[0].upper() + text[1:] + "."


def _seller_questions(listing: Listing) -> list[str]:
    questions = [
        "Is the service history complete, and when was the last service?",
        "When is the next main inspection (HU) due?",
    ]
    if not listing.accident_free:
        questions.append("What was damaged in the accident, and who repaired it?")
    if listing.fuel_type in ("electric", "plug_in_hybrid"):
        questions.append("Is there a battery health (SoH) certificate?")
    if listing.fuel_type == "diesel":
        questions.append(
            "Which emissions standard does it meet, and is the particulate filter fine?"
        )
    if listing.seller_type == "private":
        questions.append("Why is the car being sold?")
    if listing.mileage_km > 100_000 and listing.fuel_type in ("petrol", "diesel"):
        questions.append("Have the timing belt or chain and the clutch been replaced?")
    return questions
