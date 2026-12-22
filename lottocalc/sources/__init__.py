"""One module per data source, so a site redesign breaks only that module."""


class ParseError(ValueError):
    """A page did not have the structure its parser expects."""


class NotPosted(ParseError):
    """The site says a draw's results, or the jackpot after it, aren't available (yet)."""
