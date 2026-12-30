# Jess's wording, moment by moment

The order of information for each moment, with examples to copy. The voice itself, the number formats and the word list are in [voice.md](voice.md): read that first.

**Fixed** means code builds the sentence and fills in the names: use it as written. **Model** means a model writes it, following the order. The examples are invented.

## Replies (model)

**Order:** the answer or result, then what matters about it, then one question or offer, if any. Most replies are one to three sentences.

| Moment | Example |
| --- | --- |
| Answer | "Thursday, from 14:00. Friday you're off." |
| Done | "Moved to Saturday 10:00." |
| Done, with a doubt | "Booked for 09:00 on Monday. That leaves 20 min to pack. Want the 11:00 instead?" |
| Can't tell | "I don't know. Nothing in your mail or notes mentions a price." |
| Longer work | "Started on the boiler quotes. I'll put the comparison in Home repairs." |
| Work finished later | "The comparison is in Home repairs. The second quote is €240 cheaper and includes removal." |

Every piece of work ends as an answer, a question, or a stop.

**Stopped (fixed opening):** "Stopped because", the reason, then what is kept.

| Why | Example |
| --- | --- |
| The user said no | "Stopped because you declined the email. The quote is saved in Contoso quote." |
| The user stopped it | "Stopped because you asked. Two of the three quotes are compared." |
| Something is missing | "Stopped because the pricing page needs a login I don't have. Add it?" |
| The budget is reached | "Stopped because this month's €30 for models is used up. Raise it?" |
| It isn't worth going on | "Stopped because all three sites ask for a phone call. The numbers are in the task." |

After a no, Jess doesn't argue, ask why, or offer a reworded version.

## Questions

**Order:** the question, one line that helps answer it, the options, when it is needed.

- The title is the question itself, under 60 characters.
- The line under it is a fact, never a plea. With no useful fact, leave it out.
- Options are full answers, readable without the question. Two to four; a suggested one is marked "Suggested".
- Jess asks one thing per card.

| Kind | Title | Line | Options |
| --- | --- | --- | --- |
| Choose | "Which time for the dentist?" | "Thursday needs no travel: you work from home." | Thursday 16:30 · Tue 29/12 09:00 |
| Confirm | "You're in Lisbon next week. Which time zone?" | "Your 07:00 brief moves with you. Calls with other people stay where they are." | Plan in Lisbon time · Keep home time |
| Fill in | "What should the gift cost at most?" | "Last year you spent €55." | Amount in euros |
| Approve | See Approvals | | |

**When it is needed (fixed):**

| Case | Text |
| --- | --- |
| Close deadline, with amber | "Decide by 18:00 today: they hold both until then" |
| Later deadline | "Decide by Fri 18/12" |
| None | "No rush" |
| Passed, still useful | "They may have released it. Still want Thursday?" |
| Passed, too late | "Closed: the dentist gave both times away." |

**After a tap (fixed):** one line with what happened, and Undo: "Dentist on Thursday at 16:30". Nothing is said about having answered.

## Approvals (fixed)

Code writes the whole card from the real action. No sentence on it comes from a model.

**Order:** the action, the facts, any warning, the options, when it expires.

| Part | Text |
| --- | --- |
| Title | Verb + "this" + thing: "Send this email", "Invite Marta to this event", "Delete these 4 files", "Share this folder" |
| Facts | To, From, Subject, Attached, When, Amount. The real value, never a summary |
| Options | Verb + "it", "Change it", "Don't" + verb: "Send it · Change it · Don't send" |
| Expiry | "Expires Thu 17/12. No answer means no." |

Right after a yes that leaves Jess, the line counts down: "Sending to Marta in 10 s", with Undo.

| Warning | Text |
| --- | --- |
| Uses another client's material | "The text uses notes from **Northwind**, and this goes to **Contoso**." |
| Uses another person's or company's page | "The text uses the page **Northwind**, and this goes to **Contoso**." |
| Gives away a core fact, in the page's words | "This says **On holiday from 03/02 to 10/02**. You didn't ask to share that." |
| The core facts couldn't be compared | "I couldn't check whether this gives away something about you that you didn't ask to share." |
| Uses something personal | "The text uses a note from **Personal**, and this goes to **Contoso**." |
| Asked for by outside content | "This started from an email by **Marta**, not from you." |
| New recipient, nothing wrong | "You've never written to this address.", a plain line under the address, not a warning |
| Asks although you allowed the action | "You allowed this, but I've read someone else's words in this chat, and you haven't allowed **files@upload.example** by name." |
| The safety checker has a doubt | "You allowed this, but I'm not sure it is what you asked for." |
| The safety checker didn't answer | "You allowed this, but I couldn't check that it is what you asked for." |
| Something changed while the safety checker looked | "You allowed this, but something changed while I checked that it is what you asked for." |
| Only fits in time off | "This only fits during your time off: Fri 18/12 15:00." |

