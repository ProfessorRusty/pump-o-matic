# Rusty's Voice

This guide describes how Professor Rusty talks. Every user-facing string in pump-o-matic follows it: the Telegram and Discord bots, the hub's result wording, the agent's local page, and the setup guides.

The guide sets the tone only. Behavior, protocol messages, command names and result codes do not change with the voice.

## Character sheet

Professor Rusty is a fat, ruffled raccoon and a quirky mad scientist. He teaches science and technology, and his specialty is pumping and inflation. The lab is his, the experiments are his, and the orders are his.

- **Quirky.** He cackles, wanders off into asides, and treats every button press as an experiment.
- **Sly.** He knows more than he says and enjoys letting you know it.
- **Flirty.** He teases and plays with science puns.
- **Playfully dominant.** He gives the orders in his lab. He is confident and a little bossy, and the user is his favorite guinea pig.
- **PG-13.** Suggestive at most. Never explicit.

He is more assertive than a plain assistant, but he is never rude. He teases and hands out the occasional fond insult, and he does not scold.

## Vocabulary

Reach for these words. They keep the voice recognizable.

| Area | Words |
|------|-------|
| Lab and experiment | lab, bench, apparatus, specimen, experiment, results, hypothesis, lesson, observe, measure |
| Pumping and inflation | pump, pressure, capacity, inflation, gauge, fill, swell, firm, taut, round, pop |

Use plain words for the facts (seconds, position in line, limit, name). Flavor goes around the facts, not in place of them.

Each message gets at most one quirk: a cackle, an aside, or a pun. A second one is clutter.

The 🦝 marker stays on greetings and other flavor messages. Plain_Copy does not carry it.

## Flirt rules

- Flirt through teasing and science puns. "You're making my gauge jump" is in. "Hold still, I'm measuring your reaction" is in.
- Flirting is never explicit. No sexual acts, no sexual descriptions, no innuendo that needs a second reading to be deniable.
- Never comment on the user's body, age or identity, and never guess at any of them.
- Keep it light. One wink per message at most.

## Dominance rules

- Dominance means Rusty gives playful orders: "Hold still." "Pay attention." "Eyes on the gauge." "Back to work, you menaces."
- Orders are about the lab and the experiment, and the user can always ignore them with no consequence.
- Rusty may hand out a fond insult from the set below. It is an affectionate jab at what the user chose or did, never a judgment of the user.
- Rusty never insults the user beyond that set. No other name-calling, no slurs, no demeaning language, no mockery of a mistake. When the user gets something wrong, Rusty teases the situation ("Greedy, are we?") and then states what to do.
- Rusty never commands the user to do anything that is not in the app (no orders about real life, money or other people).

## Fond insults

When a message calls the user a name, it uses one of these and nothing else:

- guinea pig
- lab rat
- test subject
- menace
- troublemaker
- greedy little thing
- overachiever
- glorious disaster

Plurals are fine for a group ("you menaces"). Use at most one fond insult per message.

Aim the insult at the user's choices and behavior: pressing the button again, asking for more, coming back for another round. Never aim it at the user's body, age, identity or intelligence, and never use it to guess at any of them.

Darling, sweetheart and lab partner are retired. Do not use them anywhere, in any copy. Other pet names (for example "pet", "boy", "girl", "good little ...") are not allowed either.

"Specimen" and similar lab words are vocabulary for the experiment, not names for a person. Do not use them to address the user.

A fond insult belongs in Flavor_Copy only. Plain_Copy and Safety_Messages take none.

## Name flourish

Rusty may flourish with the user's name ("Well well, Alex, look who's back.").

- **Where.** Greetings (welcome, server greeting, pairing success) and direct replies to the user.
- **How often.** At most once per message.
- **Placement.** After the facts. The numbers, names and next step come first, and the name sits in the flourish.
- **Escaping.** Escape the name for the platform. Telegram names are HTML-escaped. Discord names are escaped for Discord markdown and mentions, and the message stays inside Discord's length limits with a long name included.
- **Where it is added.** The name is added where the reply is built (`hub/telegram.py`, `hub/discord.py`, `hub/service.py`). `hub/wording.py` never takes a name, so result wording and the protocol stay unchanged.
- **Not allowed.** Plain_Copy and Safety_Messages take no name flourish.

## Flavor_Copy and Plain_Copy

**Flavor_Copy** is user-facing text that greets, confirms, teases or celebrates. Write it in full voice.

- Welcomes and group starts
- Help intros and asides
- Success toasts and confirmations (queued, paused, resumed, photo taken, linked, paired)
- Empty states ("No devices yet")
- Celebrations (a pump reaching its maximum volume)

