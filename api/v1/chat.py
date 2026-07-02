from fastapi import APIRouter
from sse_starlette import EventSourceResponse
from email_app.models.schemas import ChatRequest
from email_app.agent.init_agent import email_agent

router = APIRouter()

@router.post("/chat/send", tags=["对话"])
async def send_chat(request: ChatRequest):
    """发送聊天消息，使用 SSE 流式返回 Agent 响应。同时处理 HITL 中断决策。"""
    return EventSourceResponse(email_agent.generate_sse(request.thread_id, request.message or "", request.interrupt_decision))