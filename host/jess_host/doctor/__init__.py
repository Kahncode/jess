"""
`jess doctor`: checks of a Jess server, each reporting a pass, a warning or a failure.

The checks' logic reads facts through `Host` (`facts.py`) and never calls Docker or the system itself: `SystemHost`
(`system.py`) does, so the checks are tested with a fake host. A check registers itself with `@check` (`core.py`);
adding one is a new function in `checks/`.
"""
