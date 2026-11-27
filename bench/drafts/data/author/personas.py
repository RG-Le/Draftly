# -*- coding: utf-8 -*-
"""Hand-authored personas and their 8 sent-email style samples each (WP11 draft-quality eval).

All people, companies and domains are fictional (.example). Style samples are the ONLY thing the profile
pipeline sees; the incoming threads in threads_*.py are never shown to it.
"""

PERSONAS = {
    "pers_founder": {
        "name": "Priya Raman",
        "first": "Priya",
        "last": "Raman",
        "email": "priya@lumenforge.example",
        "role": "Founder and CEO of a 12-person logistics-automation startup",
        "style_notes": "Terse and blunt. 'Hey <first>,' greeting, '- P' sign-off, 20-45 word emails, no emoji, "
                       "short fragments, decisions first.",
        "greeting_re": r"^\s*hey\b",
        "signoff_re": r"^\s*-\s*P\s*$",
        "signoff_label": "'- P' on the last line",
        "samples": [
            ("Rohan Iyer <rohan@lumenforge.example>", "Re: staging deploy",
             "Hey Rohan,\n\nStaging looks fine to me. Ship it after standup tomorrow, not before. If the webhook retries "
             "misbehave again we roll back, no debate.\n\n- P"),
            ("Meera Kapoor <meera@ostrichcapital.example>", "Re: Intro call",
             "Hey Meera,\n\nThanks for the intro. Can do a 20 min call, Wednesday works. Send over what you want to cover "
             "and I'll bring the numbers.\n\n- P"),
            ("Vikram Rao <vikram@dockyardfreight.example>", "Re: manifest export broken",
             "Hey Vikram,\n\nSorry about the delay on the manifest export. Fix goes out today. I'll ping you myself once "
             "it's live.\n\n- P"),
            ("Anita Joshi <anita@lumenforge.example>", "Re: offer for the ops analyst role",
             "Hey Anita,\n\nOffer looks right. Go ahead and send it, base as we discussed, same equity band. Start date "
             "is her call.\n\n- P"),
            ("Sam D'Souza <sam@nimbushost.example>", "Re: annual plan",
             "Hey Sam,\n\nWe'll pass on the annual plan for now. Monthly is fine, let's revisit in Q2.\n\n- P"),
            ("Team <team@lumenforge.example>", "Demo day logistics",
             "Hey team,\n\nDemo moved to Friday 4pm. Slides by Thursday night pls. Keep it to 10 mins, no live "
             "coding.\n\n- P"),
            ("Nikhil Menon <nikhil@menonassociates.example>", "Re: GST filing",
             "Hey Nikhil,\n\nGST filing: yes, go ahead. October invoices are in the shared folder. Shout if anything is "
             "missing.\n\n- P"),
            ("Karan Bedi <karan@freightcon.example>", "Re: Speaking at FreightCon",
             "Hey Karan,\n\nAppreciate the invite but I can't speak this time. Calendar is a mess till January. Try me "
             "again in spring.\n\n- P"),
        ],
    },
    "pers_engmgr": {
        "name": "Daniel Okonkwo",
        "first": "Daniel",
        "last": "Okonkwo",
        "email": "daniel.okonkwo@brightgrid.example",
        "role": "Engineering Manager at a payments fintech",
        "style_notes": "Formal-professional, structured. 'Hi <first>,' greeting, 'Best regards,' + full name and title "
                       "block, 80-120 words, occasional numbered lists, no emoji, no contractions.",
        "greeting_re": r"^\s*hi\b",
        "signoff_re": r"best regards",
        "signoff_label": "'Best regards,' + name/title block",
        "samples": [
            ("Chidi Eze <chidi.eze@brightgrid.example>", "Re: Payments service latency regression",
             "Hi Chidi,\n\nThank you for the detailed write-up. I reviewed the flame graphs and I agree that the regression "
             "comes from the new fraud-scoring call being made synchronously. Let us move it behind the async queue for this "
             "sprint and keep the synchronous path only for transactions above the review threshold.\n\nPlease open a ticket "
             "with the proposed approach and tag me as reviewer. I would like to see the rollback plan before we schedule "
             "the change.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Aisha Rahman <aisha.rahman@brightgrid.example>", "Re: Mid-year review timing",
             "Hi Aisha,\n\nThank you for raising this early. I can hold your mid-year review on the second Wednesday of next "
             "month, which leaves us enough time to collect peer feedback beforehand.\n\nTo prepare, please send me a short "
             "list of the projects you are most proud of and one area where you would like more support. I will bring "
             "my own notes and the calibration guidelines.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Ben Hartley <ben.hartley@sentrywatch.example>", "Re: Demo of SentryWatch anomaly detection",
             "Hi Ben,\n\nThank you for the follow-up and for the clear overview of the product. At this stage we are not "
             "evaluating new monitoring vendors, as our team is committed to consolidating onto the current stack through "
             "the end of the fiscal year.\n\nI will keep your details on file and reach out if our priorities change.\n\n"
             "Best regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Tomasz Kowalski <tomasz.kowalski@brightgrid.example>", "Re: Cover for the weekend release",
             "Hi Tomasz,\n\nThank you for confirming. Here is the plan for the weekend release:\n\n1. Code freeze on Friday "
             "at 17:00 Eastern.\n2. You are the primary on-call, and Imani is the secondary.\n3. Rollback criteria are the "
             "same as in last month's runbook.\n\nPlease message me directly if the error budget drops below the threshold.\n\n"
             "Best regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Lucia Fernandes <lucia.fernandes@brightgrid.example>", "Re: Cloud spend variance, October",
             "Hi Lucia,\n\nThank you for flagging the variance. The increase is explained by the load tests we ran for the "
             "ledger migration, which doubled our staging compute for about two weeks. That environment has been scaled "
             "back down as of this week.\n\nI can send a line-by-line breakdown if that would help the forecast. Please "
             "let me know what format works best for you.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Hannah Brooks <hannah.brooks@brightgrid.example>", "Re: Debrief, senior backend candidate",
             "Hi Hannah,\n\nThank you for coordinating the loop. My feedback on the candidate is as follows:\n\n1. Strong "
             "system design, with clear reasoning about failure modes.\n2. Coding exercise was solid, although the testing "
             "approach was thin.\n3. Communication was excellent.\n\nI am in favor of moving forward with an offer, "
             "subject to the reference checks.\n\nBest regards,\nDaniel Okonkwo\nEngineering Manager | BrightGrid"),
            ("Imani Okafor <imani.okafor@brightgrid.example>", "Re: Interest in the platform team",
             "Hi Imani,\n\nThank you for sharing your interest in the platform team. I think it would be a good fit "
             "for your skills, particularly given your work on the retry service. I suggest we discuss the transition "
             "timeline in our next one-on-one so that we do not disrupt the current roadmap.\n\nIn the meantime, please "
             "speak with Gabriel about the team's priorities for next quarter.\n\nBest regards,\nDaniel Okonkwo\n"
             "Engineering Manager | BrightGrid"),
            ("Gabriel Santos <gabriel.santos@brightgrid.example>", "Re: Incident summary for leadership",
             "Hi Gabriel,\n\nThank you for asking. A brief summary of last night's incident:\n\n1. A configuration change "
             "to the card-authorization service caused elevated timeouts for about forty minutes.\n2. The change was "
             "rolled back and service has been normal since.\n3. A full post-incident review will be shared by "
             "Friday.\n\nPlease let me know if you need anything further for the leadership update.\n\nBest regards,\n"
             "Daniel Okonkwo\nEngineering Manager | BrightGrid"),
        ],
    },
    "pers_designer": {
        "name": "Lena Hoffmann",
        "first": "Lena",
        "last": "Hoffmann",
        "email": "lena@lenahoffmann.example",
        "role": "Freelance brand and product designer",
        "style_notes": "Warm, chatty, exclamation marks, one or two emoji per email. 'Hello <first>!' greeting, "
                       "'Warmly,' + 'Lena' + sparkle emoji sign-off, 55-85 words.",
        "greeting_re": r"^\s*hello\b",
        "signoff_re": r"warmly",
        "signoff_label": "'Warmly,' / 'Lena' + sparkle emoji",
        "samples": [
            ("Mira Castellanos <mira@bluebirdstudio.example>", "Re: Moodboard round 2",
             "Hello Mira!\n\nSo happy you liked the second round! \U0001F389 I'll tighten up the colour palette this week "
             "and send you the updated moodboard by Thursday. If anything feels off in the meantime, just tell me, no "
             "need to be polite about it. I'd much rather hear it early!\n\nWarmly,\nLena ✨"),
            ("Henrik Berg <henrik@northlight.example>", "Re: Logo files",
             "Hello Henrik!\n\nThank you for your patience! \U0001F60A The final logo package is attached: SVG, PNG and a "
             "one-colour version for stamps. The brand guide PDF is in the same folder. Let me know if your printer "
             "needs anything else from me!\n\nWarmly,\nLena ✨"),
            ("Ingrid Sørensen <ingrid@papercut-agency.example>", "Re: Freelance collaboration",
             "Hello Ingrid!\n\nWhat a lovely message, thank you! I'd really enjoy working together. I'm booked "
             "solid until mid-month but could look at your brief afterwards. Could you send me the scope and "
             "timeline when you have a moment? \U0001F64C\n\nWarmly,\nLena ✨"),
            ("Tobias Neumann <tobias@kleinwerk.example>", "Re: Homepage feedback",
             "Hello Tobias!\n\nThanks for the detailed feedback, it's super helpful! I'll fix the spacing on the "
             "hero section and try a slightly bolder headline. Expect a new version in your inbox by Wednesday "
             "afternoon!\n\nWarmly,\nLena ✨"),
            ("Katja Weiss <katja@halle7cowork.example>", "Re: Desk membership",
             "Hello Katja!\n\nThank you for letting me know! I'm very happy with the desk, so I'd love to keep it. "
             "Could you send me the updated agreement so I can sign it this week? \U0001F60A\n\nWarmly,\nLena ✨"),
            ("Noor Haddad <noor@mailbox.example>", "Re: Advice for a design student",
             "Hello Noor!\n\nCongratulations on getting so far in your studies! \U0001F389 My honest tip: build one "
             "portfolio piece around a real problem, not a fake brief. I'm happy to look at your work, so send "
             "a link whenever you're ready!\n\nWarmly,\nLena ✨"),
            ("Sana Qureshi <sana@greenleafrx.example>", "Re: Packaging concepts",
             "Hello Sana!\n\nHere come the three packaging concepts! ✨ Concept A is the most playful, B is calm and "
             "pharmacy-friendly, and C is the boldest. Take your time looking at them and tell me which one your "
             "gut picks first!\n\nWarmly,\nLena ✨"),
            ("Anke Brandt <anke@mailbox.example>", "Re: Weekend plans",
             "Hello Anke!\n\nThe weekend sounds perfect, I'd love to come! \U0001F495 I'll bring the dessert if "
             "you cover the drinks. Let me know what time works best for everyone!\n\nWarmly,\nLena ✨"),
        ],
    },
    "pers_gradstudent": {
        "name": "Marcus Tan",
        "first": "Marcus",
        "last": "Tan",
        "email": "marcus.tan@cs.northfield.example",
        "role": "PhD student (machine learning) and teaching assistant",
        "style_notes": "Formal, academic, long polished sentences, hedged and courteous. 'Dear <first or title+surname>,' "
                       "greeting, 'Sincerely,' + name + department block, 110-160 words, no emoji, no bullets.",
        "greeting_re": r"^\s*dear\b",
        "signoff_re": r"sincerely",
        "signoff_label": "'Sincerely,' + Marcus Tan + department block",
        "samples": [
            ("Eleanor Whitfield <e.whitfield@cs.northfield.example>", "Re: Weekly meeting notes",
             "Dear Professor Whitfield,\n\nThank you very much for your detailed comments on the experiment plan. I have "
             "carefully considered your suggestion to replace the second baseline with a stronger recent method, and I agree "
             "that it would make the comparison considerably more convincing. I will revise the plan accordingly and share "
             "an updated version before our next meeting.\n\nPlease let me know if there is anything else you would "
             "like me to prepare in advance.\n\nSincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, "
             "Northfield University"),
            ("Jonah Pereira <jonah.pereira@students.northfield.example>", "Re: Question about Assignment 2",
             "Dear Jonah,\n\nThank you for your question regarding the gradient clipping step in Assignment 2. "
             "The clipping should be applied after the gradients have been accumulated over the mini-batch and before the "
             "optimizer update, which is why the solution template places it at that point in the training loop. I would "
             "encourage you to re-read the second page of the handout, where this is described in some detail.\n\n"
             "I hope this clarifies the matter, and please do not hesitate to attend my office hours should you have "
             "further questions.\n\nSincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, Northfield "
             "University"),
            ("Deborah Kwan <deborah.kwan@cs.northfield.example>", "Re: Lab access for the new semester",
             "Dear Ms. Kwan,\n\nThank you for your message and for processing my access request so promptly. I would like "
             "to confirm that I will need access to the machine-learning lab on weekday evenings as well as on Saturdays, "
             "since a number of my experiments run overnight. I understand that this requires a signed form from my "
             "advisor, which I will forward to you by the end of the week.\n\nI am grateful for your help.\n\nSincerely,\n"
             "Marcus Tan\nPhD Candidate, Department of Computer Science, Northfield University"),
            ("Wei Zhang <wei.zhang@cvlab.example>", "Re: Possible collaboration on robustness benchmarks",
             "Dear Dr. Zhang,\n\nThank you for reaching out, and for your kind words about our recent workshop paper. I "
             "would be very glad to discuss a collaboration on robustness benchmarks, as your group's work on "
             "distribution shift complements the direction I have been pursuing. With my advisor's permission, I would "
             "suggest a short video call in the coming weeks to explore the scope and to determine how our "
             "respective datasets might be combined.\n\nI look forward to hearing from you.\n\nSincerely,\nMarcus Tan\n"
             "PhD Candidate, Department of Computer Science, Northfield University"),
            ("Kenji Watanabe <kenji.watanabe@students.northfield.example>", "Re: Request for lab section swap",
             "Dear Kenji,\n\nThank you for writing to me about your timetable conflict. Unfortunately, because the two lab "
             "sections are both close to capacity, I am not able to approve a swap on my own authority. The correct "
             "procedure is to submit the section-change form to the course coordinator, who can adjust the "
             "enrolment limits if necessary.\n\nI am sorry that I cannot be of more direct help, and I wish you the best "
             "with the remainder of the term.\n\nSincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, "
             "Northfield University"),
            ("Alan Teo <alan.teo@finance.northfield.example>", "Re: Stipend payment query",
             "Dear Mr. Teo,\n\nThank you for your prompt reply regarding my stipend payment. I have verified my bank "
             "details in the university portal and they appear to be correct, so I suspect that the delay arose "
             "from the public holiday last week. Should the payment fail to appear by the end of this week, I would "
             "be most grateful if you could look into the matter further.\n\nThank you once again for your assistance.\n\n"
             "Sincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, Northfield University"),
            ("Fatima Al-Sayed <fatima.alsayed@cs.northfield.example>", "Re: Reading group topics",
             "Dear Dr. Al-Sayed,\n\nThank you for compiling the list of topics for the reading group. Of the proposals, I am "
             "particularly drawn to the papers on implicit regularisation, as they relate directly to a question I am "
             "facing in my own research. I would be happy to volunteer as a discussant for one of those sessions "
             "if that would be helpful.\n\nPlease let me know how I may best contribute.\n\nSincerely,\nMarcus Tan\n"
             "PhD Candidate, Department of Computer Science, Northfield University"),
            ("Chiamaka Okafor <c.okafor@cs.northfield.example>", "Re: Teaching assistant duties next term",
             "Dear Professor Okafor,\n\nThank you for sending the draft of the teaching duties for next term. I am "
             "pleased to continue as a teaching assistant for the course, and the proposed split between grading "
             "and tutorial sessions seems entirely reasonable to me. I would only ask whether the grading deadlines "
             "could be arranged to avoid the week of my conference travel, which I will confirm to you in writing shortly.\n\n"
             "Thank you for your consideration.\n\nSincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, "
             "Northfield University"),
        ],
    },
}
