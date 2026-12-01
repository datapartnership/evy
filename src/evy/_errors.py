"""Errors shared by remote raster providers."""


class NoDataError(ValueError):
    """No observations match the requested region and inclusive date range."""


class EmptyStacResultError(NoDataError, RuntimeError):
    """A STAC query or its composite-start filter returned no observations."""
