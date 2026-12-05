"""Errors raised by the CAT client and conformance suite."""

from ft991a.errors import Ft991aError


class CatError(Ft991aError):
    """Base class for CAT errors."""


class CatalogueError(CatError):
    """The command catalogue is inconsistent (a template cannot be parsed)."""


class RefusedFrameError(CatError):
    """The transport refused to send a frame. Nothing was written to the radio."""


class DeniedCommandError(RefusedFrameError):
    """The frame is on the hard deny-list (service, calibration, identity, region, TX...)."""


class MalformedFrameError(RefusedFrameError):
    """The frame is not a well-formed read or set of a documented command."""


class CatTimeoutError(CatError):
    """The radio sent no complete answer in time."""


class CatRejectedError(CatError):
    """The radio answered ``?;``."""


class CatProtocolError(CatError):
    """The radio's answer does not fit the request."""


class SuiteAbortedError(CatError):
    """A safety precondition failed, or a set could not be undone: the suite stopped."""


class ScanRefusedError(CatError):
    """The SWR scan refused to start: a setting or a precondition failed. Nothing was keyed."""


class ScanAbortedError(CatError):
    """The SWR scan stopped part way: an unexpected answer, a state change or a time limit."""
