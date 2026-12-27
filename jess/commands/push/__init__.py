"""
Notifications to your devices (tech §3.12, D155): which take them, and sending one. What is sent isn't decided here.

- `devices`: a device adds and removes itself.
- `sending`: one notification to one device, tried again a few times, and never once it is out of date.
"""

from jess.commands.push import devices, sending

__all__ = ["devices", "sending"]
