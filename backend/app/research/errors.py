"""Error hierarchy for the Research Assistant application layer."""


class ResearchError(Exception):
    """Base class for all Research Assistant errors."""


class InvalidResearchRequestError(ResearchError):
    """Raised when an incoming research request is malformed."""


class ResearchSessionNotFoundError(ResearchError):
    """Raised when a referenced research session does not exist."""


class ResearchStoreError(ResearchError):
    """Raised when the research session store cannot satisfy an operation."""


class ResearchExecutionError(ResearchError):
    """Raised when the research pipeline fails to complete."""
