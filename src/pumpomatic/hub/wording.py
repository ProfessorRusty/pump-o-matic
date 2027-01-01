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
BAD_SECONDS = "Pick more than 0 and at most {max:g} seconds. Those are the safety limits."

# Posted in every chat with a panel for the pump, when a run reaches the max volume.
POPPED = "💥 {name} has popped at {limit}, the most the lab can take. The pump rests until its owner resets the stats. Magnificent results."

AGENT_RESULTS = {
    # Successes
    "queued": "Locked in: {seconds:g}s, and you're number {position} in line. Patience, you menace.",
    "photo_taken": "Photo taken, and it's on its way. Smile for the lab! 📸",
    "paused": "Paused. The queue waits until you resume. The experiment can spare a moment.",
    "resumed": "Resumed. Back to work, you menaces.",
    "stopped": "Stopped, and the bench is cleared. Waiting runs dropped: {cleared}.",  # Number last: no plurals.
    # Refusals
    "limit_reached": (
        "You already have {mine} in the queue, and the limit is {max}. "
        "Try again when one finishes. Greedy, are we? 😏"
    ),
    "queue_full": "The queue is full. Try again in a little while. The apparatus is at capacity.",
    "bad_seconds": BAD_SECONDS,
    "popped": "This pump has popped, so it takes no more air until its owner resets the stats. 💥",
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
