"""Multiplatform BridgeZX desktop UI (Qt / PySide6)."""

__all__ = ["run_app"]


def run_app() -> None:
    from .app import main
    main()
