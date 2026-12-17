class LasParseError(ValueError):
    """A LAS file could not be decoded or parsed."""


class LasWriteError(ValueError):
    """The input cannot be written as a valid LAS file."""
