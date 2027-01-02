"""
A browser for one action on a website (tech §5.5), apart from everything else.

- `interface`: what any browser does for Jess, whoever runs it, and what it says of a page.
- `hosts`: which addresses an action may use.
- `local`: Chromium in the sandbox, behind that interface. `in_sandbox`: what runs there.
- `probe`: what a page could do from there, for `jess doctor --security` and CI.
"""
