"""How the hub words what an agent did. Agents send a code and its numbers
(protocol.Result); the words people see live here, in the bot's voice.

The voice: Professor Rusty, a fat, furry raccoon who teaches science and technology.
Sly and flirty, but the facts stay accurate. Same voice as telegram.py and discord.py.

Each template is formatted with the result's data. A code missing here, or data
that doesn't fit its template, falls back to the agent's own plain message, so
an agent can add a code before the hub knows it.
"""

from __future__ import annotations

import logging

from pumpomatic.core import protocol as p

logger = logging.getLogger(__name__)

# Also the hub's own check in /pump, before a run reaches the agent.
BAD_SECONDS = "That's outside my safety limits, darling: pick more than 0 and at most {max:g} seconds."

# Posted in every chat with a panel for the pump, when a run reaches the max volume.
POPPED = "💥 {name} has popped! That's all {limit} the lab can take. The pump rests until its owner resets the stats."

AGENT_RESULTS = {
    # Successes
    "queued": "Noted, darling: {seconds:g}s, and you're number {position} in line.",
    "photo_taken": "Smile! 📸 Your photo's on its way.",
    "paused": "Experiment paused. The queue waits for you.",
    "resumed": "Resumed. Back to work, lab partners.",
    "stopped": "Stopped, and the bench is cleared. Waiting runs dropped: {cleared}.",  # Number last: no plurals.
    # Refusals
    "limit_reached": (
        "Greedy, are we? 😏 You already have {mine} in the queue, and the limit is {max}. "
        "Try again when one finishes."
    ),
    "queue_full": "The queue is full to the brim. Try again in a little while.",
    "bad_seconds": BAD_SECONDS,
    "popped": "It's popped, darling. 💥 No more air until the owner resets the stats.",
    "not_accepting": "{detail}",  # Plain on purpose: the reason can be a fault, e.g. switch-off not confirmed.
}


def result_text(result: p.Result) -> str:
    """What to tell the presser about a result."""
    template = AGENT_RESULTS.get(result.code or "")
    if template is not None:
        try:
            return template.format(**result.data)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            logger.warning("Result %r doesn't fit its template (%s). Using the agent's message.", result.code, exc)
    return result.message or ("Done." if result.ok else "Failed.")
