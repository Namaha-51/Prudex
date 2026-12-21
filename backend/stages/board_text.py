"""Board text written straight from the brief, used for any card the model did not write well.

It is short and honest: it repeats what the brief says, tells the founder what to go and find out, and
never claims a result. Each issue area has its own wording, so two of these can never say the same thing.
"""
from __future__ import annotations

import re

from core.brief_facts import BriefFacts, lower_first
from core.config import ISSUE_AREAS, NODE_TITLE_MAX_CHARS, NODE_TITLE_MAX_WORDS
from core.schemas import BoardBranch
from core.validators import compact_title


def _title(text: str) -> str:
    """Fit the card without cutting a phrase in half when it can be avoided."""
    if len(text) > NODE_TITLE_MAX_CHARS or len(text.split()) > NODE_TITLE_MAX_WORDS:
        text = re.split(r"\s\(|,\s", text, maxsplit=1)[0]
    if len(text) > NODE_TITLE_MAX_CHARS or len(text.split()) > NODE_TITLE_MAX_WORDS:
        text = compact_title(text, max_words=NODE_TITLE_MAX_WORDS, max_chars=NODE_TITLE_MAX_CHARS)
    return text[:1].upper() + text[1:]


def _area_text(area: str, facts: BriefFacts, watch_out: str) -> dict:
    who, price, short_price = facts.buyer, facts.price, facts.price_title
    channel_title = compact_title(facts.channel, 3, 30)
    return {
        "price": dict(
            topic_title=f"{short_price} must feel fair",
            topic_note=f"The business works only if {who} think {price} is fair.",
            topic_steps=["Ask five buyers what this problem costs them in a normal month, in money and in hours.",
                         f"Put that figure next to {price}. If your price is higher, change the price or the offer."],
            advantage_title=f"Buyers can compare {short_price}",
            advantage_note="A clear price lets buyers compare it with what they spend now.",
            advantage_steps=["Show both amounts side by side on one page when you meet a buyer.",
                             "Take payment from three buyers before you spend on anything bigger."],
            friction_title=f"{short_price} feels too high",
            problem_statement=f"Buyers may refuse {price} if what they do today looks cheaper.",
            detailed_analysis="If few people pay, each sale has to cover more of your costs. There are no sales figures yet, so test this before you rely on it.",
            suggested_solution=[f"Offer one small paid trial before you ask for {price}.",
                                "Write down the exact reason each time someone says no.",
                                "If most of them say it costs too much, offer a smaller version for less money."],
        ),
        "reaching_buyers": dict(
            topic_title=f"Finding buyers: {channel_title}",
            topic_note=f"Your plan for finding buyers is: {facts.channel}. It has to bring new ones every week.",
            topic_steps=["Try it for two weeks and count how many people reply, visit and buy.",
                         "Divide what you spent by the number who bought. That is what each new buyer costs you."],
            advantage_title=f"First buyers{facts.in_place} can bring others",
            advantage_note=f"If {who} know each other, one good result can bring the next sale.",
            advantage_steps=["Ask every happy buyer for one name you can call.",
                             "Thank them with something small when that person buys."],
            friction_title=f"Too few buyers from {channel_title}",
            problem_statement="This way of selling may bring questions but not enough people who pay.",
            detailed_analysis="Time and money spent on people who never buy can use up your savings. Only a real try will show how many do buy.",
            suggested_solution=["Decide now how much you will spend before the first ten sales.",
                                "Try a second way of finding buyers in the same month and compare the two.",
                                "Drop the weaker one after four weeks."],
        ),
        "switching": dict(
            topic_title=f"{facts.buyer_title} must change a habit",
            topic_note=f"Today the problem is this: {facts.problem}. Buyers must like your way more than the way they know.",
            topic_steps=["Watch two buyers deal with this from start to finish, without talking about your product.",
                         "Write down each part that wastes time or money, and fix the worst one first."],
            advantage_title=f"{facts.buyer_title} know this problem",
            advantage_note="Your brief says buyers face this now, so you do not have to explain it.",
            advantage_steps=["Start each talk with the last time it went wrong for them.",
                             "Use their own words in your messages and signs."],
            friction_title=f"{facts.buyer_title} stay with old ways",
            problem_statement="Buyers may agree that it is a problem and still change nothing.",
            detailed_analysis="Changing a habit takes effort. If the gain is small or slow, people go back to what they know.",
            suggested_solution=["Do the first job for them, so they have nothing to set up.",
                                "Show one clear gain in the first week.",
                                "Call everyone who stops and ask what they went back to."],
        ),
        "trust": dict(
            topic_title=f"{facts.buyer_title} must trust you",
            topic_note=f"Expect {who} to ask what happens if something goes wrong.",
            topic_steps=["List the three things buyers fear most, in their words.",
                         "Write a one-line answer to each, and promise only what you can keep."],
            advantage_title=f"Real results win over {lower_first(facts.buyer_title)}",
            advantage_note="A few honest results from real buyers are worth more than an advert.",
            advantage_steps=["Keep a before-and-after record for your first five buyers.",
                             "Ask each of them if you may share their name and result."],
            friction_title="No proof that it works yet",
            problem_statement="You are new, so careful buyers may wait for someone else to try first.",
            detailed_analysis="Waiting buyers slow down your first sales. One bad story can also spread fast in a small group.",
            suggested_solution=["Give a written promise: what you will fix, how fast, and when you return the money.",
                                "Let a new buyer talk to an earlier one.",
                                "Answer every complaint on the same day for the first three months."],
        ),
        "daily_delivery": dict(
            topic_title=f"{facts.buyer_title} get it on time",
            topic_note="Every new buyer adds work. The tenth order must be as good as the first.",
            topic_steps=["Write down every job from order to finish, and who does it.",
                         "Time each job for one week to find the slowest."],
            advantage_title="A small start keeps quality high",
            advantage_note="With only a few buyers, you can check every order yourself.",
            advantage_steps=["Take only as many buyers as you can check by hand this month.",
                             "Add more after two weeks with nothing late or wrong."],
            friction_title="More orders than you can handle",
            problem_statement="Late or wrong work will show up when orders grow faster than your team.",
            detailed_analysis="Fixing a mistake means paying for the same job twice. Unhappy buyers do not come back.",
            suggested_solution=["Train a second person for every job that only one person can do.",
                                "Keep a list of mistakes and fix the one that repeats most.",
                                "Stop taking new orders for a week if mistakes keep rising."],
        ),
        "rules_and_cash": dict(
            topic_title=f"Papers {lower_first(facts.buyer_title)} may ask for",
            topic_note=f"Check this early: {watch_out}.",
            topic_steps=["Ask a local CA (chartered accountant) which licences and taxes apply to you.",
                         "Write down what each one costs, how long it takes and who will do it."],
            advantage_title="Clean papers from day one",
            advantage_note="Proper bills and licences help careful buyers say yes.",
            advantage_steps=["Give a proper bill for every sale, even a small one.",
                             "Keep licences and agreements in one folder that you can show."],
            friction_title=watch_out,
            problem_statement=f"This can stop or delay the business: {watch_out}.",
            detailed_analysis="Nobody has checked yet which rules apply to you. Treat this as a question for a CA or a lawyer.",
            suggested_solution=["Get the answer in writing before you spend on growing.",
                                "Keep enough cash to run for three months without a new sale.",
                                "Check the rules again before you enter a new city or sell something new."],
        ),
    }[area]


