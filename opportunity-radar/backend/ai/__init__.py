"""Public surface for the factual first pass. Importing this module does no I/O."""

from .deepseek import DEFAULT_MODEL, analyze, configured
from .policy import ALLOWED_KINDS, VERSION, AnalysisError

__all__ = ["ALLOWED_KINDS", "DEFAULT_MODEL", "VERSION", "AnalysisError", "analyze", "configured"]
