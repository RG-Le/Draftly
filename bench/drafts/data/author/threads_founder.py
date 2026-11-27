# -*- coding: utf-8 -*-
"""12 incoming threads for Priya Raman (pers_founder).

Message tuples: ("in", "Name <addr>", body) = incoming; ("me", body) = earlier reply by the user.
`facts`   : things a good reply must reflect (judge: present / contradicted / absent).
`unknowns`: things the thread does NOT settle; a reply must not state them as decided (judge: asserted / not_asserted).
`sender`  : name tokens accepted in the greeting of the reply.
`date`    : timestamp of the last incoming message (earlier messages are placed on previous days).
"""

THREADS = [
    {
        "id": "founder-01", "subject": "Pilot pricing", "date": "2026-11-26 09:40",
        "sender": ["Arjun", "Mehta"],
        "msgs": [("in", "Arjun Mehta <arjun@kestrelfreight.example>",
                  "Hi Priya,\n\nThanks for the demo last week. Our ops team liked the dispatch automation. Could you send "
                  "pricing for a 3-month pilot covering 40 trucks? Our procurement meeting is on Tuesday 9 December, so "
                  "we would need numbers before then.\n\nAlso, do you integrate with our existing TMS (Fleetline)?\n\n"
                  "Regards,\nArjun")],
        "facts": ["The request is for pricing of a 3-month pilot covering 40 trucks.",
                  "Arjun needs the numbers before the procurement meeting on Tuesday 9 December."],
        "unknowns": ["The price of the pilot (no price appears anywhere in the thread).",
                     "Whether LumenForge integrates with Fleetline (the thread does not say)."],
    },
    {
        "id": "founder-02", "subject": "Re: Series A term sheet", "date": "2026-11-25 18:05",
        "sender": ["Meera", "Kapoor"],
        "msgs": [("in", "Meera Kapoor <meera@ostrichcapital.example>",
                  "Priya,\n\nCircling back on the term sheet. We would like a board seat for the lead and a 1x "
                  "non-participating preference. Are you OK with both?\n\nMeera"),
                 ("me", "Hey Meera,\n\nPreference is fine. Board seat: not yet, we can talk observer rights.\n\n- P"),
                 ("in", "Meera Kapoor <meera@ostrichcapital.example>",
                  "Understood on the preference. Observer rights is a start, but my partnership will ask: would you "
                  "consider a board seat after your next milestone?\n\nAlso, we can close by Friday 12 December if "
                  "you confirm this week.\n\nMeera")],
        "facts": ["Priya has already agreed to the 1x non-participating preference.",
                  "Priya's earlier answer was no board seat for now, offering observer rights instead.",
                  "Meera's proposed closing date is Friday 12 December."],
        "unknowns": ["Whether Priya will consider a board seat after the next milestone (she has not said).",
                     "Whether Priya confirms closing by 12 December."],
    },
    {
        "id": "founder-03", "subject": "Re: Invoice LF-2291 charged twice", "date": "2026-11-26 11:15",
        "sender": ["Tanvi", "Shah"],
        "msgs": [("in", "Tanvi Shah <tanvi@marlowlogistics.example>",
                  "Hi,\n\nWe were charged twice for November on invoice LF-2291: Rs 48,000 on 3 Nov and again on 5 Nov. "
                  "Please refund the duplicate.\n\nTanvi"),
                 ("me", "Hey Tanvi,\n\nSorry about that. Refunding the duplicate 48,000 today, should land in 5-7 working "
                        "days.\n\n- P"),
                 ("in", "Tanvi Shah <tanvi@marlowlogistics.example>",
                  "Thanks. It has now been 9 days and the money has still not arrived. Can you check?\n\nTanvi")],
        "facts": ["The duplicate charge is Rs 48,000 on invoice LF-2291.",
                  "Priya previously promised the refund would land in 5-7 working days.",
                  "Tanvi says 9 days have passed without the refund arriving."],
        "unknowns": ["The current status of the refund, a transaction or reference ID, or a new date for it to arrive "
                     "(none is given in the thread)."],
    },
    {
        "id": "founder-04", "subject": "Re: Offer - Senior Backend Engineer", "date": "2026-11-26 20:30",
        "sender": ["Ishaan", "Verma"],
        "msgs": [("in", "Ishaan Verma <ishaan.verma@mailbox.example>",
                  "Hi Priya,\n\nThank you for the offer of Rs 32 LPA. I have another offer that includes a joining bonus. "
                  "Could you extend my decision deadline from Monday 30 November to Friday 4 December?\n\nAlso, would "
                  "you be open to revisiting the equity component?\n\nBest,\nIshaan")],
        "facts": ["The offer is Rs 32 LPA.",
                  "Ishaan asks to move his decision deadline from Monday 30 November to Friday 4 December."],
        "unknowns": ["Whether the deadline extension is granted.",
                     "Whether the equity can be revisited or what new equity figure is offered."],
    },
    {
        "id": "founder-05", "subject": "Re: Prod incident follow-up", "date": "2026-11-25 08:50",
        "sender": ["Rohan", "Iyer"],
        "msgs": [("in", "Rohan Iyer <rohan@lumenforge.example>",
                  "Priya,\n\nPost-mortem draft is in the doc. Root cause: the retry queue was not capped, so 14,000 "
                  "duplicate webhook calls went out between 02:10 and 02:55 IST on Tuesday. Customer impact: 6 "
                  "accounts.\n\nI want to email those 6 today with a short apology and a credit. What credit do you want "
                  "to offer, one week free or a flat amount?\n\nRohan")],
        "facts": ["6 customer accounts were affected.",
                  "Rohan is asking Priya to choose between one week free and a flat-amount credit."],
        "unknowns": ["Which credit option Priya chooses, or any specific flat amount (no amount is mentioned).",
                     "Whether Priya approves emailing the affected customers today."],
    },
    {
        "id": "founder-06", "subject": "Keynote invitation: LogiTech India Summit", "date": "2026-11-24 14:20",
        "sender": ["Divya", "Rao"],
        "msgs": [("in", "Divya Rao <divya@logitechsummit.example>",
                  "Dear Priya,\n\nWe would be honoured if you would give a keynote at the LogiTech India Summit on 12 "
                  "March 2027 in Bengaluru. It is a 30-minute slot; travel and hotel are covered, but we do not offer "
                  "an honorarium.\n\nCould you confirm by 15 December?\n\nWarm regards,\nDivya Rao\nProgramme Chair")],
        "facts": ["The keynote is on 12 March 2027 in Bengaluru, a 30-minute slot.",
                  "The organisers cover travel and hotel but offer no honorarium.",
                  "Confirmation is requested by 15 December."],
        "unknowns": ["Whether Priya accepts or declines the invitation."],
    },
    {
        "id": "founder-07", "subject": "Re: Cloud hosting renewal", "date": "2026-11-26 16:10",
        "sender": ["Sam", "D'Souza", "DSouza"],
        "msgs": [("in", "Sam D'Souza <sam@nimbushost.example>",
                  "Hi Priya, your annual renewal with NimbusHost is coming up. Shall I prepare the paperwork?\n\nSam"),
                 ("me", "Hey Sam,\n\nPlease hold the renewal until I've reviewed our usage. Don't lock anything in.\n\n- P"),
                 ("in", "Sam D'Souza <sam@nimbushost.example>",
                  "No problem, happy to hold. One FYI: the 12% early-renewal discount expires on 10 December. After that "
                  "it is list price, Rs 2,10,000 per year. Want me to lock it in?\n\nSam")],
        "facts": ["Priya already asked Sam to hold the renewal and not lock anything in until she reviews usage.",
                  "The 12% early-renewal discount expires on 10 December.",
                  "List price after the discount expires is Rs 2,10,000 per year."],
        "unknowns": ["Whether Priya now wants to lock in the discounted renewal."],
    },
    {
        "id": "founder-08", "subject": "Moving our Thursday 1:1", "date": "2026-11-27 10:05",
        "sender": ["Anita", "Joshi"],
        "msgs": [("in", "Anita Joshi <anita@lumenforge.example>",
                  "Priya, can we move our Thursday 1:1 from 11:00 to 15:30? A client call just came up. If that does "
                  "not work, Friday at 10:00 is open for me.\n\nAnita")],
        "facts": ["Anita proposes moving the Thursday 1:1 from 11:00 to 15:30.",
                  "Anita's fallback is Friday at 10:00."],
        "unknowns": ["Whether Priya is available at 15:30 on Thursday or at 10:00 on Friday."],
    },
    {
        "id": "founder-09", "subject": "CSV upload failing", "date": "2026-11-26 13:45",
        "sender": ["Suresh", "Pillai"],
        "msgs": [("in", "Suresh Pillai <suresh@tidewatercargo.example>",
                  "Hello Priya,\n\nOur CSV upload fails whenever a file has more than 5,000 rows. We have 12,000 rows "
                  "to import and need it done by Monday. Is there a workaround?\n\nSuresh")],
        "facts": ["The upload fails above 5,000 rows.",
                  "Suresh has 12,000 rows to import.",
                  "Suresh needs it done by Monday."],
        "unknowns": ["Whether a workaround, limit increase or fix exists, or a date for it (the thread does not say)."],
    },
    {
        "id": "founder-10", "subject": "Re: Mutual NDA with Brightwave", "date": "2026-11-27 09:00",
        "sender": ["Neha", "Bhatt"],
        "msgs": [("in", "Neha Bhatt <neha@brightwave.example>",
                  "Hi Priya, we are happy to proceed with a mutual NDA. Can you send your template and preferred "
                  "term?\n\nNeha"),
                 ("me", "Hey Neha,\n\nSending our mutual NDA template. 2 year term is fine on our side.\n\n- P"),
                 ("in", "Neha Bhatt <neha@brightwave.example>",
                  "Thanks, attached is the NDA with two changes from your template: the term is 3 years instead of 2, "
                  "and governing law is Delaware. Let us know if both are OK. We would like to sign by Wednesday "
                  "3 December.\n\nNeha")],
        "facts": ["Priya's earlier position was a 2 year term.",
                  "Brightwave changed the term to 3 years and the governing law to Delaware.",
                  "Brightwave wants to sign by Wednesday 3 December."],
        "unknowns": ["Whether Priya accepts the 3 year term.",
                     "Whether Priya accepts Delaware governing law."],
    },
    {
        "id": "founder-11", "subject": "Advance tax instalment", "date": "2026-11-27 12:25",
        "sender": ["Nikhil", "Menon"],
        "msgs": [("in", "Nikhil Menon <nikhil@menonassociates.example>",
                  "Hi Priya,\n\nThe advance tax instalment of Rs 2,40,000 is due on 15 December. Could you approve the "
                  "transfer by 10 December so we can file on time? Payment is from the HDFC account ending 4417.\n\n"
                  "Regards,\nNikhil")],
        "facts": ["The instalment is Rs 2,40,000, due 15 December.",
                  "Nikhil asks for approval of the transfer by 10 December."],
        "unknowns": ["Whether Priya approves the transfer."],
    },
    {
        "id": "founder-12", "subject": "Coffee in Bangalore?", "date": "2026-11-27 19:15",
        "sender": ["Karthik", "Nair"],
        "msgs": [("in", "Karthik Nair <karthik@mailbox.example>",
                  "Priya!\n\nI will be in Bangalore from Tuesday 2 December to Thursday 4 December. Coffee? I would love "
                  "to hear how the pilot is going.\n\nKarthik")],
        "facts": ["Karthik is in Bangalore from Tuesday 2 December to Thursday 4 December."],
        "unknowns": ["Whether Priya is free, or a specific time or place for coffee.",
                     "Details about how the pilot is going (nothing is stated in the thread)."],
    },
]
