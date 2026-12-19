"""Exception hierarchy shared across QuestLegacy.

Everything raised deliberately inherits QuestLegacyError so the CLI can report
it without a traceback and exit with a defined status code.
"""


class QuestLegacyError(Exception):
    """Base class for errors the CLI reports without a traceback."""


class EvidenceViolation(QuestLegacyError, ValueError):
    """A record violated an evidence rule before reaching the database."""


class MalformedInputError(QuestLegacyError):
    """A seed file or supplied artifact could not be parsed."""


class UnsupportedError(QuestLegacyError):
    """The request named a release train or mode the registry does not cover."""
