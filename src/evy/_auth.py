"""Google Earth Engine authentication utilities."""

import logging
import os

import ee

logger = logging.getLogger(__name__)

_initialized = False
_initialized_project: str | None = None
_explicit_project = False


def authenticate(project: str | None = None, force: bool = False) -> None:
    """
    Initialize Google Earth Engine authentication.

    Called automatically by other functions, but can be called explicitly
    to ensure authentication before starting analysis.

    Parameters
    ----------
    project:
        GEE project ID. If None, uses the project chosen explicitly earlier
        in this session; otherwise:
        1. GEE_PROJECT environment variable
        2. Default project from gcloud config
    force:
        Force re-initialization even if already initialized

    Raises
    ------
    RuntimeError
        If authentication fails (prompts user to run 'earthengine authenticate')
    """
    global _initialized, _initialized_project, _explicit_project

    # An explicit project choice outranks GEE_PROJECT until changed explicitly.
    explicit = bool(project)
    if not explicit:
        project = (
            _initialized_project if _explicit_project else os.environ.get("GEE_PROJECT")
        )
    if (
        _initialized
        and not force
        and (project is None or project == _initialized_project)
    ):
        logger.debug("Earth Engine already initialized")
        return

    try:
        ee.Initialize(project=project)
    except Exception as e:
        error_msg = str(e).lower()
        if "credentials" in error_msg or "authenticate" in error_msg:
            raise RuntimeError(
                "Earth Engine authentication required. "
                "Please run 'earthengine authenticate' in your terminal first."
            ) from e
        raise RuntimeError(f"Failed to initialize Earth Engine: {e}") from e

    _initialized = True
    _initialized_project = project
    _explicit_project = explicit or _explicit_project
    logger.info("Earth Engine initialized successfully")


def is_authenticated() -> bool:
    """
    Check if Earth Engine is initialized, without initializing it.

    Returns
    -------
    bool
        True if Earth Engine is initialized in this session, False otherwise.
        Call :func:`authenticate` to initialize it.
    """
    return _initialized or ee.data.is_initialized()


def _ensure_initialized(project: str | None = None) -> None:
    """
    Internal function to ensure GEE is initialized.

    Called by other modules before performing GEE operations.
    """
    authenticate(project=project)
