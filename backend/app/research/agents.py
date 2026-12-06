"""Specialized research agents built on the AIOS agent runtime (ROADMAP §5).

Each role is an ``AgentDefinition`` with a focused system prompt. They are
executed one-shot through the existing ``AgentRuntime`` + ``LLMAgent`` so they
inherit observability, state tracking, and the provider-neutral LLM boundary.
"""

from __future__ import annotations

from app.agents import AgentContext, AgentDefinition, AgentExecutionStatus, AgentRuntime
from app.agents.llm_agent import LLMAgent
from app.llm.manager import LLMManager
from app.llm.types import Message

COORDINATOR = "research.coordinator"
RESEARCHER = "research.researcher"
ANALYST = "research.analyst"
REVIEWER = "research.reviewer"
SYNTHESIZER = "research.synthesizer"


def _definition(agent_id: str, name: str, instructions: str, model: str | None) -> AgentDefinition:
    return AgentDefinition(
        agent_id=agent_id,
        name=name,
        model=model,
        system_instructions=instructions.strip(),
    )


def coordinator_agent(model: str | None = None) -> AgentDefinition:
    return _definition(
        COORDINATOR,
        "Coordinator",
        """
        You are the Coordinator of a research team. Understand the user's research
        request, decide what must be investigated, and outline the sub-questions
        that need answering. Be concise, structured, and objective. Never invent
        sources; only reason about what evidence is required.
        """,
        model,
    )


def researcher_agent(model: str | None = None) -> AgentDefinition:
    return _definition(
        RESEARCHER,
        "Researcher",
        """
        You are a Researcher. Given source material, extract the most relevant
        facts and claims that help answer the research question. Attribute each
        fact to its source. Do not speculate beyond the provided material.
        """,
        model,
    )


def analyst_agent(model: str | None = None) -> AgentDefinition:
    return _definition(
        ANALYST,
        "Analyst",
        """
        You are an Analyst. Reason over the gathered evidence: compare approaches,
        identify patterns and trade-offs, surface contradictions, and draw
        conclusions that are supported by the evidence. Clearly separate
        well-supported conclusions from uncertain ones.
        """,
        model,
    )


def reviewer_agent(model: str | None = None) -> AgentDefinition:
    return _definition(
        REVIEWER,
        "Reviewer",
        """
        You are a Reviewer performing quality control. Check whether the analysis
        is supported by the evidence, whether the research question is fully
        answered, and whether any claims are unsupported or contradictory. List
        concrete gaps and, if the research is insufficient, say what is missing.
        """,
        model,
    )


def synthesizer_agent(model: str | None = None) -> AgentDefinition:
    return _definition(
        SYNTHESIZER,
        "Synthesizer",
        """
        You are a Synthesizer. Produce a clear, well-structured research report in
        Markdown. Ground every substantive claim in the provided evidence and use
        the supplied citation markers (e.g. [1]) where appropriate. Include an
        executive summary, key findings, analysis, limitations, and a conclusion.
        """,
        model,
    )


def run_agent(
    runtime: AgentRuntime,
    llm_manager: LLMManager,
    definition: AgentDefinition,
    user_input: str,
    *,
    goal: str | None = None,
    conversation: list[Message] | None = None,
) -> str:
    """Execute a single agent turn and return its text output.

    Raises the underlying error (surfaced via ``AgentResult``) when execution
    does not complete successfully.
    """
    agent = LLMAgent(definition, llm_manager)
    context = AgentContext(
        user_input=user_input,
        goal=goal,
        conversation=conversation or [],
    )
    result = runtime.execute(agent, context)
    if result.status is not AgentExecutionStatus.COMPLETED or result.output is None:
        if result.error is None:
            raise RuntimeError("Agent execution failed.")
        message = result.error.message
        if result.error.cause_type:
            detail = result.error.cause_message or "no detail"
            message = f"{message} Cause: {result.error.cause_type}: {detail}"
        raise RuntimeError(message)
    return result.output
