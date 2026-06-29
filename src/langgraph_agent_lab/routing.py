"""Routing functions for conditional edges."""

from __future__ import annotations
from .state import AgentState


def route_after_classify(state: AgentState) -> str:
    """Map classified route to the next graph node."""
    route_map = {
        "simple": "answer",
        "tool": "tool",
        "missing_info": "clarify",
        "risky": "risky_action",
        "error": "retry"
    }
    return route_map.get(state.get("route", ""), "answer")


def route_after_evaluate(state: AgentState) -> str:
    """Decide if tool result is satisfactory or needs retry."""
    eval_res = state.get("evaluation_result", "success")
    if eval_res == "needs_retry":
        return "retry"
    return "answer"


def route_after_retry(state: AgentState) -> str:
    """Decide whether to retry the tool or give up (bounded loop)."""
    attempt = state.get("attempt", 0)
    max_attempts = state.get("max_attempts", 3)
    
    if attempt < max_attempts:
        return "tool"
    return "dead_letter"


def route_after_approval(state: AgentState) -> str:
    """Route based on human approval decision."""
    approval_data = state.get("approval", {})
    is_approved = approval_data.get("approved", False)
    
    if is_approved:
        return "tool"
    return "clarify"