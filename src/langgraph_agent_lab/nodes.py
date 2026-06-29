"""Node functions for the LangGraph workflow."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field
from .state import AgentState, make_event
from .llm import get_llm


def intake_node(state: AgentState) -> dict:
    """Normalize raw query. This node is provided as a working example."""
    query = state.get("query", "").strip()
    return {
        "query": query,
        "messages": [f"intake:{query[:40]}"],
        "events": [make_event("intake", "completed", "query normalized")],
    }


# Mô hình hóa Pydantic để ép kiểu Structured Output từ Gemini
class IntentSchema(BaseModel):
    route: Literal["simple", "tool", "missing_info", "risky", "error"] = Field(
        description="Phân loại yêu cầu của khách hàng viễn thông."
    )
    justification: str = Field(description="Lý do ngắn gọn cho quyết định chọn luồng.")


def classify_node(state: AgentState) -> dict:
    """Classify the query into a route using an LLM structured output."""
    llm = get_llm()
    structured_llm = llm.with_structured_output(IntentSchema)
    
    prompt = f"Hãy phân tích yêu cầu hỗ trợ viễn thông sau và phân loại chính xác luồng xử lý:\nCâu hỏi: {state.get('query')}"
    response = structured_llm.invoke(prompt)
    
    # Xác định mức độ rủi ro (high đối với risky, low cho các nhóm còn lại)
    risk_level = "high" if response.route == "risky" else "low"
    
    return {
        "route": response.route,
        "risk_level": risk_level,
        "messages": [f"classified:{response.route}"],
        "events": [make_event("classify", "completed", f"classified as {response.route}")],
    }


def tool_node(state: AgentState) -> dict:
    """Execute a mock tool call with failure simulation."""
    attempt = state.get("attempt", 0)
    current_route = state.get("route", "")
    
    # Mô phỏng lỗi tạm thời (transient failure) ở 2 bước đầu cho kịch bản error
    if current_route == "error" and attempt < 2:
        result_string = "ERROR: Kết nối đến cơ sở dữ liệu cước viễn thông bị gián đoạn."
    else:
        result_string = "SUCCESS: Tra cứu thành công. Số dư khả dụng: 150,000 VND. Trạng thái hoạt động: Bình thường."
        
    return {
        "tool_results": [result_string],
        "messages": [f"tool_executed:{result_string[:30]}"],
        "events": [make_event("tool", "completed", "mock tool call finished")],
    }


def evaluate_node(state: AgentState) -> dict:
    """Evaluate tool results to check if retry is needed."""
    tool_results = state.get("tool_results", [])
    latest_result = tool_results[-1] if tool_results else ""
    
    # Sử dụng heuristic kiểm tra chuỗi để tối ưu hóa latency cho vòng lặp
    if "ERROR" in latest_result:
        eval_res = "needs_retry"
    else:
        eval_res = "success"
        
    return {
        "evaluation_result": eval_res,
        "messages": [f"evaluated:{eval_res}"],
        "events": [make_event("evaluate", "completed", f"result status: {eval_res}")],
    }


def answer_node(state: AgentState) -> dict:
    """Generate a final response grounded in text context."""
    llm = get_llm()
    tool_results = state.get("tool_results", [])
    context = "\n".join(tool_results)
    
    prompt = f"""Bạn là tổng đài viên viễn thông. Hãy trả lời câu hỏi gốc dựa trên ngữ cảnh công cụ hỗ trợ:
Câu hỏi gốc: {state.get('query')}
Dữ liệu công cụ trích xuất: {context}
Kết quả phê duyệt từ quản lý (nếu có): {state.get('approval')}

Hãy viết một phản hồi lịch sự, chính xác bằng tiếng Việt."""
    
    response = llm.invoke(prompt)
    return {
        "final_answer": response.content,
        "messages": [f"answered:{response.content[:40]}"],
        "events": [make_event("answer", "completed", "grounded response generated")],
    }


def ask_clarification_node(state: AgentState) -> dict:
    """Generate a specific clarification question based on vague query."""
    llm = get_llm()
    prompt = f"Yêu cầu viễn thông sau bị thiếu thông tin hoặc quá mơ hồ: '{state.get('query')}'. Hãy tạo một câu hỏi làm rõ (clarification question) thật ngắn gọn, lịch sự bằng tiếng Việt."
    response = llm.invoke(prompt)
    
    return {
        "pending_question": response.content,
        "final_answer": response.content,
        "messages": [f"clarification_asked:{response.content[:40]}"],
        "events": [make_event("clarify", "completed", "clarification question sent to customer")],
    }


def risky_action_node(state: AgentState) -> dict:
    """Prepare a risky action for human approval."""
    action_desc = f"Yêu cầu can thiệp hệ thống lõi/thay đổi thông tin nhạy cảm cho truy vấn: '{state.get('query')}'."
    return {
        "proposed_action": action_desc,
        "messages": [f"risky_action_prepared"],
        "events": [make_event("risky_action", "completed", "action staged for manager review")],
    }


def approval_node(state: AgentState) -> dict:
    """Human-in-the-loop approval step with mock default."""
    import os
    # Hỗ trợ ngắt đồ thị thật nếu có cờ LANGGRAPH_INTERRUPT
    if os.getenv("LANGGRAPH_INTERRUPT") == "true":
        from langgraph.types import interrupt
        decision = interrupt({"proposed_action": state.get("proposed_action")})
        approval_dict = {"approved": decision.get("approved", False), "reviewer": "human-admin", "comment": decision.get("comment", "")}
    else:
        # Mặc định tự động duyệt (approved=True) phục vụ CI test tự động offline
        approval_dict = {"approved": True, "reviewer": "mock-reviewer", "comment": "Auto-approved by system guardrail."}
        
    return {
        "approval": approval_dict,
        "messages": [f"approval_resolved: {approval_dict['approved']}"],
        "events": [make_event("approval", "completed", f"decision: {approval_dict['approved']}")],
    }


def retry_or_fallback_node(state: AgentState) -> dict:
    """Record a retry attempt and increment counter."""
    current_attempt = state.get("attempt", 0)
    next_attempt = current_attempt + 1
    err_msg = f"Transient error detected at attempt {next_attempt}. Initiating retry loop."
    
    return {
        "attempt": next_attempt,
        "errors": [err_msg],
        "messages": [f"retry_triggered_attempt_{next_attempt}"],
        "events": [make_event("retry", "completed", f"attempt counter advanced to {next_attempt}")],
    }


def dead_letter_node(state: AgentState) -> dict:
    """Handle unresolvable failures after max retries exceeded."""
    fallback_ans = "Hệ thống tổng đài tự động hiện tại đang gặp sự cố kết nối kỹ thuật diện rộng. Yêu cầu can thiệp can can của bạn đã được chuyển thẳng tới đội ngũ kỹ thuật viên con người xử lý ưu tiên."
    return {
        "final_answer": fallback_ans,
        "messages": [f"dead_letter_escalated"],
        "events": [make_event("dead_letter", "completed", "max retries exceeded, escalated to dead letter queue")],
    }


def finalize_node(state: AgentState) -> dict:
    """Emit a final audit event before ending the graph execution."""
    return {
        "events": [make_event("finalize", "completed", "workflow finished")],
    }