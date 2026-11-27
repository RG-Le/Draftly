# -*- coding: utf-8 -*-
"""12 incoming threads for Lena Hoffmann (pers_designer). Same conventions as threads_founder.py."""

THREADS = [
    {
        "id": "designer-01", "subject": "New brand project for Fjord Coffee", "date": "2026-11-25 10:15",
        "sender": ["Oskar", "Lindqvist"],
        "msgs": [("in", "Oskar Lindqvist <oskar@fjordcoffee.example>",
                  "Hi Lena,\n\nWe are opening our second cafe and need a new logo plus brand guidelines. Our budget is "
                  "6,500 EUR, and we want to launch on 20 January 2027. Could you start on Monday 8 December?\n\nBest,\n"
                  "Oskar")],
        "facts": ["The project is a new logo plus brand guidelines for Fjord Coffee.",
                  "The budget is 6,500 EUR.",
                  "The launch date is 20 January 2027 and Oskar wants a start on Monday 8 December."],
        "unknowns": ["Whether Lena accepts the project or the budget, or can start on 8 December."],
    },
    {
        "id": "designer-02", "subject": "Re: Invoice INV-0412", "date": "2026-11-26 15:00",
        "sender": ["Mira", "Castellanos"],
        "msgs": [("in", "Mira Castellanos <mira@bluebirdstudio.example>",
                  "Hi Lena, did you send the invoice for the moodboard work?\n\nMira"),
                 ("me", "Hello Mira!\n\nYes, invoice INV-0412 for 2,400 EUR is attached, payable within 14 days. ✨\n\n"
                        "Warmly,\nLena ✨"),
                 ("in", "Mira Castellanos <mira@bluebirdstudio.example>",
                  "Thanks! Our finance team says our payment terms are 30 days, not 14. Can you accept 30 days? Also "
                  "could you reissue the invoice to our legal entity, Bluebird Studio GmbH?\n\nMira")],
        "facts": ["The invoice is INV-0412 for 2,400 EUR, originally payable within 14 days.",
                  "Mira asks for 30-day payment terms and reissuing the invoice to Bluebird Studio GmbH."],
        "unknowns": ["Whether Lena agrees to 30-day payment terms."],
    },
    {
        "id": "designer-03", "subject": "Re: Homepage, round three", "date": "2026-11-26 12:30",
        "sender": ["Tobias", "Neumann"],
        "msgs": [("me", "Hello Tobias!\n\nJust a friendly reminder that the package includes two revision rounds; anything "
                        "beyond that is 85 EUR per hour. \U0001F60A\n\nWarmly,\nLena ✨"),
                 ("in", "Tobias Neumann <tobias@kleinwerk.example>",
                  "Hi Lena, third round of changes for the homepage: a new hero image, swap the typeface to Sora, and "
                  "add a pricing section. Can you turn this around by Thursday 4 December?\n\nTobias")],
        "facts": ["The package includes two revision rounds, with extra work billed at 85 EUR per hour.",
                  "Tobias asks for a new hero image, a switch to the Sora typeface and a pricing section.",
                  "The requested deadline is Thursday 4 December."],
        "unknowns": ["The total extra cost or number of hours the third round would take.",
                     "Whether Lena can meet the 4 December deadline."],
    },
    {
        "id": "designer-04", "subject": "Art direction for a January campaign", "date": "2026-11-24 09:50",
        "sender": ["Ingrid", "Sørensen", "Sorensen"],
        "msgs": [("in", "Ingrid Sørensen <ingrid@papercut-agency.example>",
                  "Hello Lena,\n\nWe would love you to art direct a campaign for one of our clients. It is a 3 week "
                  "engagement starting Monday 11 January, at a day rate of 550 EUR. Are you available?\n\nKind regards,\n"
                  "Ingrid")],
        "facts": ["The engagement is 3 weeks starting Monday 11 January.",
                  "The day rate offered is 550 EUR."],
        "unknowns": ["Whether Lena is available for those dates or accepts the rate."],
    },
    {
        "id": "designer-05", "subject": "Podcast guest invitation", "date": "2026-11-27 11:05",
        "sender": ["Jules", "Moreau"],
        "msgs": [("in", "Jules Moreau <jules@designmatterspod.example>",
                  "Hi Lena!\n\nWe produce the podcast Design Matters and would love to have you as a guest. We record on "
                  "Wednesday 10 December at 16:00 CET, for about 45 minutes, remotely via Riverside. Would you be up for "
                  "it?\n\nJules")],
        "facts": ["The recording is on Wednesday 10 December at 16:00 CET.",
                  "It lasts about 45 minutes and is remote via Riverside."],
        "unknowns": ["Whether Lena accepts the invitation."],
    },
    {
        "id": "designer-06", "subject": "Your desk membership renewal", "date": "2026-11-25 08:30",
        "sender": ["Katja", "Weiss"],
        "msgs": [("in", "Katja Weiss <katja@halle7cowork.example>",
                  "Hello Lena,\n\nYour desk membership renews on 1 January. Due to a price increase, the new monthly fee "
                  "is 240 EUR, up from 210 EUR. If you wish to cancel, please give notice by 15 December.\n\nBest wishes,\n"
                  "Katja\nHalle 7 Cowork")],
        "facts": ["The new monthly fee is 240 EUR, up from 210 EUR.",
                  "Notice to cancel must be given by 15 December.",
                  "Renewal takes effect on 1 January."],
        "unknowns": ["Whether Lena wants to renew or cancel."],
    },
    {
        "id": "designer-07", "subject": "Packaging concepts: we love B", "date": "2026-11-27 16:40",
        "sender": ["Sana", "Qureshi"],
        "msgs": [("in", "Sana Qureshi <sana@greenleafrx.example>",
                  "Lena, we loved the packaging concepts! Concept B is our clear favourite. Could you prepare print-ready "
                  "files at 300 dpi in CMYK and send them to our printer by Monday 8 December? The contact there is "
                  "Felix at printmeister.example.\n\nSana")],
        "facts": ["Concept B is the client's favourite.",
                  "The files should be print-ready at 300 dpi in CMYK.",
                  "They should go to the printer (Felix at printmeister.example) by Monday 8 December."],
        "unknowns": ["Whether Lena can meet the 8 December deadline."],
    },
    {
        "id": "designer-08", "subject": "Re: Overdue invoice INV-0398", "date": "2026-11-25 13:20",
        "sender": ["Henrik", "Berg"],
        "msgs": [("me", "Hello Henrik!\n\nA gentle reminder that invoice INV-0398 (1,800 EUR) was due on 14 November. Could "
                        "you let me know when I can expect it? \U0001F64F\n\nWarmly,\nLena ✨"),
                 ("in", "Henrik Berg <henrik@northlight.example>",
                  "Sorry for the delay, Lena. I will transfer the money this Friday, 28 November. Could you also send me "
                  "the source files for the logo?\n\nHenrik")],
        "facts": ["The overdue invoice is INV-0398 for 1,800 EUR, due 14 November.",
                  "Henrik promises to pay on Friday 28 November."],
        "unknowns": ["Whether Lena will send the source files before payment arrives."],
    },
    {
        "id": "designer-09", "subject": "Questions about freelancing", "date": "2026-11-26 18:10",
        "sender": ["Noor", "Haddad"],
        "msgs": [("in", "Noor Haddad <noor@mailbox.example>",
                  "Hello Lena,\n\nI am a final-year design student and admire your work. Could I ask you three questions "
                  "about starting out as a freelancer? A 15-minute call in the week of 8 December would be wonderful.\n\n"
                  "Thank you,\nNoor")],
        "facts": ["Noor asks for a 15-minute call.",
                  "The preferred timing is the week of 8 December."],
        "unknowns": ["Whether Lena is available on any particular day or time that week."],
    },
    {
        "id": "designer-10", "subject": "Licence query: Aldine Grotesk", "date": "2026-11-27 09:35",
        "sender": ["Pieter", "Dekker"],
        "msgs": [("in", "Pieter Dekker <pieter@fontwerk.example>",
                  "Dear Lena Hoffmann,\n\nWe noticed that Aldine Grotesk is used on the Kleinwerk website. Your desktop "
                  "licence covers one user and does not include web use. A web licence for up to 25,000 page views per "
                  "month is 90 EUR per year. How would you like to proceed?\n\nKind regards,\nPieter Dekker\nFontwerk "
                  "Licensing")],
        "facts": ["The desktop licence covers one user and not web use.",
                  "A web licence for up to 25,000 page views per month costs 90 EUR per year."],
        "unknowns": ["Whether Lena purchases the web licence or who pays for it."],
    },
    {
        "id": "designer-11", "subject": "Jonas' birthday dinner", "date": "2026-11-26 20:05",
        "sender": ["Anke", "Brandt"],
        "msgs": [("in", "Anke Brandt <anke@mailbox.example>",
                  "Lena! We are having a dinner for Jonas' birthday on Saturday 5 December at 19:30 at Trattoria Lido. "
                  "Can you come? Please tell me by Tuesday because I need to book the table.\n\nAnke x")],
        "facts": ["The dinner is on Saturday 5 December at 19:30 at Trattoria Lido.",
                  "Anke needs an answer by Tuesday."],
        "unknowns": ["Whether Lena can come."],
    },
    {
        "id": "designer-12", "subject": "Re: Packaging project proposal", "date": "2026-11-27 14:50",
        "sender": ["Amelia", "Cho"],
        "msgs": [("in", "Amelia Cho <amelia@sproutbox.example>",
                  "Hi Lena, what would the packaging project cost?\n\nAmelia"),
                 ("me", "Hello Amelia!\n\nMy rate for the packaging project is 4,200 EUR fixed, which covers three concepts "
                        "and two revision rounds. ✨\n\nWarmly,\nLena ✨"),
                 ("in", "Amelia Cho <amelia@sproutbox.example>",
                  "We can do 4,200 EUR, but our budget is only approved from January. Could we start on Monday 4 January "
                  "and invoice 50% on delivery of the concepts and 50% on the final files? Could you also include a "
                  "social media kit?\n\nAmelia")],
        "facts": ["Lena's quote was 4,200 EUR fixed for three concepts and two revision rounds.",
                  "Amelia proposes a start on Monday 4 January with 50% invoiced on concepts and 50% on final files."],
        "unknowns": ["Whether the social media kit is included or what it would cost.",
                     "Whether Lena agrees to the 4 January start and the 50/50 invoicing split."],
    },
]