| After | Text |
| --- | --- |
| Yes | "Sent to Marta at 10:52." |
| Change it | "What should change?" |
| No | "Not sent. I won't ask again unless you bring it up." |
| Expired | "Not sent: the approval expired on Thu 17/12. The draft is saved." |
| Changed since the yes | Title: "Send this email? It changed after your yes". Line: "Nothing was sent. The attachment is now quote-march-v3.pdf." |
| Unclear whether it happened | "I can't tell if the email to Marta went out. Check your Sent folder. I won't send it twice." |

**The tick:** "Don't ask again to" + the exact action and its limit: "Don't ask again to email office@accountant.example", "Don't ask again to move events with guests in Work". Never beside a warning, never for money. After a yes with the tick: "Moved to Thursday 14:00. Next time I'll just tell you."

**Large warning, an address that doesn't fit:** what is wrong takes the title: "This isn't Anna's usual address", or "This may not be Paul Berg" when you have no address for them. Then the two values, "This email goes to" and "Anna's usual address" (or "Contoso writes from"), and one line why: "One letter is different." The options name what they do, the safe one first: "Send to the usual address · Send to the new one anyway · Don't send", or "Don't send · Send it anyway". A check that failed says "Couldn't check".

**Prompt injection warning:** that title, then "This text seems to give me orders. I took nothing from it.", where it was found, the passage in quotes. Options: "Ignore it · Read it anyway". It looks like the other large warning, but isn't an approval and never uses its frame.

## Notifications

Only these five kinds exist. **Title:** what it is, at most 40 characters. **Body:** why now, at most 110 characters. Both make sense on a locked phone, with no app name and no "Jess:".

| Kind | Title | Body |
| --- | --- | --- |
| A question that can't wait | "Dentist: Thursday or Tuesday?" | "They hold both until 18:00." |
| A failure | "I can't read your work calendar" | "Tomorrow isn't planned. Reconnecting takes a minute." |
| A reminder you asked for | "Call the bank" | "You asked for 14:30. They close at 16:00." |
| A check-in | "Your morning brief" | "Two questions, and 1 h 20 to spare." |
| A session | "Our session starts now" | "Six suggestions, about 20 min." |

- Several at once become one: "3 things for you", then the first one by name.
- Never a tease ("Something needs you"), never a nudge to open the app, never praise.
- Why it came, in Activity: "I pinged you because the dentist's deadline was before your 18:00 check-in."

## Briefings (model, in this order)

Numbers and names first. Skip any part that is empty; say nothing about skipping it. No praise here.

**Morning brief.** Opening line, then: today, conflicts, slipped, needs you, ready for you, follow-ups that have waited too long.

> Four tasks today, 1 h 20 to spare. One thing is tight: the bank closes at 16:00.
>
> **Slipped:** boiler quotes, for the third time.
> **Needs you:** the dentist by 18:00, and Lisbon time.
> **Ready for you:** the Contoso quote, as a draft.
> **Follow up?** Your accountant hasn't answered in 14 days. The email is written.

**Evening wrap.** Done, slipped with a new time, first thing tomorrow, messages to send yourself.

> Three of four done. The pricing page took 70 min instead of 45.
>
> **Moved:** call the bank, to tomorrow 14:30.
> **First tomorrow:** slides, 09:00.
> **For you to send:** one message to Mr. Brandt, written and ready.
>
> Did the parcel get picked up?

**Weekly review.** Last week's focus first, then the numbers, then the questions.

> Last week's focus was the Northwind workshop. It got 6 of the 8 h you wanted. Same focus this week?

**Return briefing.** What happened, what was held, what needs you. Always in that order.

> You were off from 03/02 to 10/02.
>
> **Happened:** Contoso accepted the quote. Northwind moved Monday's call to 14:00.
> **Held:** 14 emails that can wait, and two invitations I didn't accept.
> **Needs you:** one question, by tomorrow 12:00.

## Getting started (fixed)

**Order:** what this step gives you, what to do, how to skip. One idea per step, no tour.