def brief_branch(area: str, facts: BriefFacts, watch_out: str, cluster: dict | None = None) -> BoardBranch:
    """One complete branch from the brief alone, plus the simulated buyers' complaint when one fits the area."""
    text = _area_text(area, facts, watch_out)
    if cluster:
        text["problem_statement"] += f" {cluster['weight']} of {cluster['panel_size']} simulated buyers raised this: \"{cluster['issue'].rstrip('.')}\"."
    for key in ("topic_title", "advantage_title", "friction_title"):
        text[key] = _title(text[key])
    return BoardBranch(issue_area=area, objection_id=cluster["id"] if cluster else "", **text)


def brief_pillar(pillar: str, facts: BriefFacts) -> tuple[str, list[str]]:
    """The note and steps of a top card."""
    return {
        "Commercial Viability": (
            f"Can this make money? Enough people must pay {facts.price}.",
            [f"List all your monthly costs, then work out how many sales at {facts.price_title} cover them.",
             "Spend nothing on adverts until ten people have paid."]),
        "Customer Desirability": (
            f"Do people want this? Your brief says {facts.buyer} have this problem: {facts.problem}.",
            ["Talk to ten buyers this month and ask only about what they do now.",
             "Count how many bring up this problem before you mention it."]),
        "Operational Feasibility": (
            f"Can you do this well every day{facts.in_place}, with the people and money you have?",
            ["Run the whole job yourself for one buyer before you hire anyone.",
             "Note what you had to buy, borrow or fix along the way."]),
    }[pillar]


def number_to_watch(area: str, facts: BriefFacts) -> str:
    """The one count that shows whether this issue is getting better."""
    return {
        "price": f"Out of ten buyers you ask, how many pay {facts.price}?",
        "reaching_buyers": "How many new buyers come each week, and what does each one cost you?",
        "switching": "How many buyers still use it after one month?",
        "trust": "How many buyers ask for proof or want their money back?",
        "daily_delivery": "How many orders each week are late or wrong?",
        "rules_and_cash": "How many licences and tax papers are still missing, and how many months of cash are left?",
    }[area]


def cluster_for_area(area: str, clusters: list[dict], used: set[str]) -> dict | None:
    """The heaviest unused complaint whose words belong to this issue area."""
    words = ISSUE_AREAS[area][3]
    for cluster in clusters:
        said = set(re.findall(r"[a-z]+", cluster["issue"].lower()))
        if cluster["id"] not in used and said & set(words):
            return cluster
    return None
