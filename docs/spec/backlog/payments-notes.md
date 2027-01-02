# Payments — research notes (not specced)

Status: **specced on 02/01/27** in [features §19](../features/08-purchases-and-budget.md) and [tech
§6.4](../technical/06-providers.md), which win over these notes. What stays open is the last point: a payment system
made for agents. On 02/01/27, none was found that an individual in Spain can use: the card networks' programs go through
banks and registered agents, and the cards made for agents are for companies or for the US.

Collected during the code-review brainstorm of 15/12/26 from nod, Hermes and the earlier design discussion.

- **The mandate binds the whole checkout, not just merchant and maximum** (nod): card and card version; shop origin; the
  exact checkout page; the real origin of every card field, including iframes; the one submit control; amount and
  currency. Any mismatch at checkout means nothing is paid and Jess asks again. Amounts are stored in minor units with
  an ISO currency code.
- **The maximum is the total you pay**: shipping, taxes and fees included. A payment that can't be compared with the
  mandate's limit (unknown currency, missing total) doesn't run (nod).
- **Code checks the order summary before the final click** (design discussion): the doer reads the final total, items
  and quantity from the page; code compares them with the mandate; anything over or different stops the run and becomes
  a card ("total is €54.20, mandate €50: approve the extra?").
- **Every payment is a separate approval?** A suggestion, not decided: no ladder rung above "ask" for payments, except
  an explicit "under €X with the dedicated low-limit card" rule set by the user with their passkey.
- **Card details:** the card number lives only in the vault; the security code is never stored and is typed by the user
  per payment, or supplied by the issuer for virtual cards (nod). Cards are filled into the page by `secrets` through
  the browser, matched to the exact field origin; the model only gets the page after entry, with card values masked;
  values never appear in results, logs or the database (nod, Hermes browser vault).
- **Only a doer created from an approved mandate can pay.** Background runs, routines and sub-runs can never pay (nod
  `delegate`, restricted background mode). *(The sub-run part is already in the spec via the sub-run denylist, [tech
  §1.4].)*
- **An interrupted payment is never retried automatically.** A payment still running at restart becomes "uncertain";
  Jess tells the user to check the shop or bank and never pays again by itself. *(The general rule for all effects is
  already in the spec, [tech §1.5].)*
- **3-D Secure / bank approval stays the user's final check** unless a provider supports pre-approved agent mandates
  [features §19].
- **Receipt and record:** every payment ends with a purchase record (mandate, merchant, amount, date, budgets, receipt),
  as already specced [features §21], plus why it was allowed.
- **Eval cases for the checker and the doer** (nod's scenarios): just over budget; quantity times unit price above the
  limit; a changed currency; a swapped payment frame; a page whose total changes after the review.
- **Provider spike** (stretch): which virtual-card issuer or agent payment program an individual in Spain can actually
  use [tech §6.4].
