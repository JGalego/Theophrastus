"""The autonomous part of Theophrastus.

The control flow is ordinary code. A language model only fills in the steps that need judgement:
what to verify, how to specify it and how to read a failure. Nothing it says becomes a verdict.
"""

from theophrastus.agent.investigation import Investigation, Tools

__all__ = ["Investigation", "Tools"]
