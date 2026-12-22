"""Errors raised by the framework.

Messages are written to the audit tables, so they must never contain row values.
"""


class FrameworkError(Exception):
    """Base class for errors whose message is safe to store and display."""


class ConfigError(FrameworkError):
    """The configuration is invalid."""


class DataError(FrameworkError):
    """The data does not match what the configuration promises."""
