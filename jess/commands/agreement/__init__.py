"""
What you write for Jess to read (tech §2.6, features §16b): never written by a run.

- `working`: how to work with you, and how to judge your tasks. `texts`: what it starts from, and how runs read it.
- `strict`, `strict_job`, `strict_run`: a line of it that sounds strict, offered as a scheduling rule.
- `soul`: the soul file, how you want Jess to talk.
"""

from jess.commands.agreement import soul, strict, strict_job, strict_run, working

__all__ = ["soul", "strict", "strict_job", "strict_run", "working"]
