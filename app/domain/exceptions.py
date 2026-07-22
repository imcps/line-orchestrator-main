"""Domain exceptions.

Services raise these; the API layer maps them to HTTP responses. Business
logic never imports HTTP concepts.
"""


class DomainError(Exception):
    """Base class for all domain errors."""


class NotFoundError(DomainError):
    """Requested entity does not exist."""


class DuplicateError(DomainError):
    """Entity with the same natural key already exists."""


class InvalidOperationError(DomainError):
    """Operation is not valid for the current state of the domain."""


class InvalidTransitionError(InvalidOperationError):
    """A status change violates the entity's state machine."""
