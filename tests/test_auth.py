"""Earth Engine project selection without remote authentication."""

from unittest.mock import patch

import pytest

import evy._auth as auth


def test_project_changes_reinitialize_and_identical_projects_reuse(monkeypatch):
    monkeypatch.setattr(auth, "_initialized", False)
    monkeypatch.setattr(auth, "_initialized_project", None)
    monkeypatch.setattr(auth, "_explicit_project", False)
    monkeypatch.delenv("GEE_PROJECT", raising=False)
    with patch.object(auth.ee, "Initialize") as initialize:
        auth._ensure_initialized("project-a")
        auth._ensure_initialized("project-a")
        auth._ensure_initialized("project-b")
        auth._ensure_initialized()
    assert [call.kwargs for call in initialize.call_args_list] == [
        {"project": "project-a"},
        {"project": "project-b"},
    ]


def test_environment_project_changes_are_honored(monkeypatch):
    monkeypatch.setattr(auth, "_initialized", False)
    monkeypatch.setattr(auth, "_initialized_project", None)
    monkeypatch.setattr(auth, "_explicit_project", False)
    with patch.object(auth.ee, "Initialize") as initialize:
        monkeypatch.setenv("GEE_PROJECT", "project-a")
        auth.authenticate()
        monkeypatch.setenv("GEE_PROJECT", "project-b")
        auth.authenticate()
    assert initialize.call_count == 2
    assert initialize.call_args.kwargs == {"project": "project-b"}


def test_explicit_project_outranks_environment(monkeypatch):
    monkeypatch.setattr(auth, "_initialized", False)
    monkeypatch.setattr(auth, "_initialized_project", None)
    monkeypatch.setattr(auth, "_explicit_project", False)
    monkeypatch.setenv("GEE_PROJECT", "project-b")
    with patch.object(auth.ee, "Initialize") as initialize:
        auth.authenticate("project-a")
        auth.authenticate()
    assert initialize.call_count == 1
    assert initialize.call_args.kwargs == {"project": "project-a"}


def test_failed_project_change_is_retried(monkeypatch):
    monkeypatch.setattr(auth, "_initialized", False)
    monkeypatch.setattr(auth, "_initialized_project", None)
    monkeypatch.setattr(auth, "_explicit_project", False)
    with patch.object(
        auth.ee, "Initialize", side_effect=[None, Exception("denied"), None]
    ) as initialize:
        auth.authenticate("project-a")
        with pytest.raises(RuntimeError, match="denied"):
            auth.authenticate("project-b")
        auth.authenticate("project-b")
    assert initialize.call_count == 3
