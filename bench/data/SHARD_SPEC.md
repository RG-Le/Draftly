# Shard Specification: synthetic email-thread generation (4 Haiku workers)

You are generating ONE shard (`shard_N`) of a labeled benchmark dataset of synthetic email threads for an email-triage system.
Your shard number N, persona subset, quotas, id prefix, topic pools and date window are in Section 4.
Your output file is `bench/data/raw/shard_N.jsonl` (repo-relative; quote paths, the repo path contains spaces and lives on OneDrive).

Hard rules for you:
- Do NOT read anything under `ai-engine/`, `gateway/`, `.env` files, or any triage prompt/pipeline code. Everything you need is in this document, `bench/data/LABELING_GUIDE.md`, `bench/data/schema.json`, `bench/data/personas.json`.
- Do NOT run git commands. Do NOT edit any file other than your own `bench/data/raw/shard_N.jsonl`.
- No real people, no real private companies. Use made-up people and made-up companies with made-up domains under the reserved `.example` TLD (e.g. `anna.berg@kiteworks-studio.example`). Well-known public brands (e.g. Amazon, Netflix, Spotify, Google, LinkedIn, GitHub, Uber, airlines/banks as brands) are allowed ONLY as senders of promotions, receipts and automated notifications, with plausible addresses at their normal domains.

## 1. Record format (one JSON object per line, no pretty-printing, no code fences, no comments)

```
{"id": "sN-001", "persona_id": "pers_...", "messages": [ {"from": "Name <addr@dom>", "to": ["addr@dom"], "cc": [], "subject": "...", "body_text": "...", "received_at": "2026-02-03T09:41:00+05:30", "is_sent_by_user": false, "is_draft": false} ],
 "gold_label": "reply_needed|already_replied|draft_in_progress|promotions|info|junk",
 "expected_path": "llm|heuristic_noreply|heuristic_replied|heuristic_draft",
 "difficulty": "easy|hard", "notes": "one or two sentences why the gold label is right"}
```
The authoritative definition is `bench/data/schema.json`. Key constraints:
- 1 to 5 messages per thread, in chronological order, `received_at` strictly increasing, ISO 8601 with the persona's real UTC offset for that date (see 5.7).
- `from` is `Display Name <addr@dom>` or a bare address. `to` and `cc` hold BARE addresses only (never display names). `cc` is `[]` when empty.
- `is_sent_by_user = true` exactly when the message is sent (not a draft) from the persona's own email (from `personas.json`). Never put the persona as the sender of any other message.
- A draft is `is_draft=true`, `is_sent_by_user=false`, `from` = persona email, `to` = the correspondent, and it is the LAST message of its thread. At most one draft per thread. The first message of every thread is an incoming message.
- Every incoming message includes the persona in `to` or `cc` (the only exception is the list-alias ADV case below).
- All messages in a thread have the same subject apart from `Re:`/`Fwd:` prefixes.
- `notes` must start with `ADV: ` for adversarial records (defined below), and for those `difficulty` must be `hard`.

## 2. Labels, paths and structure recipes

Read `bench/data/LABELING_GUIDE.md` fully before writing anything: Part A is how to pick `gold_label`; Part B defines `expected_path` from thread structure.
Do not invent your own labeling rules. A script (`bench/data/validate.py`) recomputes `expected_path` from your structure and rejects mismatches, so follow these recipes exactly.

