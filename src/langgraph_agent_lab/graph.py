"""Graph construction."""

from __future__ import annotations
from typing import Any
from .state import AgentState


def build_graph(checkpointer: Any | None = None):
    """Build and compile the LangGraph workflow."""
    # Khai báo nạp thư viện LangGraph cô lập an toàn bên trong hàm
    from langgraph.graph import StateGraph, START, END
    from .nodes import (
        intake_node, classify_node, tool_node, evaluate_node,
        answer_node, ask_clarification_node, risky_action_node,
        approval_node, retry_or_fallback_node, dead_letter_node, finalize_node
    )
    from .routing import (
        route_after_classify, route_after_evaluate,
        route_after_retry, route_after_approval
    )

    # 1. Khởi tạo đồ thị mạng lưới dựa trên AgentState
    workflow = StateGraph(AgentState)

    # 2. Thêm toàn bộ các nút xử lý chức năng
    workflow.add_node("intake", intake_node)
    workflow.add_node("classify", classify_node)
    workflow.add_node("tool", tool_node)
    workflow.add_node("evaluate", evaluate_node)
    workflow.add_node("answer", answer_node)
    workflow.add_node("clarify", ask_clarification_node)
    workflow.add_node("risky_action", risky_action_node)
    workflow.add_node("approval", approval_node)
    workflow.add_node("retry", retry_or_fallback_node)
    workflow.add_node("dead_letter", dead_letter_node)
    workflow.add_node("finalize", finalize_node)

    # 3. Kết nối các đường đi cố định (Fixed Edges)
    workflow.add_edge(START, "intake")
    workflow.add_edge("intake", "classify")
    workflow.add_edge("tool", "evaluate")
    
    # Tất cả luồng kết thúc đều gom về finalize trước khi ngắt đồ thị
    workflow.add_edge("answer", "finalize")
    workflow.add_edge("clarify", "finalize")
    workflow.add_edge("dead_letter", "finalize")
    workflow.add_edge("finalize", END)

    # 4. Cấu hình định tuyến động (Conditional Edges)
    workflow.add_conditional_edges(
        "classify",
        route_after_classify,
        {
            "answer": "answer",
            "tool": "tool",
            "clarify": "clarify",
            "risky_action": "risky_action",
            "retry": "retry"
        }
    )

    workflow.add_conditional_edges(
        "evaluate",
        route_after_evaluate,
        {
            "retry": "retry",
            "answer": "answer"
        }
    )

    # Đã dọn dẹp và gom cấu hình duy nhất cho nút retry tại đây để bẻ luồng ra finalize
    workflow.add_conditional_edges(
        "retry",
        route_after_retry,
        {
            "tool": "tool",
            "dead_letter": "finalize"
        }
    )

    workflow.add_conditional_edges(
        "approval",
        route_after_approval,
        {
            "tool": "tool",
            "clarify": "clarify"
        }
    )

    # 5. Biên dịch đồ thị đi kèm bộ lưu trữ trạng thái
    return workflow.compile(checkpointer=checkpointer)