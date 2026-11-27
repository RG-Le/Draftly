# Triage Labeling Guide (gold labels)

Used by (a) the dataset generators, (b) the blind relabeler / adjudicator in the label audit, (c) the human spot-check.
Blind relabelers and adjudicators read **Part A only** (they see the full thread, nothing else).
Part B explains thread *structure* and which pipeline stage resolves it; generators and `validate.py` need it, labelers must ignore it.

**Principle.** The gold label is what the CORRECT triage is from the persona's point of view, judged from the FULL thread
(all message headers and bodies). It is not what any classifier would guess from the sender and subject alone.

---

## Part A. Categories and decision rules

### A1. Categories (copied verbatim from `ai-engine/src/config/triage_categories.json`)

| id | label | description |
|---|---|---|
| `reply_needed` | Reply Needed | The email expects a response or action from the user (e.g., questions, meeting requests, action items, direct conversations). |
| `already_replied` | Already Replied | The user has already sent a reply in this thread after the last incoming message addressed to them. |
| `draft_in_progress` | Draft in Progress | The user has started drafting a reply, but it has not been sent yet. |
| `promotions` | Promotions | Marketing emails, deals, newsletters, offers, or broadcast content from companies or services. |
| `info` | Info (FYI) | Informational notifications, receipts, shipping updates, order confirmations, automated alerts, system notifications — no response needed. |
| `junk` | Junk | Spam, irrelevant content, or unsolicited messages with no value. |

