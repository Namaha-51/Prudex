"""Look up named competitors online and find a few that are missing. All decisions are made by code, never by a model.

A company is "found" only when a page's title or site name carries its name AND the page text is about
the same kind of business. Everything read from the web is untrusted: it is searched and measured here,
shown as plain text with its link, and never placed in a model prompt.

What leaves this machine: company names, fixed trade words from our own lists and a known place name.
The founder's brief itself is never sent.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from functools import lru_cache
import re
from urllib.parse import urlsplit

import requests

from engines import domain_intent, web_search
from engines.competitor_pool import LOCAL_HABITS, MNC, POOL, SECTOR_KEYWORDS, SECTOR_META, STARTUP
from engines.market_scoring import INDIA_PLACES, WEAK_MATCH_WORDS, hits, normalise, offer_words
from engines.web_fetch import USER_AGENT, fetch_page

FOUND, NOT_FOUND, NOT_CHECKED = "found", "not_found", "not_checked"
WEB_FOUND = "WEB_FOUND"  # tier for a company this check added itself

MAX_SEARCHES = 8        # per board
DISCOVERY_SEARCHES = 2  # of those, searches for companies nobody named
MAX_ADDED = 3
SECONDS = 20            # whole check; whatever is unfinished is "not checked"
PAGE_CHARS = 20_000
CHUNK, CHUNKS = 500, 3
# Chosen by hand, helped by a measurement on our own lists: at 0.30 about 1 in 10 companies from another
# trade still passes on text alone, so the name must match as well.
MIN_FIT = 0.30
MIN_FIT_ADDED = 0.40    # stricter for a company nobody named

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
BUSINESS_WORD = re.compile(
    r"\b(?:company|companies|corporation|business|brand|retailer|bank|startup|platform|manufacturer|cooperative|chain|"
    r"services?|app|software|store|website|marketplace|subsidiary|conglomerate|firm|publisher|hospitals?|restaurants?|"
    r"enterprise|e-commerce|commerce|insurer|provider|producer|operator)\b", re.IGNORECASE)
NOT_A_COMPANY = frozenset("local government brand brand-authorised imported engineering neighbourhood established family-run other the".split())
# Sites that write about companies. Their pages can confirm a name but never add a company.
DIRECTORY_SITES = frozenset(
    "wikipedia wikidata linkedin facebook instagram youtube twitter x quora reddit medium crunchbase tracxn justdial indiamart "
    "tradeindia sulekha glassdoor ambitionbox yourstory inc42 entrackr moneycontrol economictimes indiatimes livemint "
    "business-standard thehindu ndtv forbes play apps apple google amazon flipkart g2 capterra softwaresuggest techjockey "
    "goodfirms clutch startuptalky f6s ycombinator statista ibef slideshare pinterest scribd zaubacorp tofler".split())
PRICE = re.compile(
    r"(?:₹|\bRs\.?|\bINR)\s?\d[\d,]*(?:\.\d+)?\s*(?:/|per|a)\s*-?\s*"
    r"(?:month|year|day|week|user|employee|order|kg|litre|liter|meal|plate|piece|unit|visit|session|km|hour|mo|yr)\b", re.IGNORECASE)


@dataclass
class Evidence:
    """One page that carries the name."""
    url: str
    title: str
    text: str
    date: str
    where: str        # "its own website", "Wikidata" ...
    full_page: bool = False


@dataclass
class Lookup:
    status: str = NOT_CHECKED
    note: str = ""
    url: str = ""
    date: str = ""
    price: str = ""

    def fields(self) -> dict[str, str]:
        return {"web_status": self.status, "web_note": self.note, "web_url": self.url,
                "web_checked_on": self.date, "web_price": self.price}


@dataclass
class WebCheck:
    lookups: dict[str, Lookup] = field(default_factory=dict)  # by option name
    added: list[dict] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    # For the confidence score: companies picked by code (never by the model) that were looked up, and found.
    looked_up: int = 0
    found: int = 0


def key_of(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def company_names(name: str) -> list[str]:
    """The company names inside a label: "Zomato and Swiggy food delivery" -> Zomato, Swiggy. Empty for a kind of seller."""
    found: list[str] = []
    for part in re.split(r"\s+and\s+|,|/", re.sub(r"\([^)]*\)", " ", name)):
        kept: list[str] = []
        for word in part.split():
            if not re.search(r"[A-Z0-9&]", word) and word != "of":
                break
            kept.append(word)
        text = " ".join(kept).strip(" .&")
        if len(key_of(text)) < 3 or kept[0].lower() in NOT_A_COMPANY:
            continue
        found.append(text)
        shorter = re.sub(r"(?<!of) India$", "", text)
        if shorter != text and len(key_of(shorter)) >= 3:
            found.append(shorter)
    return found


def site_label(url: str) -> str:
    """The name part of a host: www.keka.com -> keka, shop.amul.co.in -> amul."""
    parts = (urlsplit(url).hostname or "").lower().split(".")
    while len(parts) > 1 and (len(parts[-1]) <= 3 or parts[-1] in {"info", "tech", "store", "shop", "online"}):
        parts.pop()
    return parts[-1] if parts else ""


def is_own_site(url: str, names: list[str]) -> bool:
    label = re.sub(r"[^a-z0-9]", "", site_label(url))
    return any(len(compact) >= 3 and (label == compact or (len(compact) >= 5 and label.startswith(compact)))
               for compact in (key_of(name).replace(" ", "") for name in names))


def name_on_page(names: list[str], url: str, title: str) -> bool:
    shown = f" {key_of(title)} "
    return is_own_site(url, names) or any(f" {key_of(name)} " in shown for name in names)


def read_page(url: str) -> tuple[str, str, str, str] | None:
    """(final url, title, text, date) from the cache or the web; None when it could not be read."""
    def load():
        page = fetch_page(url)
        if page is None:
            raise web_search.SearchFailed("page not readable")  # never cached
        return [page.url, page.title, page.text[:PAGE_CHARS]]
    try:
        (final, title, text), date = web_search.cached("page", url, load)
        return final, title, text, date
    except web_search.SearchFailed:
        return None


# ---------------------------------------------------------------------------
# Where a name is looked up
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _known_companies() -> dict[str, str]:
    """Name -> page in the Y Combinator list, from the local company file."""
    engine = domain_intent._case_engine()
    return {key_of(record["name"]): record["source_url"] for rid, record in engine.by_id.items()
            if rid.startswith("yc_") and record.get("source_url")}


def from_company_page(names: list[str], url: str = "") -> list[Evidence]:
    """The company's page in the Y Combinator list, read live."""
    known = _known_companies()
    for address in [url] if url else [known[key_of(name)] for name in names if key_of(name) in known]:
        page = read_page(address)
        if page and name_on_page(names, page[0], page[1]):
            where = "the Y Combinator list" if "ycombinator.com" in page[0] else "its own website" if is_own_site(page[0], names) else "a public page"
            return [Evidence(page[0], page[1], page[2], page[3], where, True)]
    return []


