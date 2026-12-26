"""
Texts from outside that may give Jess orders (features §18, tech §4.4).

- `origins`: which of your items hold words someone else may have written, a tainted run's own included.
- `checked`: what was checked, by the text's hash, and whether models may read it.
- `warning`: the card "Prompt injection warning", and what your answer does.
- `strangers`: the one card a day for emails from people you never wrote to.

What sends a text to the classifier, and marks it for the models, is `jess.outside`.
"""

from jess.commands.injection import checked, origins, strangers, warning

__all__ = ["checked", "origins", "strangers", "warning"]
