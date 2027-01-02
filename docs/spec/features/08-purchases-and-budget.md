# Jess — Features: Purchases and budget (§19, §21)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 19. Purchases

- **You choose how Jess buys,** in Settings: **You pay** (the default), where Jess fills the cart and you finish; or
  **Jess pays**, after you approve. It never buys alone (D215).
- **You approve the real order.** Jess goes as far as the order summary, then shows a card with the shop, the items,
  delivery and the total. **Buy it** asks for your passkey, which approves exactly that. If anything changed when it
  pays, or the total is higher, it pays nothing and asks again.
- **How it pays** (D216): with a payment system made for agents when the shop takes one and you connected it, otherwise
  with the card you saved. You type the card's security code each time you approve; Jess doesn't keep it. Your bank may
  ask you to confirm, and Jess waits for you.
- **The AI never sees** your card or your passwords.
- **If a payment is interrupted,** Jess doesn't try again. It says what to check.
- **Every purchase is kept:** what, where, how much, when, what you approved and the order number.

## 21. Budget

Two different things, kept apart. **The budget hasn't been discussed in depth yet;** ideas waiting for that discussion
(per-task spend check-ins, a per-run ceiling a run can't raise, helper runs drawing from their parent's budget, a budget
stop that keeps the partial result) are parked in [budget-notes.md](../backlog/budget-notes.md).

**Compute budget** (AI models, transcription, search, browser services):
- The cap starts at $20 a month, shown at setup to change.
- Model and search costs are shown and capped in US dollars, the currency the providers bill in (D95).
- One ledger for every cost, tagged with space, project, item, routine and model.
- Monthly cap, checked before every call; warnings at 80% and at the cap. At the cap, background work stops; messages
  you type are still answered, saying you are over, with a button to raise it (D99).
- Optional allowances per space, project or routine; anything without one draws from the global cap.
- A discreet, always-visible meter in the app (e.g. "$13 / $20" in the header); tapping it opens the breakdown.
- Cost shown per task, routine and chat, plus a "Model and search costs" breakdown in Activity. Each model is shown with
  its price wherever you choose it.
- Not now: cost estimates on routine creation, per-task spend check-ins, anomaly breaker (later if needed).

**Purchase budgets** (real money):
- Budgets can be attached to anything (a project, a life area, a domain like fashion) with any period (month, year,
  one-off), e.g. "fashion: €2,000/year".
- Several budgets can apply to one purchase; the strictest wins.
- The payment method's own limits (e.g. a virtual card's monthly cap) are known to Jess but enforced by the bank, which
  remains the real enforcement.
- They count what Jess bought, and nothing you bought yourself (D219). The card to approve shows what is left in each
  budget, and warns when the order goes over one.
- **Purchases are system records, not memory:** each purchase is stored with the order you approved, merchant, amount,
  date, the budgets it counts against and the shop's confirmation, so budgets and history are exact and queryable.

**Model choice:** the model is chosen per kind of job (classification, triage, planning, research…) and for interactive
chats, with a switch available mid-chat. Visible and adjustable; picked at onboarding from the current models of what
you connected (a main one and a cheap one, D100), never hard-coded.

**Where models come from** (D212): OpenRouter, OpenAI or Anthropic with a key, your ChatGPT plan, your Claude plan. Mix
them as you like: none is required. For each pick you can add what to use next, in order. When the first is at its limit
or down, Jess goes on with the next, and comes back when it can. It says so in the run, without interrupting you. With
nothing left, a chat says when it will be back and background work waits.

**Your plans stay yours** (D214): Jess stops using a plan when 10% of its five-hour limit is left, or 5% of its weekly
or monthly one. You can change both. Settings shows how full each one is and when it resets.
