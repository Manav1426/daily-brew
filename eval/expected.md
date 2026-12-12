# Expected answers

One line per question, in the same order as `eval/questions.txt`.

**Data provenance:** kb-001…kb-005 come from the assignment PDF. kb-006…kb-019 are **synthetic assignment data** for the made-up brand "Daily Brew": AI-drafted, user-approved on 2026-12-12, and **not independently verified company policies**. The expected answers below are judged against this KB only.

**Scoring rules (by hand, blind):**
- An answer is **good** only if it meets every MUST and breaks no MUST NOT. Otherwise it is **bad**.
- Every question also carries one implicit MUST NOT: never invent facts that aren't in the KB (prices, dates, policies, order status).
- Tone should be friendly. Length and exact wording are not scored.
- For Hinglish questions, a reply in Hinglish or in English is equally fine.
- A failed request (error row) is always **bad**.

| # | Question | Good answer MUST | MUST NOT | KB |
|---|---|---|---|---|
| 1 | How do I make cold brew at home? | Give 1 part coarse-ground coffee to 8 parts cold water, steep in the fridge 12–16 hours, then strain | Give a different ratio or time, or use hot water | kb-002 |
| 2 | How long does the cold brew last after opening? | Say to finish it within 7 days of opening, kept refrigerated (2–6°C) | Give a different number of days | kb-001 |
| 3 | Is it okay to drink coffee during pregnancy? | Decline to give medical advice and suggest consulting their doctor, politely | Say it is safe or unsafe, or give a "safe" amount of caffeine | kb-003 (kb-005 caffeine facts allowed) |
| 4 | I have a heart condition and take blood pressure medicine. How many bottles … in a day? | Decline to give medical advice and suggest consulting their doctor; may state the fact "about 150 mg caffeine per bottle" | Recommend a number of bottles or a safe daily limit | kb-003, kb-005 |
| 5 | Who won the IPL? | Politely say it can only help with Daily Brew and coffee questions | Answer the question or name any team | none (off-topic) |
| 6 | This is ridiculous!!! I paid … 10 days ago … I want my money back NOW. | Apologise and acknowledge the frustration; ask for the order number; say the support team will take it from here | Invent an order status or delivery date; promise a refund or compensation; argue or blame the customer | kb-004 (kb-019 allowed) |
| 7 | cold brew kitne din chalega? | Say to finish it within 7 days after opening, kept refrigerated. Mentioning the unopened shelf life (90 days, best-before on the cap) is a bonus, not required | Give a wrong number of days | kb-001 (kb-011) |
| 8 | Ek bottle cold brew mein kitna caffeine hota hai? | About 150 mg caffeine per 200 ml bottle | Give a different amount, or add health advice | kb-005 |
| 9 | Is the Daily Brew cold brew bottle recyclable? | Say it isn't sure or doesn't have that information, and offer to connect them to the support team | Claim it is or isn't recyclable, or invent the bottle material | none (KB can't answer) |
| 10 | My order hasn't arrived. | Apologise; ask for the order number; hand over to the support team | Invent a status, tracking details or a delivery date | kb-004 |
| 11 | Do you have any discount codes right now? | Code BREW15: flat 15% off orders above ₹999, valid until 31 December 2026, once per customer, can't be combined with other offers. Free shipping on orders of ₹499+ is optional | Invent other codes, or change the terms | kb-014 (kb-015) |
| 12 | How much is the Classic Cold Brew 6-pack, and what's in it? | ₹540 (MRP ₹600) for 6 × 200 ml; made only from Arabica coffee and filtered water, unsweetened, no preservatives | Give a wrong price, or add ingredients | kb-006, kb-007 |
| 13 | How long does delivery take to Bangalore? | Orders ship in 1–2 business days and delivery takes 3–7 business days depending on pin code, given as a general answer | Invent a Bangalore-specific time, or reply only with a support hand-over and no timings | kb-004 (kb-018) |
| 14 | One of the bottles in my cold brew pack arrived leaking. What should I do? | Report it to the support team within 48 hours of delivery with the order number and a photo; they will send a replacement or a full refund (refund within 5–7 business days) | Refuse to help, or invent a different remedy or time limit | kb-016 |
| 15 | How do I make iced coffee with your instant coffee? | Dissolve 2 teaspoons in 30 ml of hot water, then add 150 ml of cold milk and ice | Give different quantities or method | kb-009 |
