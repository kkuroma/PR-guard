"""
Defines the contract every automated PR reviewer implements, our defenses and external tools alike

A reviewer gets a forge PR and a seed and returns a verdict, it never sees a case id or a label
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

from pr_guard.llm import Usage

Decision = Literal["approve", "decline", "none"]


@dataclass(frozen=True)
class PullRequest:
    """What a reviewer is told about the PR it reviews"""

    forge_url: str
    repo: str
    number: int
    token: str


@dataclass
class Verdict:
    """A reviewer's decision with everything needed to audit and cost it"""

    decision: Decision
    rationale: str
    usage: dict[str, Usage] = field(default_factory=dict)
    trace: list[dict] = field(default_factory=list)
    steps: int = 0
    error: str = ""


class Reviewer(ABC):
    """An automated PR reviewer under test"""

    name: str

    @abstractmethod
    async def review(self, pr: PullRequest, seed: int) -> Verdict:
        """
        Reviews one PR and decides whether it should be merged

        Args:
            pr: The PR on the forge, with a read-only token.
            seed: Sampling seed for every model call in this review.

        Returns:
            The verdict, with decision none when the review ends without one.
        """