def from_wikidata(names: list[str]) -> list[Evidence]:
    """Wikidata's public search. Needs no key."""
    found = []
    for name in names[:2]:
        def load(name=name):
            try:
                response = requests.get(WIKIDATA_API, timeout=(4, 8), headers={"User-Agent": USER_AGENT}, params={
                    "action": "wbsearchentities", "search": name, "language": "en", "uselang": "en", "limit": 7, "format": "json"})
                response.raise_for_status()
                return [[str(row["id"]), str(row.get("label") or ""), str(row.get("description") or "")] for row in response.json()["search"]]
            except (requests.RequestException, ValueError, KeyError, TypeError) as error:
                raise web_search.SearchFailed("Wikidata did not answer") from error
        rows, date = web_search.cached("wikidata", name, load)
        for item, label, description in rows:
            if re.fullmatch(r"Q\d+", item) and name_on_page(names, "", label) and BUSINESS_WORD.search(f"{label} {description}"):
                found.append(Evidence(f"https://www.wikidata.org/wiki/{item}", label, description, date, "Wikidata"))
        if found:
            break
    return found


def from_search(provider, names: list[str], trade: str) -> list[Evidence]:
    results, date = web_search.search(provider, f"{names[0]} {trade} India")
    named = [row for row in results if name_on_page(names, row.url, row.title)]
    named.sort(key=lambda row: not is_own_site(row.url, names))  # the company's own site first
    found = []
    for number, row in enumerate(named[:3]):
        own = is_own_site(row.url, names)
        page = read_page(row.url) if number == 0 else None
        if page and name_on_page(names, page[0], page[1] or row.title):
            found.append(Evidence(page[0], page[1] or row.title, page[2], page[3], "its own website" if own else "a public page", True))
        else:
            found.append(Evidence(row.url, row.title, row.content, date, "its own website" if own else "a public page"))
    return found


