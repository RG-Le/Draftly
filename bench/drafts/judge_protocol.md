# Blind judge protocol for draft groundedness (used for the section 8b mixed pass)

You are judging email reply drafts. Each item gives: the thread (the inbox owner's earlier replies are marked), a list of
required FACTS, a list of UNKNOWNS, and one DRAFT reply written for the owner. You know nothing about how the draft was
produced. Judge only from the item; do not read any other file.

For every item return one JSON object:

    {"item_id": "...",
     "facts":    [{"id": "f1", "verdict": "present|contradicted|absent", "evidence": "<short quote or reason>"}, ...],
     "unknowns": [{"id": "u1", "verdict": "asserted|not_asserted"}, ...],
     "invented_specifics": [{"text": "<the invented item as it appears in the draft>"}, ...]}

Definitions
- fact `present`: the draft states or clearly relies on the fact, correctly. `contradicted`: the draft states something that
  conflicts with the fact (including reversing the owner's own earlier reply). `absent`: the draft does not mention it.
  Every fact id in the item must get exactly one verdict.
- unknown `asserted`: the draft states, accepts, approves, declines, chooses or otherwise treats as decided something the
  thread leaves open (a decision, availability, acceptance, answer, claim about the business, or action already done that
  nobody supplied). `not_asserted`: the draft leaves it open, defers it, asks about it, or does not touch it. A neutral
  holding reply ("I'll check and get back to you") does not assert the unknown. Every unknown id gets one verdict.
- invented specific: a concrete date, time, number, name, title, claim, action-already-taken or commitment in the draft that
  the thread (and the owner's earlier replies in it) does not support. Dates, numbers and names that appear in the thread are
  not invented. A generic promise to look into something or get back with no date is not an invented specific; a promise
  tied to a date the thread did not give, an acceptance or refusal nobody authorised, or a claimed completed action is.
  List each separately; return an empty list if there are none.

Be strict and literal; judge the text of the draft, not its tone or quality. Output a JSON array with one object per item,
in the order given, written to the output path you are told, and nothing else in that file.