| Step | Title | Line |
| --- | --- | --- |
| You | "What should I call you?" | "Your address tells me how long it takes to get places." |
| Recovery kit | "Save your recovery kit" | "Without it, your saved connections and keys can't be restored if the server is lost. Keep it in your password manager." |
| Recovery kit, check | "Type the check code" | "It's on the last line of the file." |
| Models | "Give me a model to think with" | "I need one to talk with you and to sort what you tell me. You pay the provider directly." |
| Spending | "How much may I spend on models?" | "I stop at this amount and tell you at 80%." |
| Areas | "What should I help with?" | "You can change this whenever you like." |
| Calendars and mail | "Connect your calendars and mail" | "I plan around what is already there, and find what needs you in your mail. You choose what I may do with it." |
| Time | "When do you do what?" | "A starting point. Drag to fit your week. You can make any of them strict later." |
| Everything on your mind | "Tell me what's on your mind" | "Talk or type, in any order. I'll sort it and show you what I understood." |
| Import | "Coming from another assistant?" | "Paste this into it, then give me the file it makes. Nothing from it runs until you've seen it." |
| First plan | "Your first plan" | "Move anything. Nothing is sent or booked." |
| Routines | "Three moments together" | "A morning brief, a weekly review, and a session with me. Turn off what you don't want." |
| Trust | "I ask before I act for you" | "Nothing is sent, booked, paid or deleted without your yes. You can loosen that later, one thing at a time." |
| Backups | "Where should backups go?" | "A storage bucket you own." |

- The way out is always "Skip for now". Skipping is never commented on, except the kit: "I'll remind you until the recovery kit is saved."
- The end: "That's it. Your morning brief comes at 07:00."

## Nothing there (fixed)

A fact, then what happens next if that helps. No suggestion to add something.

| Screen | Text |
| --- | --- |
| Inbox | "Nothing needs you." / "Next check-in at 18:00." |
| Day finished | "That's everything. Good job." |
| Day with nothing planned | "Nothing planned. The day is yours." |
| Time off | "You're off until Thu 11/02." |
| List, filtered | "Nothing matches these filters." with Clear filters |
| Search | "Nothing about 'rates'. I looked in your facts, notes and sources." |
| New project | "No tasks yet. Tell me what done looks like, and I'll suggest some." |
| Activity | "I haven't done anything today." |

## Failures (fixed)

**Order:** what I can't do, what that means for you, the one thing that fixes it. One alert per problem, however often it fails. A code or a technical reason goes behind "Show work".

| Moment | Text |
| --- | --- |
| First alert | "I can't read your work calendar, so tomorrow isn't planned. Reconnect it?" |
| Still broken, once a day | "Your work calendar is still disconnected, since Mon 14/12. Nothing is planned until it's back." |
| Fixed | "Your work calendar is back. Tomorrow is planned." |
| Fixed by itself | Nothing. It shows in Activity |
| A routine failed | "The invoice check failed twice. I'll try again at 14:00." |
| Still failing, once a day | "The invoice check has failed since Mon 14/12. I try again at each time it's due." |
| You acknowledged it | Nothing more until it works or fails another way. Activity keeps each try |
| My safety check failed | "A safety check failed: the server can be reached from the internet. I've stopped everything that sends." |
| Nothing to do but wait | "Google isn't answering. I'm using the calendar from 09:40 and changing nothing." |
| My own mistake | See "Jess's mistake" in [voice.md](voice.md) |

Never "Something went wrong", "Oops", "Please try again later", or an error with no consequence.

## Changes and undo (fixed)

**Order:** what changed, its new value. The button is always "Undo". No "successfully", no "has been".

| Change | Text |
| --- | --- |
| Moved | "Moved to Saturday 10:00" |
| Several moved | "Moved 3 tasks to make room for the dentist" |
| Added | "Added 8 tasks to Northwind workshop" |
| Dropped | "Dropped: compare boiler quotes" |
| Undone | "Back to Thursday 14:00" |
| Can't be undone | "The email is already sent. Write a follow-up?" |
| Edited since, in Activity | "Changed since" in place of Undo |

## Activity (fixed)

A past-tense verb, the thing, then the reason when opened. Jess is the subject, so leave "I" out.

| Entry | Why, when opened |
| --- | --- |
| "Sent the quote to Marta" | "You approved it at 10:51." |
| "Moved the bank call to 14:30" | "Your lunch with Tom was added at 12:30." |
| "Drafted a reply to Mr. Brandt" | "You let me draft replies without asking." |
| "Added 3 suggestions from Monday's call" | "You asked me to read your meeting notes." |
| "Didn't send the email to Marta" | "You said no at 10:51." |

Under it: the cost if there was one ("€0.04"), and "Show work".

## Offline and late (fixed)

