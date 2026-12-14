"""tool-delegate: AI agents hold only what they were delegated, never more than the step before. Zero dependencies."""

from tool_delegate._version import __version__
from tool_delegate.delegation import Delegation, DelegationDenied, DelegationError, Step

__all__ = ["Delegation", "DelegationDenied", "DelegationError", "Step", "__version__"]
