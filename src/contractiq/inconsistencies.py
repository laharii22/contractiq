"""Conservative English clause comparisons. No model or network calls."""
import re
from dataclasses import dataclass
from itertools import combinations

from contractiq.clauses import Clause


@dataclass(frozen=True)
class PotentialInconsistency:
    category: str
    first: Clause
    second: Clause
    explanation: str


@dataclass(frozen=True)
class _Term:
    category: str
    party: str
    scope: str
    value: str
    clause: Clause
    currency: str | None = None


_PARTY = r"(?:the )?(?P<party>either party|client|provider|supplier|customer|buyer|seller|vendor)"
_DAYS = r"(?P<number>\d+) (?P<unit>(?:business |calendar )?days?)"
_NOTICE = rf"(?:at least )?{_DAYS}'? (?P<written>written )?notice"
_TERMINATION = [
    rf"{_PARTY} may (?:terminate|end) (?:this|the) agreement (?:by giving|with|on|upon) {_NOTICE}",
    rf"to (?:terminate|end) (?:this|the) agreement,? {_PARTY} (?:must|shall) (?:give|provide) {_NOTICE}",
    rf"{_PARTY} (?:must|shall) (?:give|provide) {_NOTICE} to (?:terminate|end) (?:this|the) agreement",
]
_PAYMENT = (
    rf"(?:{_PARTY} (?:must|shall) pay (?:all |the )?(?P<object>invoices?|fees|rent)"
    rf"|(?P<passive>payment|invoices?) (?:is|are) due) within {_DAYS}"
    r"(?P<trigger> (?:of|from|after) (?:invoice date|the invoice date|receipt|delivery|"
    r"invoice receipt|receipt of (?:the |an )?invoice|issuance))?"
)
_RENEWAL = (
    r"(?:this|the) agreement (?:renews automatically|automatically renews)"
    r"(?: for (?:successive )?(?P<duration>\d+)[ -](?P<period>year|month)(?:s| terms?)?)?"
)
_OPT_OUT = (
    rf" unless {_PARTY} (?:gives|provides) {_NOTICE}"
    r" (?P<trigger>before (?:the end of the term|expiry|expiration|renewal))"
)
_LIMIT = (
    rf"{_PARTY}'s (?P<kind>(?:total |aggregate |per claim )?liability) is "
    r"(?:(?:limited to|capped at) (?P<currency>[$£€]|usd |gbp |eur )"
    r"(?P<amount>(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*|0)(?:\.\d{2})?)|(?P<unlimited>unlimited))"
    r"(?P<basis> per claim| in aggregate)?"
)
_HEADING = re.compile(
    r"^(?:(?:section |article )?\d+(?:\.\d+)*[.)]?\s*)?"
    r"(?:(?:termination notice|termination|notice|payment terms|payment(?! is due)|renewal|"
    r"automatic renewal|liability limits|liability)[.:]? )?"
)


def _days(match: re.Match) -> str:
    return match['unit'].removesuffix('s') + 's'


def _terms(clause: Clause):
    # Match whole provisions. Unrecognised qualifiers must not disappear
    # while extracting a number (e.g. 'except in case of breach').
    text = " ".join(clause.text.lower().replace("’", "'").split()).removesuffix(".")
    body = _HEADING.sub("", text, count=1)
    for pattern in _TERMINATION:
        m = re.fullmatch(pattern, body)
        if m:
            scope = f"{_days(m)} of {m['written'] or ''}notice to end the agreement"
            yield _Term("termination_notice", m["party"], scope, str(int(m["number"])), clause)
            return

    m = re.fullmatch(_PAYMENT, body)
    if m:
        obligation = m["object"] or m["passive"]
        scope = f"{_days(m)}{m['trigger'] or ''} for {obligation}"
        yield _Term("payment_deadline", m["party"] or "unspecified payer", scope,
                    str(int(m["number"])), clause)
        return

    if body in {"this agreement does not renew automatically",
                "the agreement does not renew automatically"}:
        yield _Term("renewal", "agreement", "automatic renewal", "no", clause)
        return

    m = re.fullmatch(_RENEWAL + f"(?:{_OPT_OUT})?", body)
    if m:
        if not m["party"]:
            yield _Term("renewal", "agreement", "automatic renewal", "yes", clause)
        duration = m["duration"]
        if duration:
            scope = f"automatic renewal length in {m['period']}s"
            if m["party"]:
                scope += f" with {m['party']} opt-out {m['trigger']}"
            yield _Term("renewal", "agreement", scope, str(int(duration)), clause)
        if m["party"]:
            scope = f"{_days(m)} of {m['written'] or ''}non-renewal notice {m['trigger']}"
            if duration:
                scope += f" for {duration}-{m['period']} terms"
            yield _Term("renewal", m["party"], scope, str(int(m["number"])), clause)
        return

    m = re.fullmatch(_LIMIT, body)
    if m:
        amount = m["amount"]
        value = "unlimited"
        if amount:
            value = m["currency"].upper() + amount.replace(",", "").removesuffix(".00")
        yield _Term("liability_limit", m["party"], m["kind"] + (m["basis"] or ""),
                    value, clause, m["currency"])


def detect_inconsistencies(clauses: list[Clause]) -> list[PotentialInconsistency]:
    terms = [term for clause in clauses for term in _terms(clause)]
    results = []
    for a, b in combinations(terms, 2):
        if a.clause.clause_id == b.clause.clause_id or a.value == b.value:
            continue
        if (a.category, a.scope) != (b.category, b.scope):
            continue
        if a.party != b.party and "either party" not in (a.party, b.party):
            continue
        party = b.party if a.party == "either party" else a.party
        if a.currency and b.currency and a.currency != b.currency:
            continue
        results.append(PotentialInconsistency(
            a.category, a.clause, b.clause,
            f"Potential inconsistency for {party} ({a.scope}): "
            f"{a.clause.clause_id} specifies {a.value} and {b.clause.clause_id} "
            f"specifies {b.value}. Review which term applies.",
        ))
    return results
