"""
The scripts and the skills kept in order (features §17, tech §4.6): small, tested and up to date, without you.

- `routine`: when, and what turns it on. `scripts_run`, then `skills_run`: its two runs, in one change set.
- `working`: what the run of the scripts has at hand. `mending`: what fails its checks, a part at a time.
- `scripts`, `skills`: what there is to look at, found by code. `alike`: what is nearly the same. `looks`: what was
  looked at already. `newer`: the packages.
- `same`: whether every script still does what it did, which decides between a change that is used and one that waits.
- `asking`: a model asked within the limit on what it costs.

As built: docs/as-built/upkeep.md.
"""

from jess.commands.upkeep import routine, scripts_run, skills_run

__all__ = ["routine", "scripts_run", "skills_run"]