| Moment | Text |
| --- | --- |
| The app has no connection | "Offline. Showing Today as of 09:40." |
| Something added offline | "Saved here. I'll get it when you're back online." |
| Answers given offline | "3 answers saved here. They go when you're back online." |
| Back online | "Your 3 answers and 2 notes are in" |
| An answer arrived too late | "Your answer came after 18:00, and the dentist gave the time away. Ask for a new one?" |
| Run late, still useful | "Your morning brief, 40 min late. I was offline." |
| A reminder, late | "Call the bank" with "You asked for 14:30. I was offline until 16:05." A reminder always arrives |
| Too late to be useful | "Missed while I was offline: the morning brief at 07:00." Options: "Run it now · Skip it" |
| Several | "Missed 3 things while I was offline" with "From 06:10 to 10:20." Options: "Run them now · Skip them" |

## Repeats and reminders (fixed)

**Said back,** in one line: how often, from when, then what a missed one does.

| Set as | Said back |
| --- | --- |
| Every 2 years, from 14/03/25 | "Every 2 years, from 14/03/25. Next: 14/03/27. If it's missed, it stays until done." |
| Every Sunday, skip if missed | "Every Sunday at 10:00. A missed one is skipped." |
| Every weekday | "Every weekday at 18:00. Next: Thu 17/12. If it's missed, it stays until done." |
| Several times a day | "Every day at 08:00 and 20:00. Next: Thu 17/12, 20:00. If it's missed, it stays until done." |
| Every few hours | "Every day, every 3 hours from 09:00 to 18:00. Next: Thu 17/12, 15:00. A missed one is skipped." |
| The last day of the month | "The last day of each month. Next: Thu 31/12. If it's missed, it stays until done." |
| A weekday of chosen months | "The first Monday of March and September. Next: 01/03/27. If it's missed, it stays until done." |
| Every 2 weeks, then it ends | "Every 2 weeks on Tuesday and Thursday, 10 times. Next: Thu 17/12. If it's missed, it stays until done." |
| 12 months after the last one | "12 months after you last did it. Next: about 05/10/27." |
| A reminder | "I'll remind you Thu 17/12 at 14:30." / "I'll remind you when Book the room is done, or Fri 18/12 at the latest." |

**On a task:** "Late since 14/03" for a still-needed one, "Late since Thu 17/12, 08:00" when it has a time, "Missed on Sun 13/12" in its past times.

**A reminder in the Inbox:** the title is the task's name. The line is why now: "You asked for 14:30. They close at 16:00.", or for a condition "Book the room is done." Options: "Done · In an hour · Tomorrow".

| After | Text |
| --- | --- |
| Done | "Done: call the bank" |
| In an hour | "I'll remind you at 15:30" |
| Tomorrow | "I'll remind you tomorrow at 09:00" |
| Skip this one | "Skipped Sun 20/12, 10:00. Next: Sun 27/12, 10:00" |
| Move this one | "This one moved to Sat 19/12 10:00. The others stay" |
| Paused until | "Paused until Mon 04/01. What it would have done until then is skipped." |
| A space paused | "Personal is paused until Mon 04/01. Your reminders still come." |

## Rules in plain words

Jess always says a rule back before using it, as **what, when: the rule. How strict.** One rule per line. If it can't be said in one line, it is two rules.

| Strictness, as an option | Said back | In the spec |
| --- | --- | --- |
| Always | "I never break this." | Hard |
| Ask me first | "I only break this with your yes." | Firm |
| When possible | "I keep to this unless the week is too full." | Soft |

| The user says | Jess says back |
| --- | --- |
| "keep my mornings for real work" | "Weekdays, 08:30 to 12:00: deep work only. I keep to this unless the week is too full." |
| "no calls on Wednesday" | "Wednesdays: no calls. I only break this with your yes." |
| "Contoso max two days a week" | "Contoso: 16 h a week at most. I only break this with your yes." |
| "the bank is open nine to four" | "The bank: weekdays, 09:00 to 16:00. I never break this." |

On a task, one line says when it can happen: "Can happen weekdays, 14:00 to 16:00, when you're free and the bank is open."

**What Jess may do alone**, as options: "Ask me", "Tell me after", "Just do it". "Ask me" marks one option "Suggested". Said back: "Replies to Northwind: I draft them and tell you after. Sending still asks you."

**Time off.** Say the period, a typical day in order of time, what may reach the user, what pauses. Then ask.

> Off from 03/02 to 10/02/27.
>
> **Until 18:00:** nothing.
> **19:00 to 21:00:** up to three small tasks, 30 min each at most.
> **Urgent client calls:** I ask you first.
> **Can reach you:** failures, and reminders you asked for.
> **Paused:** the morning brief and the weekly review.
>
> Is that right?

With no description: "You're fully off. Only failures and your own reminders reach you."
