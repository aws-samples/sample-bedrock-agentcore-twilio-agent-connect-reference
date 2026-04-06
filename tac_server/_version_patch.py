"""
Workaround for TAC SDK PackageNotFoundError.

The TAC SDK calls `importlib.metadata.version("tac")`, but the package is
distributed as `twilio-agent-connect`. This monkey-patch falls back to
the correct distribution name.

Bug details: notes/issues/tac-version-metadata-bug.md
Must be imported before any `tac` imports.
"""

import importlib.metadata

_orig_version = importlib.metadata.version


def _patched_version(name: str) -> str:
    try:
        return _orig_version(name)
    except importlib.metadata.PackageNotFoundError:
        if name == "tac":
            return _orig_version("twilio-agent-connect")
        raise


importlib.metadata.version = _patched_version  # type: ignore[assignment]
