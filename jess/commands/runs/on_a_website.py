"""What the run that acts on a website holds (tech §5.5): its browser, what you approved, and the page as it is."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # It is opened by what uses the runs
    from jess.browser.interface import Browser, Page


@dataclass
class OnAWebsite:
    browser: Browser
    # Where it starts, and all it may write there, by name
    address: str
    values: Mapping[str, str]
    # The names of the files it may give
    files: frozenset[str]
    # Said before the first step that may do something there
    acts: Callable[[], None]
    page: Page | None = None
    # The words of the page before the last click: what was there already shows nothing
    before: str = ""
    begun: bool = False
    clicked: bool = False
    # How often the browser had sent something by then
    sent_before: int = 0
    # A step that may do something was begun, and no page came after it: nobody knows what it did
    in_doubt: bool = False
    # The addresses the pages asked for and were refused, all along
    refused: set[str] = field(default_factory=set)

    def begin(self) -> None:
        """Before each step that may do something there."""
        if not self.begun:
            self.begun, self.sent_before = True, self.page.sent if self.page else 0
            self.acts()
        self.in_doubt = True

    def saw(self, page: Page) -> None:
        """The page after a step, which says how often something was sent."""
        self.page, self.in_doubt = page, False
        self.refused.update(page.refused)

    @property
    def may_have_sent(self) -> bool:
        return self.in_doubt or (self.begun and self.page is not None and self.page.sent > self.sent_before)

    def says(self, words: str) -> bool:
        """Whether the page says this now, and didn't before the last click."""
        looked_for = " ".join(words.split()).lower()
        now, before = (" ".join(each.split()).lower() for each in (self.page.text if self.page else "", self.before))
        return bool(looked_for) and looked_for in now and looked_for not in before