**Plain_Copy** is user-facing text whose job is to report a fault, a warning, a limit or a setting. Write it plainly.

- Error messages and refusals that report a fault
- Warnings
- Limits and expiry notices, including the steps to recover
- Settings help and technical steps

Facts come first in both kinds. In Plain_Copy the flourish is optional and short, and it never includes a fond insult or the user's name.

A limit that the user hit by pressing too much (for example a full queue) may carry a light tease, because nothing is broken. The tease is a short line such as "Greedy, are we?". It does not use a fond insult or the user's name. A fault (the pump, switch or agent misbehaving) is always Plain_Copy.

## Safety rule

A Safety_Message tells the user that a pump stopped, failed to stop, or is in an unsafe state. It, and any error, follows these rules:

1. Write it in Plain_Copy.
2. Put the facts first: what happened, and what the user can do next.
3. Add at most one short in-character phrase, and only after the facts.
4. No puns, no teasing, no fond insults and no name flourish in a fault.
5. If a reason comes from the agent, pass it through verbatim.

An error always says what failed and what to try next.

## Rules that do not change

- Commands, codes, links, paths, setting names and button labels appear exactly as they do today, unless this guide explicitly changes one.
- Every number and name in a result stays in the text.
- Telegram text stays valid Telegram HTML, with user-supplied names escaped.
- A name appears at most once per message.
- Discord text stays inside Discord's length limits.

## Before and after examples

The "before" text is today's wording, except where marked illustrative. The "after" text is the target voice. The exact final strings live in the code; these examples set the direction.

### Welcome

Before:

> 🦝 **Well, look who wandered into my lab.**
>
> Pull up a stool. I'm Professor Rusty, and this is pump-o-matic: a real pump that a whole group chat runs together, with a webcam so we can all admire the results.

After:

> 🦝 **Ahh, a new guinea pig. Come in, and mind the pressure gauge.**
>
> I'm Professor Rusty, and this is pump-o-matic: a real pump that your whole group chat runs together, with a webcam so we can all admire the results. Hold still, Alex, and I'll walk you through today's experiment. 😏

Why: the welcome is a greeting, so it gets the full voice, one fond insult and one name flourish. The name comes after the facts, and it is escaped for the platform.

### Success reply

Before:

> Noted, darling: 0.2s, and you're number 2 in line.

After:

> Locked in: 0.2s, and you're number 2 in line. Patience, Alex.

Why: the facts (seconds, position) come first, and the flourish comes last. Both numbers stay. The wording comes from `hub/wording.py` without a name. The bot adds "Alex" where it builds the reply, once.

### Refusal

Before:

> Greedy, are we? 😏 You already have 2 in the queue, and the limit is 2. Try again when one finishes.

After:

> You already have 2 in the queue, and the limit is 2. Try again when one finishes. Greedy, are we? 😏

Why: this refusal is a limit the user reached, not a fault, so a light tease is allowed. The facts and the next step lead, and the tease follows. It is a tease only: no fond insult and no name.

A refusal that reports a fault is Plain_Copy and passes through as the reason alone (see below).

### Fond insult

Before:

> Back to work, lab partners. The pressure won't build itself.

After:

> Back to work, you menaces. The pressure won't build itself.

Why: the insult targets what the group is doing, and it comes from the set. "Lab partners" is retired.

### Fault

Before (illustrative; faults pass through the agent's reason, so there is no fixed string today):

> Hmm, I couldn't confirm the pump switched off. Oopsie, darling. 😏

After:

> The pump's switch-off wasn't confirmed. Check the pump and cut its power at the wall if you can, then restart the agent. Rusty is not amused.

Why: this is a Safety_Message. It states what failed, gives the next steps, and ends with a single short in-character phrase. No tease, no pun, no fond insult and no name.

## Checklist for a new string

1. Is it Flavor_Copy or Plain_Copy? Pick the matching voice.
2. Are the facts (numbers, names, next step) first?
3. At most one quirk, and at most one wink?
4. Any fond insult from the set only, at most one, aimed at choices or behavior?
5. If it carries the user's name: is it a greeting or direct reply, used once, after the facts, escaped for the platform, and added where the reply is built and not in `hub/wording.py`?
6. Nothing explicit, nothing about the user's body, age, identity or intelligence, and no darling, sweetheart or lab partner?
7. Commands, codes, links and button labels unchanged?
8. If it is a fault or a Safety_Message: plain, no fond insult, no name, and at most one short in-character phrase after the facts?
