# Jess — Features: Purchases and budget (§19, §21)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 19. Purchases

**Not fully specced yet;** payments will be specced later. Research notes collected for that work (how nod binds a
payment approval to the whole checkout, total checks before paying, never storing the security code, never retrying an
interrupted payment, test cases) are in [payments-notes.md](../backlog/payments-notes.md).

- Configurable per working agreement: Jess prepares the cart and you pay; Jess buys after approval; Jess buys alone
  under a limit with a dedicated low-limit card.
- Jess must be able to complete a purchase end to end when allowed.
- **Wallet connector, agent-friendly from the start.** Payment is a connector type with one flow: Jess proposes a
  purchase mandate (item, merchant, max amount), you approve it on a code-built card, then the wallet pays within
  exactly that mandate. Providers plug in behind it: (1) manual (you pay; v1), (2) a virtual-card issuer with an API
  (single-use or per-merchant cards with limits), (3) card-network agent payment programs and protocols (Mastercard
  Agent Pay, Visa Intelligent Commerce, Google's AP2) as they become available to individual agents. Bank 2FA / 3-D
  Secure stays as your final check unless a provider supports pre-approved agent mandates. Card numbers never reach the
  AI.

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
- Jess tracks spend against budgets from receipts and card transactions.
- **Purchases are system records, not memory:** each purchase is stored with its mandate, merchant, amount, date, the
  budgets it counts against and its receipt, so budgets and history are exact and queryable.

**Model choice:** the model is chosen per kind of job (classification, triage, planning, research…) and for interactive
chats, with a switch available mid-chat. Visible and adjustable; picked at onboarding from the provider's current models
(a main one and a cheap one, D100), never hard-coded.