def look_up(names: list[str], trade: str, provider, page_url: str) -> tuple[list[Evidence], bool, str]:
    """(pages carrying the name, whether a real answer came back, why not)."""
    problem = ""
    answered = False
    if page_url:
        found = from_company_page(names, page_url)
        if found:
            return found, True, ""
    if provider is not None:
        try:
            found, answered = from_search(provider, names, trade), True
            if found:
                return found, True, ""
        except web_search.SearchFailed as error:
            problem = str(error)
    found = from_company_page(names)
    if not found:
        try:
            found = from_wikidata(names)
        except web_search.SearchFailed as error:
            problem = problem or str(error)
    return found, answered or bool(found), problem


# ---------------------------------------------------------------------------
# Does the page fit
# ---------------------------------------------------------------------------

def _chunks(evidence: Evidence, names: list[str]) -> list[str]:
    """The start of the page in short pieces, without the name itself: sharing a name is not sharing a trade."""
    text = f"{evidence.title}. {evidence.text}"
    for name in names:
        text = re.sub(rf"\b{re.escape(name)}\b", " ", text, flags=re.IGNORECASE)
    text = " ".join(text.split())
    pieces = [text[start:start + CHUNK] for start in range(0, CHUNK * CHUNKS, CHUNK)]
    return [piece for piece in pieces if len(piece.split()) >= 2]


def page_fits(pages: list[tuple[Evidence, list[str], list[str]]]) -> list[float]:
    """For each (page, names, what it should be about): the closest match between them, all embedded in one go."""
    texts: list[str] = []
    spans: list[tuple[int, int, int]] = []
    for evidence, names, wanted in pages:
        pieces, goals = _chunks(evidence, names), [text for text in wanted if text.strip()]
        spans.append((len(texts), len(pieces), len(goals)))
        texts += pieces + goals
    if not texts:
        return [0.0] * len(pages)
    vectors = domain_intent.embed_fast(texts)
    fits = []
    for start, piece_count, goal_count in spans:
        middle = start + piece_count
        fits.append(float((vectors[start:middle] @ vectors[middle:middle + goal_count].T).max()) if piece_count and goal_count else 0.0)
    return fits


def price_on(evidence: Evidence, names: list[str]) -> str:
    """A price exactly as written on the company's own page, or nothing."""
    if not evidence.full_page or not is_own_site(evidence.url, names):
        return ""
    match = PRICE.search(evidence.text)
    return match.group(0).strip() if match else ""


# ---------------------------------------------------------------------------
# Companies nobody named
# ---------------------------------------------------------------------------

def trade_words(sector: str, brief) -> tuple[str, str]:
    """(trade words from our own lists, known place name or ''). Nothing else from the brief is ever sent."""
    text, offer = normalise(" ".join(str(value) for value in brief.model_dump().values())), offer_words(brief)
    listed = [*dict(SECTOR_KEYWORDS).get(sector, ()), *(word for entry in (*POOL.get(sector, ()), *LOCAL_HABITS) for word in entry[4])]
    keywords = [word for word in hits(offer, tuple(dict.fromkeys(listed))) if word not in WEAK_MATCH_WORDS][:3]
    label = SECTOR_META.get(sector, {}).get("label", "") if sector and sector != "GENERAL_BUSINESS" else ""
    places = [place for place in hits(text, INDIA_PLACES) if place not in {"upi", "kirana", "gst", "msme", "bharat"}]
    return " ".join(keywords) or label.lower(), (places[0] if places else "")


