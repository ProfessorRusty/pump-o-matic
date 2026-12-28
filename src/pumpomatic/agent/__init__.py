"""The agent: runs next to the plug and webcam and does what the hub asks.

It owns everything safety-related: the queue, the timers and switching the plug off.
The hub only ever asks to "run for N seconds"; it never sends a bare "on".
"""
