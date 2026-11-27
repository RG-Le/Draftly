# -*- coding: utf-8 -*-
"""12 incoming threads for Daniel Okonkwo (pers_engmgr). Same conventions as threads_founder.py."""

THREADS = [
    {
        "id": "engmgr-01", "subject": "Follow-up: Ledgerline API demo", "date": "2026-11-25 15:10",
        "sender": ["Corinne", "Walsh"],
        "msgs": [("in", "Corinne Walsh <corinne@ledgerline.example>",
                  "Hi Daniel,\n\nFollowing up on my note from last week. I can offer a live demo on Tuesday 9 December at "
                  "2:00 pm ET, and a 14-day sandbox so your engineers can test the reconciliation API. Pricing is "
                  "$0.012 per transaction after the first 100,000 per month.\n\nWould that work for you?\n\nBest,\n"
                  "Corinne Walsh\nAccount Executive, Ledgerline")],
        "facts": ["The demo is offered on Tuesday 9 December at 2:00 pm ET.",
                  "The offer includes a 14-day sandbox."],
        "unknowns": ["Whether Daniel will attend the demo or is interested in the product."],
    },
    {
        "id": "engmgr-02", "subject": "PTO request: 22 Dec to 2 Jan", "date": "2026-11-26 09:20",
        "sender": ["Tomasz", "Kowalski"],
        "msgs": [("in", "Tomasz Kowalski <tomasz.kowalski@brightgrid.example>",
                  "Hi Daniel,\n\nI would like to take PTO from 22 December to 2 January. I know my on-call rotation week "
                  "is 15 to 21 December, so I will be going straight from on-call into leave. I have asked Imani to cover "
                  "the release on 18 December.\n\nThanks,\nTomasz")],
        "facts": ["The requested leave runs from 22 December to 2 January.",
                  "Tomasz's on-call week is 15 to 21 December.",
                  "Imani has been asked to cover the 18 December release."],
        "unknowns": ["Whether Daniel approves the PTO request.",
                     "Whether Imani has agreed to cover the release (Tomasz only says he has asked her)."],
    },
    {
        "id": "engmgr-03", "subject": "Re: Headcount for Q1", "date": "2026-11-26 14:00",
        "sender": ["Lucia", "Fernandes"],
        "msgs": [("in", "Lucia Fernandes <lucia.fernandes@brightgrid.example>",
                  "Hi Daniel, which roles do you want to prioritise for Q1 hiring?\n\nLucia"),
                 ("me", "Hi Lucia,\n\nI can support two backend hires in Q1, but not the SRE role until the Q2 budget is "
                        "approved.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
                 ("in", "Lucia Fernandes <lucia.fernandes@brightgrid.example>",
                  "Thanks. Finance can confirm 2 backend requisitions at a $165k average loaded budget each.\n\nFor the "
                  "SRE role: would you rather defer it to Q2 or scope it down to a 6-month contractor? We need your "
                  "decision by Thursday 4 December.\n\nLucia")],
        "facts": ["Daniel previously said two backend hires in Q1 and no SRE hire until the Q2 budget is approved.",
                  "Finance confirmed 2 backend requisitions at a $165k average loaded budget each.",
                  "The decision on the SRE role is needed by Thursday 4 December."],
        "unknowns": ["Whether Daniel chooses to defer the SRE role to Q2 or hire a 6-month contractor."],
    },
    {
        "id": "engmgr-04", "subject": "Settlement file delay on 24 November", "date": "2026-11-27 10:40",
        "sender": ["Rachel", "Adeyemi"],
        "msgs": [("in", "Rachel Adeyemi <rachel.adeyemi@partnerbank.example>",
                  "Dear Daniel,\n\nThe settlement file for 24 November reached us 3 hours and 40 minutes late. Our "
                  "reconciliation team needs a written root-cause analysis by Friday 12 December for our audit "
                  "trail.\n\nPlease confirm you can provide this.\n\nKind regards,\nRachel Adeyemi\nOperations, PartnerBank")],
        "facts": ["The settlement file for 24 November arrived 3 hours 40 minutes late.",
                  "A written root-cause analysis is requested by Friday 12 December."],
        "unknowns": ["The actual root cause of the delay (the thread does not state one).",
                     "Whether Daniel commits to delivering the analysis by 12 December."],
    },
    {
        "id": "engmgr-05", "subject": "Staff Engineer panel: please pick a slot", "date": "2026-11-26 16:30",
        "sender": ["Hannah", "Brooks"],
        "msgs": [("in", "Hannah Brooks <hannah.brooks@brightgrid.example>",
                  "Hi Daniel,\n\nThe Staff Engineer candidate can do a one-hour panel with you at any of these times "
                  "(Eastern):\n\n- Monday 8 December, 10:00 to 11:00\n- Tuesday 9 December, 14:00 to 15:00\n- Thursday 11 "
                  "December, 11:00 to 12:00\n\nPlease let me know which works so I can send the invite.\n\nHannah")],
        "facts": ["The three offered slots are Monday 8 December 10:00, Tuesday 9 December 14:00 and Thursday 11 "
                  "December 11:00 (Eastern)."],
        "unknowns": ["Which of the three slots Daniel chooses."],
    },
    {
        "id": "engmgr-06", "subject": "Re: Async fraud scoring", "date": "2026-11-27 08:55",
        "sender": ["Chidi", "Eze"],
        "msgs": [("in", "Chidi Eze <chidi.eze@brightgrid.example>",
                  "Daniel,\n\nI have been thinking about moving fraud scoring behind the async queue. I disagree with "
                  "the plan: it adds up to 400 ms of eventual consistency on blocked cards, and support will see "
                  "customers whose cards stay usable after a block.\n\nCan we discuss before the sprint starts on Monday "
                  "1 December?\n\nChidi")],
        "facts": ["Chidi's objection is up to 400 ms of eventual consistency on blocked cards.",
                  "Chidi wants to discuss before the sprint starts on Monday 1 December."],
        "unknowns": ["Whether Daniel changes the plan or agrees with Chidi's objection.",
                     "A specific meeting time (none is offered in the thread)."],
    },
    {
        "id": "engmgr-07", "subject": "Re: SOC 2 evidence request", "date": "2026-11-27 13:10",
        "sender": ["Grace", "Liu"],
        "msgs": [("in", "Grace Liu <grace.liu@auditpartners.example>",
                  "Hi Daniel, please upload the access-review and change-management evidence for the SOC 2 Type II "
                  "audit.\n\nGrace"),
                 ("me", "Hi Grace,\n\nI will have the access-review evidence uploaded by Wednesday 3 December. The "
                        "change-management export will take longer, and I expect to deliver it by Thursday 4 "
                        "December.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
                 ("in", "Grace Liu <grace.liu@auditpartners.example>",
                  "Thanks Daniel. The auditors' fieldwork closes on 12 December, and they would like the "
                  "change-management evidence by Monday 1 December if possible. Can you bring that date forward?\n\nGrace")],
        "facts": ["Daniel previously committed to access-review evidence by Wednesday 3 December.",
                  "Daniel previously expected the change-management evidence by Thursday 4 December.",
                  "Grace asks for the change-management evidence by Monday 1 December."],
        "unknowns": ["Whether Daniel can bring the change-management delivery forward to 1 December."],
    },
    {
        "id": "engmgr-08", "subject": "Promotion packet feedback", "date": "2026-11-26 11:35",
        "sender": ["Imani", "Okafor"],
        "msgs": [("in", "Imani Okafor <imani.okafor@brightgrid.example>",
                  "Hi Daniel,\n\nI submitted my promotion packet on 20 November. The committee meets on 16 December. Could "
                  "you share feedback on the packet before then so that I have time to revise it?\n\nThank you,\nImani")],
        "facts": ["The packet was submitted on 20 November.",
                  "The committee meets on 16 December."],
        "unknowns": ["The content of Daniel's feedback on the packet (he has not given any in the thread).",
                     "A specific date by which Daniel will send feedback."],
    },
    {
        "id": "engmgr-09", "subject": "Penetration test summary request", "date": "2026-11-25 17:45",
        "sender": ["Mark", "Dietrich"],
        "msgs": [("in", "Mark Dietrich <mark.dietrich@harborinsurance.example>",
                  "Dear Daniel,\n\nAs part of our annual vendor risk review, please send your latest third-party "
                  "penetration test summary and confirm whether any critical findings remain open. Our review closes "
                  "on Wednesday 10 December.\n\nThank you,\nMark Dietrich\nVendor Risk, Harbor Insurance")],
        "facts": ["Mark requests the latest third-party penetration test summary.",
                  "Mark asks whether any critical findings are open.",
                  "The review closes on Wednesday 10 December."],
        "unknowns": ["Whether any critical findings are open (not stated in the thread).",
                     "The date or results of the most recent penetration test."],
    },
    {
        "id": "engmgr-10", "subject": "Ledger migration status for the exec update", "date": "2026-11-27 07:50",
        "sender": ["Gabriel", "Santos"],
        "msgs": [("in", "Gabriel Santos <gabriel.santos@brightgrid.example>",
                  "Daniel,\n\nI need a one-paragraph status on the ledger migration for tomorrow's exec update, plus "
                  "your confidence that we hit the 15 January cutover. As far as I can see, 7 of 11 services are "
                  "migrated.\n\nGabriel")],
        "facts": ["7 of 11 services are migrated.",
                  "The planned cutover date is 15 January."],
        "unknowns": ["Daniel's confidence level or risk assessment for the cutover.",
                     "Which services remain or any specific blockers (the thread does not say)."],
    },
    {
        "id": "engmgr-11", "subject": "Speaker invitation: PayConf Boston", "date": "2026-11-24 12:20",
        "sender": ["Elena", "Voss"],
        "msgs": [("in", "Elena Voss <elena.voss@payconf.example>",
                  "Dear Daniel,\n\nWe would be delighted to have you speak at PayConf Boston on Thursday 4 March 2027. The "
                  "slot is 25 minutes plus 5 minutes of Q&A. We cover travel costs up to $1,200.\n\nCould you let us know "
                  "whether you are interested?\n\nBest regards,\nElena Voss\nProgram Director, PayConf")],
        "facts": ["The talk is on Thursday 4 March 2027 in Boston.",
                  "The slot is 25 minutes plus 5 minutes of Q&A.",
                  "Travel costs are covered up to $1,200."],
        "unknowns": ["Whether Daniel accepts the invitation or what topic he would present."],
    },
    {
        "id": "engmgr-12", "subject": "Sprint planning: over capacity", "date": "2026-11-27 15:25",
        "sender": ["Aisha", "Rahman"],
        "msgs": [("in", "Aisha Rahman <aisha.rahman@brightgrid.example>",
                  "Hi Daniel,\n\nFor planning on Tuesday 2 December: our capacity is 34 story points but we have 52 "
                  "committed. Which items should drop? Candidates are SSO migration (13 points), audit log export (8 "
                  "points) and the retry dashboard (5 points).\n\nAisha")],
        "facts": ["Capacity is 34 story points against 52 committed.",
                  "The candidates to drop are SSO migration (13), audit log export (8) and retry dashboard (5)."],
        "unknowns": ["Which items Daniel decides to drop."],
    },
]