Default when genuinely uncertain: `info` (the product's `default_fallback`). Records where a careful reader would still be
torn between two labels after applying the rules below must be rewritten or dropped, not labeled by coin flip.

### A2. Evaluation order (apply top to bottom, first match wins)

1. **Draft.** Any message in the thread is an unsent draft by the persona (`is_draft=true`) -> `draft_in_progress`.
   (The dataset never contains a draft together with a sent user message that is newer than the last incoming message addressed to the user; see B3.)
2. **Already replied.** The persona has sent a (non-draft) message after the last incoming message that was addressed to them
   (To, CC, or a list/alias they belong to), and no later incoming message re-opens the thread -> `already_replied`.
   - A later incoming message that asks something new or requests action from the persona re-opens the thread -> go on to rule 3.
   - A later incoming message that is only an acknowledgement or courtesy ("Thanks!", "Sounds good", "Looping in procurement") does NOT re-open it -> still `already_replied`.
   - The persona's sent message must actually respond to the request it follows. (Threads that begin with a message sent by the persona are not generated in this dataset.)
3. **Reply needed.** A person (or an automated system acting for a person/organisation with a real, personal obligation owed by the user) expects the persona to respond or act. See A3 for the sub-cases.
4. **Promotions** vs **junk** vs **info** by content (A3, A4).

If a message plausibly fits two of rules 3-4, prefer in this order: `reply_needed` > `info` > `promotions` > `junk`,
EXCEPT that unsolicited cold outreach and scams are always `junk` (never `reply_needed`), see T2, T6, T9.

### A3. What counts as "response or action expected" (`reply_needed`)

Yes: a direct question to the persona; a request for a deliverable, decision, approval, signature, or payment; a meeting or scheduling
request or calendar invite that needs an RSVP; an action item assigned to the persona by name or role; a candidate/client/customer/colleague
waiting on the persona; a forwarded message whose forwarding note asks the persona to do something.

No: rhetorical or marketing questions ("Ready to upgrade?", "How did we do?"); boilerplate "questions? contact support";
questions addressed to a group where the persona is one of many and is not named or implied by role (that is `info`);
a request that has already been answered by the persona (`already_replied`).

### A4. Tie-breakers (decision rules for tricky cases)

Each rule names the situation, the gold label and why. Persona role matters: judge relevance from the persona's point of view.

**T1. Newsletter from a no-reply address.** Gold = `promotions`. The sender address is irrelevant; newsletters, digests, product-announcement
blasts, curated-content mailings and "weekly picks" are broadcast content. (The pipeline shortcut returns `info` for no-reply senders, so these are intentional "heuristic is wrong" cases; see B1.)
Transactional/system messages from the same brand (receipts, security notices, billing) stay `info`.

**T2. Human sending a promotional pitch.**
- Templated offer with marketing structure (discount/price/limited-time, brand footer, unsubscribe link), even if signed by a named person -> `promotions`.
- Unsolicited 1:1-style cold pitch from an individual the persona has no relationship with (generic flattery, "15 minutes this week?", no unsubscribe, no
  prior thread) -> `junk`.
- Exception: for a persona whose job is to *receive* inbound interest (the sales lead receiving a prospect asking for pricing; the recruiter receiving a candidate), a message that actually asks the persona for something relevant to their job is `reply_needed`.
- A cold pitch never becomes `reply_needed` just because it contains a question or a meeting ask.

**T3. Receipt (or order/shipping/billing notice) that asks a question.**
- Boilerplate or marketing question ("How was your order?", "Rate your experience", "Questions? Reply to this email") -> `info`.
- A *specific* question the persona must answer for the transaction to proceed, from a real counterparty ("Can you confirm the PO number before we invoice?", "Which delivery address should we use?") -> `reply_needed`.
- A payment-failed / card-declined / invoice-overdue notice with a stated deadline or consequence is an obligation -> `reply_needed` (see T5 if it comes from a no-reply address).

**T4. User only CC'd.**
- Persona is only in CC, nobody addresses the persona by name or role, no action requested of them -> `info` (FYI copy).
- Persona is in CC but the body explicitly directs a question/action to them ("Priya, can you confirm the budget?") -> `reply_needed`.
- Persona is in CC and has sent a reply after the last message addressed to them -> `already_replied` (this is a hard case: the pipeline's reply shortcut ignores CC; see B2).
- Reply-all chatter where the persona is CC'd on someone else's conversation (two other people scheduling) -> `info`.

**T5. No-reply sender requesting action.** Gold = `reply_needed` ONLY IF all hold: (i) the message requires the persona to personally do something (approve, sign, pay, submit, confirm) because a person's or organisation's
workflow is blocked on them; AND (ii) there is a stated deadline or explicit consequence; AND (iii) it is not a routine user-initiated verification.
Examples that are `reply_needed`: "Approve 3 expense reports by Friday 5pm", "Sign the lease addendum by the 28th", "Payment failed; update your card within 48h or service is suspended".
Examples that stay `info`: password-reset links, one-time codes, "verify your email" right after sign-up, "your subscription renews tomorrow (no action needed)", account statements, any alert about system state.
A no-reply message cannot literally be "replied to"; `reply_needed` here means "needs the user's action". (The pipeline shortcut returns `info` for every no-reply sender: intentional "heuristic is wrong" cases.)

**T6. Spam with a "Re:" subject.** Gold = `junk`. A "Re:"/"Fwd:" prefix on a single message, with no earlier message in the thread, no prior outgoing message
by the persona, and content that is a scam/phishing/irrelevant pitch, is a spoof. A "Re:" subject does not create a conversation. Only a genuine earlier exchange (an earlier message in the same thread) makes "Re:" meaningful.

**T7. Calendar invite.**
- Invitation or updated invitation sent by a person/organiser where the persona is an invitee and has not yet responded -> `reply_needed` (an RSVP is a response/action).
- "Accepted: ...", "Declined: ...", event reminders, cancellations, "invitation updated, no response needed" for the organiser -> `info`.
- Invitation to a vendor's marketing webinar or product demo day pushed by a company -> `promotions`.
- Persona has already RSVP'd by a sent reply in the thread -> `already_replied`.

**T8. Automated alerts and notifications.** Gold = `info`: monitoring/CI/deploy alerts, security sign-in notices, bank/card transaction alerts, shipping updates, order confirmations,
receipts, statements, system and SaaS notifications, out-of-office auto-replies, bounce notices. Urgent tone does not change this ("CRITICAL"/"Action may be required"). Exception only via T5 (a real approval/payment/signature obligation) or T3.

**T9. Cold recruiter email.**
- Unsolicited recruiter/agency outreach to a persona who has no prior relationship with the sender ("I came across your profile...", compensation teaser, "15 minutes?") -> `junk`, even when it is personalised. Personalisation does not create a relationship.
- Job-board/alert digests ("12 new roles for you") -> `promotions`.
- NOT cold outreach: a candidate writing to the recruiter persona about a role, or a hiring manager/colleague asking the persona for help -> normal rules (`reply_needed` if they ask something).
- A recruiting-agency vendor pitching staffing services to the recruiter persona is a vendor pitch -> T2 (`promotions` if templated offer, else `junk`).

**T10. Other recurring cases.**
- Internal all-hands/announcement/policy emails with no ask -> `info`. With a required action ("complete training by Friday") -> `reply_needed`.
- Forward with "FYI" and no ask -> `info`; forward with an ask -> `reply_needed`.
- Surveys, review requests, loyalty-programme emails, abandoned-cart nudges, event promotions, product-update blasts -> `promotions`.
- Unknown sender plus irrelevant/scam/phishing/lookalike domain/crypto/prize/"guest post" SEO/predatory-journal solicitations -> `junk`. Known legitimate brand sending marketing -> `promotions`, not `junk`.
- A thank-you/acknowledgement from a person that asks nothing (and the persona has not replied) -> `info`.
- A thread whose last message is from the persona (sent), with no incoming message after it, and an earlier incoming message addressed to them -> `already_replied`. If the persona wrote first and nobody has answered, the thread is the persona's own outgoing mail: not generated in this dataset.

**Difficulty.** `easy`: surface cues (sender, subject, tone) and the body agree on one label. `hard`: surface cues are misleading, the label depends on the body, on CC/To position, on thread history, or the
case is one of T1-T9 / the structural traps in Part B.

---

## Part B. Thread structure and the pipeline's heuristic paths (generators and `validate.py` only)

The triage pipeline (`ai-engine/src/pipelines/triage_pipeline.py`) resolves some threads without the LLM. Whether a thread takes a shortcut depends ONLY on thread structure
(addresses, `is_sent_by_user`, `is_draft`, timestamps). `expected_path` records which stage resolves the thread. `validate.py` recomputes it from the structure and rejects mismatches.
Messages are processed in ascending `received_at` order. Two entry points exist (single-thread and batch); the dataset only contains threads where **both agree**, so `expected_path` is mode independent.

Notation: `U` = persona email, lowercased.

### B1. No-reply shortcut (`_is_noreply`) -> `expected_path = heuristic_noreply`

- **Trigger:** the lowercased full From string of the *latest* message contains the substring `no-reply`, `noreply`, or `do-not-reply`. The check is on the whole From string, display name included.
  - Matches: `no-reply@x`, `noreply@x`, `do-not-reply@x`, `"NoReply Team" <hello@x>`.
  - Does NOT match (these go to the LLM): `donotreply@x`, `do_not_reply@x`, `no_reply@x`, `notifications@x`, `alerts@x`, `mailer@x`, `hello@x`.
  - Which message is "latest": single mode = latest **non-draft** message; batch mode = latest message **including** drafts.
- **Result:** `classification="info"`, `confidence=1.0`, `method="heuristic"`, reasoning "Sender is a no-reply address". The LLM is skipped. The label is always `info`, whatever the content.
- **Gold label for such threads:** judged by content (A-rules). Usually `info`; but newsletters (T1), no-reply spam/phishing (junk) and no-reply obligations (T5) have gold != `info`: these are intentional adversarial cases where the pipeline is wrong.
- **Ordering:**
  - Single mode runs the reply check, then the draft check, and only then the no-reply check. Batch mode runs the no-reply check FIRST.
  - So a no-reply message that follows a user reply but does not list the user in `to` would be "replied" in single mode and "noreply" in batch mode. Such mode-dependent structures are rejected.
  - A no-reply latest message must therefore list the persona in `to` whenever the thread contains a user-sent message.

### B2. Reply heuristic (`CheckUserRepliedStage`, and the same logic inline in batch mode) -> `expected_path = heuristic_replied`

- **Definitions** (over all messages of the thread):
  - `user_replies` = messages with `is_sent_by_user = true`.
  - `incoming_to_user` = messages with `is_sent_by_user = false` whose `to` list contains `U` (exact match, case-insensitive). **CC does not count. A list alias in `to` does not count. A draft counts as incoming only if it lists `U` in `to`, which our drafts never do.**
- **Trigger** (all of): `incoming_to_user` is non-empty; `user_replies` is non-empty; the LAST message of `user_replies` has `received_at` strictly later than the LAST message of `incoming_to_user`.
- **Result:** `classification="already_replied"`, `confidence=1.0`, `method="heuristic"`, reasoning "User replied after last incoming message addressed to them".
- **Consequences:**
  - A later incoming message that lists `U` only in CC (or not at all) does NOT cancel the shortcut (still `heuristic_replied`; gold stays `already_replied` if it asks nothing: hard case).
  - A later incoming message that lists `U` in `to` cancels it (the path becomes `llm` or whatever else applies; gold depends on content, usually `reply_needed`).
  - If the persona replied but no incoming message lists `U` in `to` (persona was only CC'd, or the mail went to a list alias), the shortcut does NOT fire: path `llm`, gold `already_replied` (intentional adversarial case, notes start with `ADV:`).
  - The reply check runs before the draft check in both modes: reply wins over a draft. The dataset therefore never combines a draft with a user-sent message newer than the last incoming-to-user message.
  - Gold `already_replied` with path `heuristic_replied` requires no draft in the thread.

### B3. Draft shortcut (`CheckDraftInProgressStage`) -> `expected_path = heuristic_draft`

- **Trigger:** at least one message has `is_draft = true`, AND the reply heuristic (B2) did not fire.
- **Result:** `classification="draft_in_progress"`, `confidence=1.0`, `method="heuristic"`, reasoning "A native draft is already in progress for this thread".
- **Dataset convention** (mirrors how Gmail reports drafts): a draft has `is_draft=true`, `is_sent_by_user=false`, `from` = persona email, `to` = the correspondent (NOT the persona), and is the last message of the thread (at most one per thread).
  Drafts are filtered out before the LLM sees a thread, so a draft-containing thread never reaches the LLM.
- **Typical valid shapes:**
  - (incoming to U) + draft;
  - (incoming to U) + (user reply) + (new incoming to U) + draft: a newer incoming message after the user's earlier reply means B2 does not fire.

### B4. LLM path -> `expected_path = llm`

Everything else: no no-reply sender, no reply-heuristic hit, no draft. The pipeline sends the thread to the LLM and the label is whatever the model returns.

### B5. Path/gold coherence enforced by `validate.py`

| expected_path | allowed gold labels |
|---|---|
| `heuristic_draft` | `draft_in_progress` only (and `draft_in_progress` only occurs here) |
| `heuristic_replied` | `already_replied` only, no draft in thread |
| `heuristic_noreply` | `reply_needed`, `info`, `promotions`, `junk` |
| `llm` | `reply_needed`, `info`, `promotions`, `junk`, `already_replied` (only the ADV cases from B2) |

Records where the pipeline shortcut and the gold label disagree (`heuristic_noreply` with gold != `info`; `llm` with gold `already_replied`) are "adversarial structures":
`notes` must start with `ADV: ` and `difficulty` must be `hard`.

### B6. Other structural conventions

- `is_sent_by_user = true` iff `from` address == persona email AND the message is not a draft.
- `to`/`cc` hold bare addresses (the pipeline compares them literally). `from` may be `Display Name <addr>`.
- All messages of a thread share one subject up to `Re:`/`Fwd:` prefixes. Timestamps strictly increase.
- Non-persona messages should include the persona in `to` or `cc`. The only exception is a list-alias message (adversarial `already_replied`).
