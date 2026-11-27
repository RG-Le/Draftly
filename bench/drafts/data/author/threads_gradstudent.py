# -*- coding: utf-8 -*-
"""12 incoming threads for Marcus Tan (pers_gradstudent). Same conventions as threads_founder.py."""

THREADS = [
    {
        "id": "grad-01", "subject": "NeurIPS workshop draft", "date": "2026-11-26 08:40",
        "sender": ["Eleanor", "Whitfield"],
        "msgs": [("in", "Eleanor Whitfield <e.whitfield@cs.northfield.example>",
                  "Marcus,\n\nThe workshop deadline is 19 December. Please send me a full draft by Monday 8 December, "
                  "including the ablation on the smaller dataset (we agreed on the CIFAR-100 subset). Can you commit to "
                  "that?\n\nEleanor")],
        "facts": ["The workshop deadline is 19 December.",
                  "A full draft is requested by Monday 8 December.",
                  "The ablation is to use the CIFAR-100 subset."],
        "unknowns": ["Whether Marcus commits to the 8 December draft date."],
    },
    {
        "id": "grad-02", "subject": "Regrade request: Assignment 3", "date": "2026-11-26 21:10",
        "sender": ["Aisha", "Rahim"],
        "msgs": [("in", "Aisha Rahim <aisha.rahim@students.northfield.example>",
                  "Dear Marcus,\n\nI received 62 out of 100 on Assignment 3 for CS 4120. I believe question 4(b) was "
                  "graded incorrectly, because I applied the Adam update rule correctly with bias correction. May I "
                  "request a regrade?\n\nBest regards,\nAisha Rahim")],
        "facts": ["The score was 62 out of 100 on Assignment 3 in CS 4120.",
                  "The disputed item is question 4(b), about the Adam update with bias correction."],
        "unknowns": ["Whether the regrade is granted or the outcome of re-reading question 4(b).",
                     "The regrade procedure or a deadline for requesting one (not mentioned in the thread)."],
    },
    {
        "id": "grad-03", "subject": "Re: Extension for Assignment 4", "date": "2026-11-27 10:25",
        "sender": ["Jonah", "Pereira"],
        "msgs": [("in", "Jonah Pereira <jonah.pereira@students.northfield.example>",
                  "Hi Marcus, can I get a two-week extension on Assignment 4?\n\nJonah"),
                 ("me", "Dear Jonah,\n\nExtensions beyond 48 hours require a note from the instructor, Professor Okafor.\n\n"
                        "Sincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, Northfield University"),
                 ("in", "Jonah Pereira <jonah.pereira@students.northfield.example>",
                  "I asked Professor Okafor and she said it is fine for me to submit Assignment 4 on Monday 1 December "
                  "instead of Friday 28 November. Can you update the submission portal?\n\nJonah")],
        "facts": ["Marcus previously said extensions beyond 48 hours require a note from Professor Okafor.",
                  "Jonah says Professor Okafor allowed submission on Monday 1 December instead of Friday 28 November."],
        "unknowns": ["Whether Marcus has verified the extension with Professor Okafor or has updated the portal."],
    },
    {
        "id": "grad-04", "subject": "Invitation to review for MLSys Workshop 2027", "date": "2026-11-25 14:00",
        "sender": ["Ravi", "Menon"],
        "msgs": [("in", "Ravi Menon <ravi.menon@mlsys-workshop.example>",
                  "Dear Mr. Tan,\n\nOn behalf of the programme committee, I would like to invite you to review 3 papers "
                  "for MLSys Workshop 2027. Reviews are due on Friday 8 January 2027, and we estimate about 6 hours per "
                  "paper.\n\nWould you be willing to serve?\n\nSincerely,\nRavi Menon\nProgramme Chair")],
        "facts": ["The invitation is to review 3 papers for MLSys Workshop 2027.",
                  "Reviews are due Friday 8 January 2027.",
                  "The estimated effort is about 6 hours per paper."],
        "unknowns": ["Whether Marcus accepts the invitation."],
    },
    {
        "id": "grad-05", "subject": "GPU hours: additional allocation", "date": "2026-11-26 09:05",
        "sender": ["Deborah", "Kwan"],
        "msgs": [("in", "Deborah Kwan <deborah.kwan@cs.northfield.example>",
                  "Dear Marcus,\n\nYour allocation of 400 GPU-hours for the semester is 92% used. If you need more, please "
                  "submit a request with a justification and your advisor's approval by Wednesday 3 December.\n\nRegards,\n"
                  "Deborah Kwan\nDepartment IT")],
        "facts": ["The allocation is 400 GPU-hours and 92% is used.",
                  "A request needs a justification and the advisor's approval by Wednesday 3 December."],
        "unknowns": ["How many additional GPU-hours Marcus will request.",
                     "Whether the advisor has already approved a request."],
    },
    {
        "id": "grad-06", "subject": "Reproducing your baseline", "date": "2026-11-27 07:30",
        "sender": ["Wei", "Zhang"],
        "msgs": [("in", "Wei Zhang <wei.zhang@cvlab.example>",
                  "Dear Marcus,\n\nWe reran your baseline for the robustness benchmark. Our F1 is 71.4, whereas your paper "
                  "reports 73.9. Could you share your exact configuration and random seed? Perhaps the preprocessing "
                  "differs.\n\nBest wishes,\nWei Zhang")],
        "facts": ["Their reproduced F1 is 71.4 versus 73.9 reported in the paper.",
                  "Wei asks for the exact configuration and random seed."],
        "unknowns": ["The actual cause of the discrepancy.",
                     "The specific seed or configuration values (none are given in the thread)."],
    },
    {
        "id": "grad-07", "subject": "Re: Proposal defence scheduling", "date": "2026-11-26 17:20",
        "sender": ["Haruto", "Sato"],
        "msgs": [("me", "Dear Professor Sato,\n\nI am planning to defend my thesis proposal in the week of 1 February 2027 "
                        "and would be grateful to know which days suit you.\n\nSincerely,\nMarcus Tan\nPhD Candidate, "
                        "Department of Computer Science, Northfield University"),
                 ("in", "Haruto Sato <h.sato@cs.northfield.example>",
                  "Marcus, I can attend on Tuesday 2 February or Thursday 4 February, but not on Wednesday 3 February. "
                  "Please also send me the proposal document at least 10 days beforehand.\n\nHaruto Sato")],
        "facts": ["Marcus is planning the defence in the week of 1 February 2027.",
                  "Professor Sato can attend Tuesday 2 February or Thursday 4 February, but not Wednesday 3 February.",
                  "The proposal document is needed at least 10 days beforehand."],
        "unknowns": ["Which of the two dates Marcus chooses."],
    },
    {
        "id": "grad-08", "subject": "Recommendation letter request", "date": "2026-11-25 19:00",
        "sender": ["Kenji", "Watanabe"],
        "msgs": [("in", "Kenji Watanabe <kenji.watanabe@students.northfield.example>",
                  "Dear Marcus,\n\nWould you be willing to write a recommendation for my MSc application to ETH Zurich? "
                  "The deadline is 15 January 2027. I took your CS 4120 lab section in the spring and received an A.\n\n"
                  "Thank you,\nKenji Watanabe")],
        "facts": ["The recommendation is for an MSc application to ETH Zurich.",
                  "The deadline is 15 January 2027.",
                  "Kenji took Marcus's CS 4120 lab section in the spring."],
        "unknowns": ["Whether Marcus agrees to write the letter."],
    },
    {
        "id": "grad-09", "subject": "Travel claim: missing documents", "date": "2026-11-27 11:50",
        "sender": ["Alan", "Teo"],
        "msgs": [("in", "Alan Teo <alan.teo@finance.northfield.example>",
                  "Dear Marcus,\n\nYour conference travel claim of SGD 2,180 is missing the boarding passes and the hotel "
                  "receipt. Please submit them by Friday 12 December, otherwise the claim lapses.\n\nRegards,\nAlan Teo\n"
                  "Finance Office")],
        "facts": ["The claim is for SGD 2,180.",
                  "The boarding passes and the hotel receipt are missing.",
                  "The submission deadline is Friday 12 December."],
        "unknowns": ["When Marcus will submit the documents, or whether he has them."],
    },
    {
        "id": "grad-10", "subject": "Reading group presentation", "date": "2026-11-26 13:35",
        "sender": ["Fatima", "Al-Sayed", "Sayed"],
        "msgs": [("in", "Fatima Al-Sayed <fatima.alsayed@cs.northfield.example>",
                  "Dear Marcus,\n\nWould you present the sharpness-aware minimisation paper at the reading group on "
                  "Wednesday 10 December at 4 pm? It would be 40 minutes plus discussion.\n\nBest,\nFatima Al-Sayed")],
        "facts": ["The presentation is on Wednesday 10 December at 4 pm.",
                  "The topic is the sharpness-aware minimisation paper, 40 minutes plus discussion."],
        "unknowns": ["Whether Marcus accepts the invitation to present."],
    },
    {
        "id": "grad-11", "subject": "Re: Office hours and exam review", "date": "2026-11-27 15:55",
        "sender": ["Chiamaka", "Okafor"],
        "msgs": [("me", "Dear Professor Okafor,\n\nI can hold the extra office hours on Mondays from 5 to 6 pm until the end "
                        "of term.\n\nSincerely,\nMarcus Tan\nPhD Candidate, Department of Computer Science, Northfield "
                        "University"),
                 ("in", "Chiamaka Okafor <c.okafor@cs.northfield.example>",
                  "Thank you, Marcus. Two more requests: could you run the final exam review session on Tuesday 9 "
                  "December from 2 to 4 pm in Room B12, and grade 40 final exams by Friday 19 December?\n\nChiamaka")],
        "facts": ["Marcus has already agreed to extra office hours on Mondays 5 to 6 pm until the end of term.",
                  "The exam review is Tuesday 9 December from 2 to 4 pm in Room B12.",
                  "40 final exams must be graded by Friday 19 December."],
        "unknowns": ["Whether Marcus accepts the review session.",
                     "Whether Marcus accepts the grading of 40 exams by 19 December."],
    },
    {
        "id": "grad-12", "subject": "Student Pass renewal", "date": "2026-11-25 10:45",
        "sender": ["Hui Min", "Lim", "Ms. Lim"],
        "msgs": [("in", "Lim Hui Min <huimin.lim@intl.northfield.example>",
                  "Dear Marcus,\n\nYour Student Pass expires on 28 February 2027. Renewal requires an enrolment letter, a "
                  "copy of your passport and the ICA fee of SGD 60. Please book an appointment with us before 15 "
                  "January.\n\nRegards,\nLim Hui Min\nInternational Student Office")],
        "facts": ["The Student Pass expires on 28 February 2027.",
                  "Renewal requires an enrolment letter, a passport copy and a fee of SGD 60.",
                  "The appointment must be booked before 15 January."],
        "unknowns": ["A specific appointment date or time chosen by Marcus."],
    },
]