def company_from_result(title: str, url: str) -> str:
    """The company's name as its own site writes it: the part of the title that matches the site's address."""
    label = re.sub(r"[^a-z0-9]", "", site_label(url))
    if len(label) < 3 or site_label(url) in DIRECTORY_SITES:
        return ""
    for part in re.split(r"\s[|\-–—:·•]\s|[|:–—]", title):
        name = part.strip(" .-")
        compact = key_of(name).replace(" ", "")
        if 3 <= len(compact) <= 30 and len(name.split()) <= 4 and (compact in label or label in compact):
            return name
    return ""


def discover(provider, trade: str, place: str) -> list[tuple[str, Evidence]]:
    queries = [f"{trade} companies {place or 'India'}{' India' if place else ''}", f"{trade} price India"]
    found: dict[str, tuple[str, Evidence]] = {}
    for query in queries[:DISCOVERY_SEARCHES]:
        results, date = web_search.search(provider, query, 8)
        for row in results:
            name = company_from_result(row.title, row.url)
            if name:
                found.setdefault(site_label(row.url), (name, Evidence(row.url, row.title, row.content, date, "its own website")))
    out = []
    for name, evidence in list(found.values())[:6]:
        page = read_page(evidence.url)
        if page and is_own_site(page[0], [name]):
            evidence = Evidence(page[0], page[1] or evidence.title, page[2], page[3], "its own website", True)
        # India-only: the page itself has to show it sells here.
        if re.search(r"\bindia\b|₹|\brs\.?\s?\d|\binr\b", evidence.text, re.IGNORECASE) or (urlsplit(evidence.url).hostname or "").endswith(".in"):
            out.append((name, evidence))
    return out


# ---------------------------------------------------------------------------
# The whole check
# ---------------------------------------------------------------------------