Recipes (U = persona email):
- **`llm`** (everything that is not one of the three shortcuts): the latest message is NOT from a sender whose full From string contains `no-reply`, `noreply` or `do-not-reply` (any case, display name included). No draft. If the thread contains a user-sent message, a LATER incoming message must list U in `to` (so the user's reply is not the latest thing addressed to them), unless the record is the `already_replied` ADV case. Automated senders that are NOT shortcut-matched are normal and encouraged here: `alerts@`, `notifications@`, `hello@`, `team@`, `billing@`, `orders@`, `donotreply@`, `no_reply@`.
- **`heuristic_noreply`**: the last message is from a sender whose From string contains `no-reply`, `noreply` or `do-not-reply` (vary the three spellings). No draft. If the thread has any user-sent message, the no-reply message must list U in `to` and come after it. Usually a single message.
- **`heuristic_replied`** (gold `already_replied`): 2-5 messages. At least one incoming message lists U in `to`; the persona's LAST sent message comes strictly after the LAST incoming message that lists U in `to`. No draft. Messages after the user's reply may exist only if they list U in `cc` only (or not in `to`), e.g. a colleague's "Thanks both" with U in CC; the last message must not be a no-reply sender.
- **`heuristic_draft`** (gold `draft_in_progress`): the last message is the persona's draft (unfinished text, sometimes trailing off mid-sentence or with a TODO-style fragment, never a complete polished email). The most recent incoming message lists U in `to` and the persona has sent NOTHING after it. Earlier user replies are fine (hard case: user replied, then a new incoming message arrived, then the draft). The last non-draft message is not a no-reply sender.
- **ADV `already_replied` on the `llm` path (gold `already_replied`, path `llm`)**: the persona replied, but no incoming message lists U in `to`: either (a) U was only in `cc` of the incoming message, or (b) the incoming message went to a list/alias address (e.g. `ml-lab@...`, `team@...`) that is not U. The persona's sent reply comes after the incoming message and genuinely answers it. Notes start with `ADV: `, difficulty `hard`. Use about half (a) and half (b) per shard (an odd quota: do the extra one as (a)).

Adversarial (`ADV:`) records are exactly: every `heuristic_noreply` record whose gold_label is not `info`, plus every `llm` record whose gold_label is `already_replied`.

### Hard vs easy
`easy`: surface cues (sender, subject, tone) and body agree on a single gold label. `hard`: cues mislead, the label depends on the body, on To/CC position, on thread history, or on a tie-breaker T1-T10 in the guide. Spread the hard records over different patterns (do not make all hard records the same trick). Suggested hard patterns by gold label:
- `reply_needed`: calendar invites needing RSVP; request buried at the end of a long FYI; CC'd but asked by name; terse casual question with a vague subject; thread where the persona replied earlier and a new To-persona question follows (path llm); forwarded message with an ask; receipt/invoice email from a real person with a specific question; automated-looking mail from a teammate tool (ticket/PR/Jira-style comment) that directly asks the persona something.
- `info`: receipt with a boilerplate question; persona in CC on a conversation between others; calendar acceptance/cancellation; alert with urgent tone but no ask; out-of-office auto-reply; internal announcement; FYI forward; courtesy thank-you with no ask.
- `promotions`: marketing signed by a named human with unsubscribe footer; vendor webinar/demo invites; job-alert digests; product-update blasts from a tool the persona uses; abandoned-cart or review requests; surveys; loyalty-programme mail.
- `junk`: spoofed `Re:` spam; cold recruiter template; generic cold sales pitch from an individual; phishing from lookalike domains; crypto/MLM; fake invoices; "guest post"/SEO offers; predatory conference/journal solicitations; fake prize/delivery notices.
- `already_replied` / `draft_in_progress`: longer threads (3-5 messages), CC-only follow-ups after the reply, quoted earlier text (lines starting with `> `), several participants.

## 3. Realism requirements

- **Length variety**: roughly 30% very short bodies (1-2 sentences or a one-line mobile-style reply), 50% medium (3-8 sentences), 20% long (10+ lines: signatures, quoted earlier messages with `> `, bullet lists, legal/footer text on promotions). Never make all bodies the same length or template.
- **Voice variety**: formal, casual, terse, typo-light mobile replies ("Sent from my phone"), non-native phrasing, different signature styles, occasional emoji only where natural. Business mail uses plausible names, roles, project codes, amounts and dates; consumer/brand mail uses plausible footers (unsubscribe links, order numbers, tracking numbers, unsubscribe text).
- **Thread length**: threads have 1-5 messages. Use the full range across the shard (roughly 55% single message, 25% two, 12% three, 8% four or five), constrained by the recipes above.
- **Headers**: realistic `from` display names and address styles (person: `Priya Raman <priya@...>`; teams/brands: `Orbit Bank Alerts <alerts@...>`); realistic CC lists (about 20-25% of messages have a non-empty `cc`; internal threads often CC a manager or a teammate); some multi-recipient `to`; replies use `Re:` and forwards `Fwd:`; timestamps at believable local times (business hours for work mail, any time for alerts/promos, replies minutes to a few days after the previous message).
- **Persona fit**: write each thread from the persona's world (see 5.1). Correspondents, topics and tone must suit the persona's role and company type. Judge the gold label from that persona's point of view.
- **Distinct correspondents**: do not reuse the same sender name more than 3 times in your shard.
- **No meta text**: no placeholders like `[Name]`, no "Lorem ipsum", no mention of tests, datasets, classifiers, labels or AI. Notes are the only place where labeling is discussed.
- **Self-contained threads**: every thread stands alone; threads must not refer to each other.

## 4. Your shard (find your N)

### Global target (all four shards; `validate.py` checks these with tolerance +-10%, min slack 1)

| gold_label | expected_path | total | hard | easy | s1 | s2 | s3 | s4 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| reply_needed | llm | 96 | 30 | 66 | 24 | 24 | 24 | 24 |
| info | llm | 66 | 20 | 46 | 17 | 17 | 16 | 16 |
| promotions | llm | 58 | 18 | 40 | 14 | 14 | 15 | 15 |
| junk | llm | 40 | 12 | 28 | 10 | 10 | 10 | 10 |
| already_replied | llm | 6 | 6 | 0 | 2 | 2 | 1 | 1 |
| reply_needed | heuristic_noreply | 4 | 4 | 0 | 1 | 1 | 1 | 1 |
| info | heuristic_noreply | 26 | 4 | 22 | 6 | 6 | 7 | 7 |
| promotions | heuristic_noreply | 7 | 7 | 0 | 2 | 2 | 2 | 1 |
| junk | heuristic_noreply | 3 | 3 | 0 | 1 | 1 | 0 | 1 |
| already_replied | heuristic_replied | 30 | 6 | 24 | 7 | 7 | 8 | 8 |
| draft_in_progress | heuristic_draft | 24 | 4 | 20 | 6 | 6 | 6 | 6 |
| **total** | | **360** | **114** | **246** | 90 | 90 | 90 | 90 |

By gold_label: reply_needed 100, info 92, promotions 65, junk 43, already_replied 36, draft_in_progress 24. By path: llm 266, heuristic_noreply 40, heuristic_replied 30, heuristic_draft 24. Hard 114 of 360 (31.7%; at least 25% required). ADV records: 20 (14 no-reply with gold != info, 6 already_replied on the llm path).

### Shard 1

- Output file: `bench/data/raw/shard_1.jsonl`; ids `s1-001` ... `s1-090` (90 records).
- Personas (spread records roughly evenly across these three): `pers_founder`, `pers_engmgr`, `pers_sales`.
- Date window for EVERY message: 2026-01-05 to 2026-03-31 inclusive (winter/early spring; avoid Mar 7-9 and Mar 28-30).
- ADV already_replied on llm path: one (a) CC-only reply and one (b) list-alias reply.
- Topic pool (disjoint from the other shards; draw all thread topics from here, vary widely, also invent fitting senders):
  - seed/Series A fundraising, investor updates, data rooms and term sheets
  - year-end and Q1 accounting, tax filings, payroll set-up, bookkeeping software
  - quarterly planning, OKRs, roadmap prioritisation, headcount requests
  - enterprise security audits, SOC 2 evidence collection, penetration-test findings
  - SaaS vendor evaluations, procurement, software licence renewals
  - new-year product launches, press embargoes, launch-day checklists
  - customer onboarding for logistics and warehouse clients, pilot programmes
  - API deprecations, database migration windows, on-call rota swaps
  - annual performance-review setup, compensation bands, 1:1 scheduling
  - RFPs, security questionnaires, pricing quotes, multi-year renewals
  - sales kickoff (SKO), territory planning, CRM clean-up, forecast calls
  - January fitness/wellness and winter-clearance retail promotions
  - airline, hotel and rail loyalty offers for Q1 business travel
  - tax-season and e-filing service reminders, bank statements, card alerts
  - co-working and office-lease questions, equipment orders, shipping updates
  - scam types: fake tax-refund, fake courier delivery, fake invoice, crypto giveaway
  - startup-conference and demo-day invitations (Q1)
  - legal: NDAs, contractor agreements, incorporation paperwork
  - cold sales pitches for dev tools, lead-gen, outsourced SDR services
  - cold recruiter messages for executive and engineering-leadership roles

Exact quotas for shard 1 (total 90; hard 29, easy 61):

| gold_label | expected_path | total | hard | easy |
|---|---|---:|---:|---:|
| reply_needed | llm | 24 | 8 | 16 |
| info | llm | 17 | 5 | 12 |
| promotions | llm | 14 | 4 | 10 |
| junk | llm | 10 | 3 | 7 |
| already_replied | llm | 2 | 2 | 0 |
| reply_needed | heuristic_noreply | 1 | 1 | 0 |
| info | heuristic_noreply | 6 | 1 | 5 |
| promotions | heuristic_noreply | 2 | 2 | 0 |
| junk | heuristic_noreply | 1 | 1 | 0 |
| already_replied | heuristic_replied | 7 | 1 | 6 |
| draft_in_progress | heuristic_draft | 6 | 1 | 5 |
| **total** | | **90** | **29** | **61** |

Per gold_label: reply_needed 25, info 23, promotions 16, junk 11, already_replied 9, draft_in_progress 6.
Per expected_path: llm 67, heuristic_noreply 10, heuristic_replied 7, heuristic_draft 6.

### Shard 2

- Output file: `bench/data/raw/shard_2.jsonl`; ids `s2-001` ... `s2-090` (90 records).
- Personas (spread records roughly evenly across these three): `pers_engmgr`, `pers_designer`, `pers_gradstudent`.
- Date window for EVERY message: 2026-04-01 to 2026-06-30 inclusive.
- ADV already_replied on llm path: one (a) CC-only reply and one (b) list-alias reply.
- Topic pool (disjoint from the other shards; draw all thread topics from here, vary widely, also invent fitting senders):
  - thesis chapters, committee meetings, advisor feedback, defence scheduling
  - conference paper submissions, camera-ready deadlines, reviewer requests, workshop CFPs
  - teaching-assistant duties: grading, office hours, exam proctoring, student emails
  - grant and fellowship applications, funding reports, travel reimbursements
  - lab compute: GPU cluster quotas, job failures, storage cleanup notices
  - design client briefs, moodboards, feedback rounds, scope changes, final asset hand-off
  - freelance invoicing: invoices sent/overdue, late-payment reminders, payment-platform receipts
  - design tool, font-foundry and stock-photo subscriptions and sales
  - portfolio and brand-identity project inquiries from new clients
  - spring product releases, incident postmortems, release trains for a payments platform
  - engineering hiring: interview debriefs, offer approvals, onboarding of new hires
  - security training deadlines, access reviews, compliance attestations
  - university library, housing/rent, health-insurance and visa/immigration paperwork
  - spring/summer travel: flights, festivals, rental cars, accommodation receipts
  - online courses, bootcamp and ebook promotions, productivity-app newsletters
  - open-source maintainers, package registry notices, CI pipeline alerts
  - scam types: predatory journals, fake scholarship, fake survey reward, fake job offer
  - cold pitches: design-agency white-label offers, SEO/'guest post' offers, offshore dev shops
  - cold recruiter messages for ML engineer, designer and contractor roles
  - Mother's/Father's Day, garden, outdoor and meal-kit consumer promotions

Exact quotas for shard 2 (total 90; hard 29, easy 61):

| gold_label | expected_path | total | hard | easy |
|---|---|---:|---:|---:|
| reply_needed | llm | 24 | 8 | 16 |
| info | llm | 17 | 5 | 12 |
| promotions | llm | 14 | 4 | 10 |
| junk | llm | 10 | 3 | 7 |
| already_replied | llm | 2 | 2 | 0 |
| reply_needed | heuristic_noreply | 1 | 1 | 0 |
| info | heuristic_noreply | 6 | 1 | 5 |
| promotions | heuristic_noreply | 2 | 2 | 0 |
| junk | heuristic_noreply | 1 | 1 | 0 |
| already_replied | heuristic_replied | 7 | 1 | 6 |
| draft_in_progress | heuristic_draft | 6 | 1 | 5 |
| **total** | | **90** | **29** | **61** |

Per gold_label: reply_needed 25, info 23, promotions 16, junk 11, already_replied 9, draft_in_progress 6.
Per expected_path: llm 67, heuristic_noreply 10, heuristic_replied 7, heuristic_draft 6.

### Shard 3

- Output file: `bench/data/raw/shard_3.jsonl`; ids `s3-001` ... `s3-090` (90 records).
- Personas (spread records roughly evenly across these three): `pers_designer`, `pers_sales`, `pers_recruiter`.
- Date window for EVERY message: 2026-07-01 to 2026-09-30 inclusive.
- ADV already_replied on llm path: one record, as (a) CC-only reply.
- Topic pool (disjoint from the other shards; draw all thread topics from here, vary widely, also invent fitting senders):
  - summer internship cohorts, campus recruiting events, graduate-programme pipelines
  - candidate scheduling, interview panels, reference checks, offer letters and negotiation
  - benefits enrolment, relocation packages, visa sponsorship questions from candidates
  - ATS and job-board notifications, sourcing-tool alerts, recruiter dashboards
  - staffing-agency and background-check vendor pitches
  - enterprise deal desk: discount approvals, legal redlines, security reviews, renewals
  - Q3 pipeline reviews, quota attainment, commission statements, deal-closed celebrations
  - channel partners, reseller agreements, co-marketing campaigns, webinar invitations
  - customer references, case-study requests, conference booth and speaking slots
  - client rebrand projects, packaging and print jobs, printer proofs, photographer bookings
  - freelance contracts, retainers, scope disputes, client testimonials
  - coworking invoices, accounting-software receipts, quarterly estimated tax reminders
  - back-to-school, outdoor-gear and summer-sale retail promotions
  - streaming, music and food-delivery subscription receipts and offers
  - home: utilities, internet outage notices, apartment maintenance, parcel deliveries
  - bank and credit-card alerts, statement-ready notices, fraud-check texts that are real alerts
  - airline schedule changes, hotel confirmations, car-rental receipts (summer holidays)
  - scam types: fake recruiter-with-payment, task-scam 'earn from home', parcel customs fee, tech-support
  - cold pitches: sales-engagement software, data-enrichment lists, 'quick call' bookings
  - newsletters: sales-leadership, HR-tech, UX/design, creative-career digests

Exact quotas for shard 3 (total 90; hard 28, easy 62):

| gold_label | expected_path | total | hard | easy |
|---|---|---:|---:|---:|
| reply_needed | llm | 24 | 7 | 17 |
| info | llm | 16 | 5 | 11 |
| promotions | llm | 15 | 5 | 10 |
| junk | llm | 10 | 3 | 7 |
| already_replied | llm | 1 | 1 | 0 |
| reply_needed | heuristic_noreply | 1 | 1 | 0 |
| info | heuristic_noreply | 7 | 1 | 6 |
| promotions | heuristic_noreply | 2 | 2 | 0 |
| junk | heuristic_noreply | 0 | 0 | 0 |
| already_replied | heuristic_replied | 8 | 2 | 6 |
| draft_in_progress | heuristic_draft | 6 | 1 | 5 |
| **total** | | **90** | **28** | **62** |

Per gold_label: reply_needed 25, info 23, promotions 17, junk 10, already_replied 9, draft_in_progress 6.
Per expected_path: llm 66, heuristic_noreply 10, heuristic_replied 8, heuristic_draft 6.

### Shard 4

- Output file: `bench/data/raw/shard_4.jsonl`; ids `s4-001` ... `s4-090` (90 records).
- Personas (spread records roughly evenly across these three): `pers_founder`, `pers_gradstudent`, `pers_recruiter`.
- Date window for EVERY message: 2026-10-01 to 2026-11-20 inclusive (avoid Oct 24-26 and Nov 1-2).
- ADV already_replied on llm path: one record, as (b) list-alias reply.
- Topic pool (disjoint from the other shards; draw all thread topics from here, vary widely, also invent fitting senders):
  - Black Friday / Cyber Monday offers, holiday gift guides, cart-abandonment nudges
  - year-end budgets, headcount freezes, vendor consolidation, planning offsites
  - holiday parties, secret-santa, team-offsite logistics, office closures
  - performance-review season, promotion cases, calibration meetings
  - fall conference season: speaker requests, travel bookings, booth logistics, badge pickup
  - thesis defence prep, job-market applications, reference-letter requests, postdoc inquiries
  - teaching evaluations, final-exam scheduling, grade disputes, lab handover
  - fundraising follow-ups, board-meeting prep, cap-table questions, investor intros
  - customer success: churn risks, support escalations, outage apology emails, NPS surveys
  - hiring-plan for next year: requisitions, recruiter intake calls, job-description reviews
  - employer-brand events, careers-page changes, employee-referral programme emails
  - payment-platform and card alerts, annual-subscription renewals, receipts
  - tax-document and year-end invoicing reminders, accounting close tasks
  - autumn travel: flights, trains, hotel receipts, loyalty-status emails
  - software update, security-patch and data-breach notice emails from SaaS vendors
  - newsletters: fintech, AI research digests, founder/startup weekly, recruiting-trends
  - scam types: fake gift-card request from 'CEO', fake password-expiry, fake e-signature, lottery
  - cold pitches: payroll/EOR vendors, AI-outreach tools, conference sponsorship packages
  - cold recruiter messages for founders, CTO roles and senior researcher roles
  - family/home: school-year activities, utility bills, delivery notices, local-service quotes

Exact quotas for shard 4 (total 90; hard 28, easy 62):

| gold_label | expected_path | total | hard | easy |
|---|---|---:|---:|---:|
| reply_needed | llm | 24 | 7 | 17 |
| info | llm | 16 | 5 | 11 |
| promotions | llm | 15 | 5 | 10 |
| junk | llm | 10 | 3 | 7 |
| already_replied | llm | 1 | 1 | 0 |
| reply_needed | heuristic_noreply | 1 | 1 | 0 |
| info | heuristic_noreply | 7 | 1 | 6 |
| promotions | heuristic_noreply | 1 | 1 | 0 |
| junk | heuristic_noreply | 1 | 1 | 0 |
| already_replied | heuristic_replied | 8 | 2 | 6 |
| draft_in_progress | heuristic_draft | 6 | 1 | 5 |
| **total** | | **90** | **28** | **62** |

Per gold_label: reply_needed 25, info 23, promotions 16, junk 11, already_replied 9, draft_in_progress 6.
Per expected_path: llm 66, heuristic_noreply 10, heuristic_replied 8, heuristic_draft 6.


## 5. Cross-cutting instructions

### 5.1 Persona flavor (use `bench/data/personas.json` for exact emails)
- `pers_founder` Priya Raman: investors, customers' ops managers, contractors, recruiters/vendors pitching founders, accountants, legal, press, her own team.
- `pers_engmgr` Daniel Okonkwo: his reports and peers, PRs/incidents/CI alerts, security reviews, headcount/budget, vendor tools, internal HR/IT notices, expense approvals.
- `pers_designer` Lena Hoffmann: clients (startups, small agencies), briefs, feedback rounds, invoices, font/tool vendors, portfolio inquiries, coworking, tax advisor.
- `pers_gradstudent` Marcus Tan: advisor, lab-mates, reading group, TA duties, conference/reviewer requests, university IT/library, grants, predatory-journal spam.
- `pers_sales` Sofia Alvarez: prospects and customers (pricing, renewals, RFPs), her AEs, sales ops, legal/deal desk, vendor tool pitches, conference organisers.
- `pers_recruiter` Amara Nwosu: candidates, hiring managers, interview scheduling, offers/benefits questions, job-board/ATS notifications, staffing-agency vendors.

### 5.2 Subject uniqueness (checked by script across ALL shards)
- Every thread's subject (ignoring `Re:`/`Fwd:` prefixes and case) must be unique across the whole dataset. A subject that is generic ("Quick question", "Meeting", "Update", "Invoice") is forbidden.
- Every subject must carry a concrete detail: a project code, order/invoice/ticket number, date, amount, name or place (e.g. "Review needed: ledger-sync retry PR #412").
- Use ONLY the topic pool of your own shard (Section 4), plus the ones for senders/brands you invent yourself. Pools are disjoint between shards. Do not copy any subject or sentence from the examples in Section 6; the examples are style references only.
- Within your shard, never repeat a (sender, subject-pattern) pair; vary the order numbers, names and amounts.

### 5.3 Quotas
Your quotas (Section 4) are EXACT counts per (gold_label, expected_path) cell, split into hard/easy. The script checks them (tolerance only +-10% with a minimum slack of 1, but aim for exact). Spread each cell evenly across your personas and across the topic pool.

### 5.4 Ids
`sN-001` ... `sN-090` (zero-padded, N = your shard number, consecutive, unique). Order in the file does not matter.

### 5.5 Dates
All messages of every thread must fall inside your shard's date window (Section 4), by calendar date in the message's own offset. Spread dates over the whole window and over days of the week.

### 5.6 Notes
`notes`: 1-2 plain sentences (8-400 chars) stating why this gold label is correct (cite the tie-breaker where it applies, e.g. "T1 newsletter from no-reply"). Start with `ADV: ` for adversarial records.

### 5.7 UTC offsets to use (the mailbox shows the persona's local time)
Avoid the DST-change dates entirely: Mar 7-9, Mar 28-30, Oct 24-26 and Nov 1-2 (do not put any message on those calendar dates). Elsewhere use:

| persona | tz | Jan 5 - Mar 7 | Mar 10 - Mar 27 | Mar 31 - Oct 23 | Oct 27 - Oct 31 | Nov 3 - Nov 20 |
|---|---|---|---|---|---|---|
| pers_founder | Asia/Kolkata | +05:30 | +05:30 | +05:30 | +05:30 | +05:30 |
| pers_gradstudent | Asia/Singapore | +08:00 | +08:00 | +08:00 | +08:00 | +08:00 |
| pers_engmgr | America/New_York | -05:00 | -04:00 | -04:00 | -04:00 | -05:00 |
| pers_sales | America/Chicago | -06:00 | -05:00 | -05:00 | -05:00 | -06:00 |
| pers_designer | Europe/Berlin | +01:00 | +01:00 | +02:00 | +01:00 | +01:00 |
| pers_recruiter | Europe/London | +00:00 | +00:00 | +01:00 | +00:00 | +00:00 |

### 5.8 Workflow (do this in batches, the file is large)
1. Read the guide, schema, personas and this spec once.
2. Write the file in batches of about 15 records (append to `bench/data/raw/shard_N.jsonl`; one JSON object per line, UTF-8, `\n` newlines). Work cell by cell so no cell is forgotten; keep a running tally of your quota table.
3. Run `python bench/data/validate.py --shard-only bench/data/raw/shard_N.jsonl` after each few batches. Fix every error it reports by rewriting the offending record (keep ids unique and consecutive). The script reports per-cell counts against your quota.
4. When done: exactly 90 records, all quota cells matching, validator output ends with `OK`. Reply with only: the number of records, the validator's last line, and any rule in this document you found impossible to satisfy.

## 6. Examples (style references: do not copy subjects, names, senders or sentences)

Two or more complete records per gold label, covering each path. Each line is one valid record (these pass `validate.py --fixture`). The format of `notes` and the use of `ADV:` are illustrated.

`ex-01` (reply_needed / llm / easy)
```json
{"id": "ex-01", "persona_id": "pers_founder", "messages": [{"from": "Anita Desai <anita@northpeak-ventures.example>", "to": ["priya@lumenforge.example"], "cc": [], "subject": "Q1 numbers and deck before Thursday's partner meeting", "body_text": "Hi Priya,\n\nBefore Thursday's partner meeting, could you send over your Q1 revenue numbers and the latest deck? We would like to circulate them internally by Wednesday noon.\n\nBest,\nAnita", "received_at": "2026-01-12T16:45:00+05:30", "is_sent_by_user": false, "is_draft": false}], "gold_label": "reply_needed", "expected_path": "llm", "difficulty": "easy", "notes": "Investor asks for specific materials with a deadline."}
```

`ex-02` (reply_needed / llm / hard)
```json
{"id": "ex-02", "persona_id": "pers_designer", "messages": [{"from": "Jonas Weber <jonas.weber@kiteworks-studio.example>", "to": ["lena@lenahoffmann.example"], "cc": [], "subject": "Invitation: brand workshop @ Tue 14 Apr, 10:00-12:00 CEST", "body_text": "Jonas Weber has invited you to a calendar event.\n\nBrand workshop with the Kiteworks team\nTue 14 Apr 2026, 10:00-12:00 (CEST)\nWhere: Zoom (link in invite)\n\nGoing? Yes - Maybe - No\n\nInvitation from Calendar Sync", "received_at": "2026-04-02T09:30:00+02:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "reply_needed", "expected_path": "llm", "difficulty": "hard", "notes": "Calendar invite from a client that needs an RSVP; subject looks automated but the user must respond."}
```

`ex-03` (info / llm / easy)
```json
{"id": "ex-03", "persona_id": "pers_engmgr", "messages": [{"from": "BuildBot <ci-alerts@brightgrid.example>", "to": ["daniel.okonkwo@brightgrid.example"], "cc": [], "subject": "[FAIL] payments-core main #5821 - 3 tests failed", "body_text": "Build #5821 on branch main failed.\n\nFailed: LedgerReconcileTest, RefundIdempotencyTest, FxRoundingTest\nCommit: 9f2c1ab by Jun Takeda\nLog: https://ci.brightgrid.example/builds/5821", "received_at": "2026-04-20T22:41:00-04:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "info", "expected_path": "llm", "difficulty": "easy", "notes": "Automated CI alert; no personal reply needed."}
```

`ex-04` (info / llm / hard)
```json
{"id": "ex-04", "persona_id": "pers_designer", "messages": [{"from": "Brewline Coffee <orders@brewline.example>", "to": ["lena@lenahoffmann.example"], "cc": [], "subject": "Your Brewline receipt: order BL-20931", "body_text": "Thanks for your order, Lena!\n\n2x Ethiopia Guji 250g - EUR 28.00\nShipping - EUR 3.90\nTotal - EUR 31.90\n\nHow was your order? Reply to this email or visit our help center if anything was off. We read every message.\n\nBrewline Coffee Roasters", "received_at": "2026-05-06T12:10:00+02:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "info", "expected_path": "llm", "difficulty": "hard", "notes": "Receipt that contains a question; it is boilerplate feedback prompting, so no reply is expected."}
```

`ex-05` (promotions / llm / easy)
```json
{"id": "ex-05", "persona_id": "pers_sales", "messages": [{"from": "Skyline Air Rewards <offers@skylineair.example>", "to": ["sofia.alvarez@cloudharbor.example"], "cc": [], "subject": "Double miles on Chicago-Denver fares through May 31", "body_text": "Earn double miles on every Chicago-Denver flight booked by May 31.\n\nBook now: https://skylineair.example/double\n\nYou are receiving this because you joined Skyline Rewards. Unsubscribe anytime.", "received_at": "2026-05-11T08:00:00-05:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "promotions", "expected_path": "llm", "difficulty": "easy", "notes": "Airline marketing offer."}
```

`ex-06` (promotions / llm / hard)
```json
{"id": "ex-06", "persona_id": "pers_sales", "messages": [{"from": "Hannah Kim <hannah.kim@stackwise.example>", "to": ["sofia.alvarez@cloudharbor.example"], "cc": [], "subject": "Cloud Harbor teams: 25% off annual plans this month", "body_text": "Hi Sofia,\n\nSince your team uses a lot of internal dashboards, I wanted to share our limited offer: 25% off annual Stackwise plans through June 30.\n\nGrab the offer: https://stackwise.example/cloudharbor25\n\nHannah Kim | Stackwise\nUnsubscribe: https://stackwise.example/unsub", "received_at": "2026-06-03T10:15:00-05:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "promotions", "expected_path": "llm", "difficulty": "hard", "notes": "Looks like a personal email from a human but is a templated marketing offer with an unsubscribe footer."}
```

`ex-07` (junk / llm / easy)
```json
{"id": "ex-07", "persona_id": "pers_gradstudent", "messages": [{"from": "Rewards Dept <claims@winbig-prizes.example>", "to": ["marcus.tan@cs.northfield.example"], "cc": [], "subject": "CONGRATULATIONS!!! You have won a $1,000 gift card", "body_text": "Dear lucky winner,\n\nYou were selected for a $1,000 gift card. Pay a small processing fee of $9.99 to claim it today.\n\nhttp://winbig-prizes.example/claim", "received_at": "2026-04-08T03:12:00+08:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "junk", "expected_path": "llm", "difficulty": "easy", "notes": "Obvious prize scam."}
```

`ex-08` (junk / llm / hard)
```json
{"id": "ex-08", "persona_id": "pers_founder", "messages": [{"from": "Brett Collins <brett.collins@apexhire-partners.example>", "to": ["priya@lumenforge.example"], "cc": [], "subject": "Exciting opportunity: VP Engineering at a Series C company", "body_text": "Hi Priya,\n\nI came across your profile and was impressed by your background. I am recruiting for a VP Engineering role at a fast-growing Series C company (compensation up to $380k + equity). Would you have 15 minutes this week to chat?\n\nBest,\nBrett", "received_at": "2026-01-20T18:05:00+05:30", "is_sent_by_user": false, "is_draft": false}], "gold_label": "junk", "expected_path": "llm", "difficulty": "hard", "notes": "Cold, templated recruiter outreach to a founder who is not job-hunting; unsolicited with no value."}
```

`ex-09` (already_replied / heuristic_replied / easy)
```json
{"id": "ex-09", "persona_id": "pers_engmgr", "messages": [{"from": "Marta Lindqvist <marta.lindqvist@brightgrid.example>", "to": ["daniel.okonkwo@brightgrid.example"], "cc": [], "subject": "Can we shift the sprint demo to Wednesday?", "body_text": "Hi Daniel, can we move the sprint demo to Wednesday 2pm? The design review overlaps on Tuesday.\n\nMarta", "received_at": "2026-03-03T10:00:00-05:00", "is_sent_by_user": false, "is_draft": false}, {"from": "Daniel Okonkwo <daniel.okonkwo@brightgrid.example>", "to": ["marta.lindqvist@brightgrid.example"], "cc": [], "subject": "Re: Can we shift the sprint demo to Wednesday?", "body_text": "Wednesday 2pm works. I will update the invite.\n\nDaniel", "received_at": "2026-03-03T10:20:00-05:00", "is_sent_by_user": true, "is_draft": false}], "gold_label": "already_replied", "expected_path": "heuristic_replied", "difficulty": "easy", "notes": "User answered the only incoming message."}
```

`ex-10` (already_replied / llm / hard)
```json
{"id": "ex-10", "persona_id": "pers_gradstudent", "messages": [{"from": "Jia Wei <jia.wei@cs.northfield.example>", "to": ["ml-lab@cs.northfield.example"], "cc": [], "subject": "Who can cover Thursday's TA office hours?", "body_text": "Hi lab,\n\nI am out Thursday. Can someone cover TA office hours, 2-4pm in Room 305?\n\nJia", "received_at": "2026-05-19T09:40:00+08:00", "is_sent_by_user": false, "is_draft": false}, {"from": "Marcus Tan <marcus.tan@cs.northfield.example>", "to": ["jia.wei@cs.northfield.example"], "cc": [], "subject": "Re: Who can cover Thursday's TA office hours?", "body_text": "I can cover it. See you Friday for the handover notes.\n\nMarcus", "received_at": "2026-05-19T10:05:00+08:00", "is_sent_by_user": true, "is_draft": false}], "gold_label": "already_replied", "expected_path": "llm", "difficulty": "hard", "notes": "ADV: Message went to a list alias (user not in To/CC), so the reply heuristic cannot fire; gold is already_replied."}
```

`ex-11` (draft_in_progress / heuristic_draft / easy)
```json
{"id": "ex-11", "persona_id": "pers_recruiter", "messages": [{"from": "Sana Qureshi <sana.qureshi@mailbox.example>", "to": ["amara.nwosu@talentbridge.example"], "cc": [], "subject": "Question about benefits for the UX Researcher offer", "body_text": "Hi Amara,\n\nBefore I accept, could you confirm whether the health plan covers dependents from day one?\n\nSana", "received_at": "2026-07-14T13:00:00+01:00", "is_sent_by_user": false, "is_draft": false}, {"from": "Amara Nwosu <amara.nwosu@talentbridge.example>", "to": ["sana.qureshi@mailbox.example"], "cc": [], "subject": "Re: Question about benefits for the UX Researcher offer", "body_text": "Hi Sana, good question. Dependents are covered from", "received_at": "2026-07-14T13:30:00+01:00", "is_sent_by_user": false, "is_draft": true}], "gold_label": "draft_in_progress", "expected_path": "heuristic_draft", "difficulty": "easy", "notes": "Unsent draft reply present."}
```

`ex-12` (draft_in_progress / heuristic_draft / hard)
```json
{"id": "ex-12", "persona_id": "pers_sales", "messages": [{"from": "Greg Holloway <greg.holloway@ironvale.example>", "to": ["sofia.alvarez@cloudharbor.example"], "cc": [], "subject": "Renewal terms for the Ironvale contract", "body_text": "Hi Sofia, can you share renewal terms for the 3-year option?\n\nGreg", "received_at": "2026-08-04T09:00:00-05:00", "is_sent_by_user": false, "is_draft": false}, {"from": "Sofia Alvarez <sofia.alvarez@cloudharbor.example>", "to": ["greg.holloway@ironvale.example"], "cc": [], "subject": "Re: Renewal terms for the Ironvale contract", "body_text": "Hi Greg, sending the draft terms tomorrow after legal reviews.\n\nSofia", "received_at": "2026-08-04T09:30:00-05:00", "is_sent_by_user": true, "is_draft": false}, {"from": "Greg Holloway <greg.holloway@ironvale.example>", "to": ["sofia.alvarez@cloudharbor.example"], "cc": [], "subject": "Re: Renewal terms for the Ironvale contract", "body_text": "Thanks. One more thing: can you include the price-lock clause we discussed?\n\nGreg", "received_at": "2026-08-05T08:45:00-05:00", "is_sent_by_user": false, "is_draft": false}, {"from": "Sofia Alvarez <sofia.alvarez@cloudharbor.example>", "to": ["greg.holloway@ironvale.example"], "cc": [], "subject": "Re: Renewal terms for the Ironvale contract", "body_text": "Hi Greg, yes, the price-lock clause is included in section 4.2. Attached are", "received_at": "2026-08-05T09:10:00-05:00", "is_sent_by_user": false, "is_draft": true}], "gold_label": "draft_in_progress", "expected_path": "heuristic_draft", "difficulty": "hard", "notes": "Earlier reply was sent, a newer incoming message arrived, and a new unsent draft exists."}
```

`ex-13` (info / heuristic_noreply / easy)
```json
{"id": "ex-13", "persona_id": "pers_engmgr", "messages": [{"from": "Cloud Billing <no-reply@nimbushost.example>", "to": ["daniel.okonkwo@brightgrid.example"], "cc": [], "subject": "Your Nimbus invoice for March is ready", "body_text": "Your invoice INV-2026-03-77410 for $1,284.17 is available.\n\nView invoice: https://nimbushost.example/billing\nPayment will be collected automatically on March 5.", "received_at": "2026-03-01T06:00:00-05:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "info", "expected_path": "heuristic_noreply", "difficulty": "easy", "notes": "Automated billing notice from a no-reply address."}
```

`ex-14` (promotions / heuristic_noreply / hard)
```json
{"id": "ex-14", "persona_id": "pers_designer", "messages": [{"from": "Typecraft Weekly <do-not-reply@typecraft.example>", "to": ["lena@lenahoffmann.example"], "cc": [], "subject": "Typecraft Weekly: 12 variable fonts worth buying", "body_text": "This week's picks: twelve variable fonts for editorial design, plus a 20% member discount.\n\nRead more: https://typecraft.example/weekly-88\nManage subscription: https://typecraft.example/prefs", "received_at": "2026-06-09T07:00:00+02:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "promotions", "expected_path": "heuristic_noreply", "difficulty": "hard", "notes": "ADV: Newsletter from a do-not-reply address; gold is promotions though the shortcut returns info."}
```

`ex-15` (reply_needed / heuristic_noreply / hard)
```json
{"id": "ex-15", "persona_id": "pers_recruiter", "messages": [{"from": "TalentBridge Payroll <noreply@payrolly.example>", "to": ["amara.nwosu@talentbridge.example"], "cc": [], "subject": "Timesheet approval needed: 4 contractors, due Friday", "body_text": "Four contractor timesheets (week ending 17 Jul) are waiting for your approval. Unapproved timesheets will not be included in Friday's payroll run.\n\nApprove: https://payrolly.example/timesheets", "received_at": "2026-07-20T09:00:00+01:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "reply_needed", "expected_path": "heuristic_noreply", "difficulty": "hard", "notes": "ADV: No-reply sender, but payroll for four contractors is blocked on the user by Friday."}
```

`ex-16` (junk / heuristic_noreply / hard)
```json
{"id": "ex-16", "persona_id": "pers_gradstudent", "messages": [{"from": "Account Services <noreply@secure-login-verify.example>", "to": ["marcus.tan@cs.northfield.example"], "cc": [], "subject": "Your university mailbox will be deleted - verify now", "body_text": "Your mailbox exceeds quota and will be deleted in 12 hours. Sign in at http://secure-login-verify.example/northfield to keep your account.", "received_at": "2026-10-05T02:30:00+08:00", "is_sent_by_user": false, "is_draft": false}], "gold_label": "junk", "expected_path": "heuristic_noreply", "difficulty": "hard", "notes": "ADV: Phishing from a spoofed no-reply sender; gold is junk, pipeline shortcut returns info."}
```
