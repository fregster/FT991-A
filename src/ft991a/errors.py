"""Exception hierarchy. Every error raised deliberately by this package derives from Ft991aError."""


class Ft991aError(Exception):
    """Base class for all errors raised by this package."""


class FormatError(Ft991aError):
    """The input is not a well-formed firmware file of the expected kind."""


class ChecksumError(FormatError):
    """A stored checksum does not match the content it protects."""


class PatchError(Ft991aError):
    """A patch cannot be applied safely to the given image."""