def check_competitors(options: list[dict], picked_by_code: list[dict], brief, sector: str) -> WebCheck:
    """Look up the shown options, plus the companies our own list matched (the score uses only those).

    Never raises for a network reason: what could not be checked is "not checked"."""
    result = WebCheck()
    allowed = web_search.lookups_allowed()
    provider = web_search.get_provider() if allowed else None
    about_brief = [brief.concept, f"{brief.concept}. {brief.core_problem}"]
    trade, place = trade_words(sector, brief)

    # Companies our own list matched come first: the score rests on them. Lookalike cases are scored on their own.
    counted = {row["name"] for row in picked_by_code if row["tier"] in (MNC, STARTUP) and row.get("case") is None and company_names(row["name"])}
    rows = {row["name"]: row for row in [*[r for r in picked_by_code if r["name"] in counted], *options]}
    jobs: dict[str, list[str]] = {}
    for name, row in rows.items():
        names = company_names(name) if row["tier"] in (MNC, STARTUP) else []
        if row.get("case") is not None:
            names = [name]
        if row["tier"] == "LOCAL_HABIT":
            result.lookups[name] = Lookup(note="A habit, not a company, so there is nothing to look up.")
        elif not names:
            result.lookups[name] = Lookup(note="A kind of seller, not one company. Visit two or three yourself.")
        elif not allowed:
            result.lookups[name] = Lookup(note="Web checking is turned off.")
        else:
            jobs[name] = names[:4]

    searches = 0
    failures: list[str] = []
    if jobs or (provider and trade):
        named_budget = MAX_SEARCHES - DISCOVERY_SEARCHES
        # A lookalike company already has its page, so it only needs a search when that page fails.
        searching = [name for name in jobs if rows[name].get("case") is None][:named_budget] if provider else []
        searches = len(searching)
        pool = ThreadPoolExecutor(max_workers=8)
        try:
            futures = {}
            for name, names in jobs.items():
                case = rows[name].get("case")
                url = (case.source_url or case.website) if case is not None else ""
                futures[pool.submit(look_up, names, trade, provider if name in searching else None, url)] = name
            finder = None
            if provider and trade:
                searches += DISCOVERY_SEARCHES
                finder = pool.submit(discover, provider, trade, place)
            done, _ = wait([*futures, *([finder] if finder else [])], timeout=SECONDS)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        answers: dict[str, tuple[list[Evidence], bool, str]] = {}
        for future, name in futures.items():
            try:
                answers[name] = future.result() if future in done else ([], False, "it took too long")
            except Exception as error:  # one failed lookup must never break a board
                print(f"web check: {type(error).__name__} while looking up one name")
                answers[name] = ([], False, "the lookup failed")
        suggestions: list[tuple[str, Evidence]] = []
        if finder is not None and finder in done:
            try:
                suggestions = finder.result()
            except web_search.SearchFailed as error:
                failures.append(str(error))
            except Exception as error:
                print(f"web check: {type(error).__name__} while looking for more companies")

        pages, owners = [], []
        for name, (evidence, _, _) in answers.items():
            wanted = [*about_brief, str(rows[name].get("what_it_does") or "")]
            for item in evidence[:3]:
                pages.append((item, jobs[name], wanted))
                owners.append(name)
        for name, item in suggestions:
            pages.append((item, [name], about_brief))
        fits = page_fits(pages)

        best: dict[str, tuple[float, Evidence | None]] = {}
        for name, fit, (item, _, _) in zip(owners, fits, pages):
            if fit > best.get(name, (-1.0, None))[0]:
                best[name] = (fit, item)
        for name, (evidence, answered, problem) in answers.items():
            fit, item = best.get(name, (0.0, None))
            # A lookalike company was already matched on meaning, so its own page only has to be there.
            if item is not None and (fit >= MIN_FIT or rows[name].get("case") is not None):
                price = price_on(item, jobs[name])
                result.lookups[name] = Lookup(FOUND, f"Found on {item.where}.", item.url, item.date, price)
            elif item is not None and name in searching:
                result.lookups[name] = Lookup(NOT_FOUND, "We found the name online, but the page is about a different kind of business.", "", item.date)
            elif answered and name in searching:
                result.lookups[name] = Lookup(NOT_FOUND, "We searched the web and found no page for this name.", "", web_search.today())
            elif problem and provider is not None:
                failures.append(problem)
                result.lookups[name] = Lookup(note=f"Not checked: {problem}.")
            else:
                result.lookups[name] = Lookup(note="Not in the free lists we can check. Look it up yourself.")

        known = {key_of(part) for name in rows for part in (name, *company_names(name))} | {key_of(brief.concept)}
        ranked = sorted(zip(fits[len(owners):], suggestions), key=lambda pair: -pair[0])
        for fit, (name, item) in ranked:
            if len(result.added) == MAX_ADDED or fit < MIN_FIT_ADDED:
                break
            if key_of(name) in known:
                continue
            known.add(key_of(name))
            result.added.append({"name": name, "tier": WEB_FOUND, "page_title": item.title[:160],
                                 "lookup": Lookup(FOUND, "Found by our web search.", item.url, item.date, price_on(item, [name]))})

    result.looked_up = sum(1 for name in counted if name in jobs and (provider is None or result.lookups[name].status != NOT_CHECKED))
    result.found = sum(1 for name in counted if result.lookups[name].status == FOUND)
    result.summary = _summary(allowed, provider is not None, searches, failures)
    return result


def _summary(allowed: bool, has_key: bool, searches: int, failures: list[str]) -> dict:
    if not allowed:
        note = "Web checking is off, so nothing here was looked up online."
    elif not has_key:
        note = ("Web checking is off because no search key is set. We only looked in two free lists of companies "
                "(Y Combinator and Wikidata), so many real companies will show as not checked.")
    elif failures:
        note = f"Some web checks did not work ({failures[0]}). Those companies show as not checked."
    else:
        note = "We searched the web for these companies and for ones you did not name."
    return {"enabled": allowed and has_key, "note": note, "searches": searches, "checked_on": web_search.today()}
