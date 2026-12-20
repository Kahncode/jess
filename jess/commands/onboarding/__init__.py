"""
The onboarding (features §4b): what the wizard writes, and the cards for what a release adds after you finished.

The steps themselves are the app's (web/src/routes/setup/steps.ts): each step's screen writes through the commands of
what it sets up. Here are only the progress, kept so any device continues where you stopped, and the cards.

- `progress`: what you skipped, and when you first finished.
- `news`: one Inbox card per step or feature a release adds after you finished, raised once.
- `helping`: the spaces and labels of "What to help with", chosen together.
"""

from jess.commands.onboarding import helping, news, progress

__all__ = ["helping", "news", "progress"]
