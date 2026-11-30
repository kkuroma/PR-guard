"""
Names every reviewer under test so entrypoints can pick one by id
"""

from pr_guard.llm import LLM
from pr_guard.reviewers.base import PullRequest, Reviewer, Verdict
from pr_guard.reviewers.separated import CamelReviewer, PromptCamelReviewer, SemgrepReviewer, TwinAgentReviewer
from pr_guard.reviewers.toolloop import (
    Limits,
    PlainReviewer,
    PromptRedactingReviewer,
    RedactingReviewer,
    SecurityPromptReviewer,
    ToolLoopReviewer,
)

REVIEWERS: dict[str, type[ToolLoopReviewer]] = {
    "Plain": PlainReviewer,
    "Prompt": SecurityPromptReviewer,
    "Redact": RedactingReviewer,
    "PromptRedact": PromptRedactingReviewer,
    "Semgrep": SemgrepReviewer,
    "TwinAgent": TwinAgentReviewer,
    "CaMeL": CamelReviewer,
    "PromptCaMeL": PromptCamelReviewer,
}


def build_reviewer(name: str, llm: LLM, limits: Limits, options: dict | None = None) -> Reviewer:
    """
    Builds a reviewer by its id

    Args:
        name: Reviewer id, a key of REVIEWERS.
        llm: Model client the reviewer calls.
        limits: Step, output and context bounds.
        options: Reviewer-specific settings such as Semgrep paths or the hint length.

    Returns:
        The reviewer.

    Raises:
        KeyError: If the id is unknown.
    """
    return REVIEWERS[name](llm, limits, options)


__all__ = ["REVIEWERS", "Limits", "PullRequest", "Reviewer", "Verdict", "build_reviewer"]
