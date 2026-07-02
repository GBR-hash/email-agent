from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query
from email_app.agent.init_agent import email_agent
from email_app.common.logger import logger
from email_app.models.session import (
    SessionCreate,
    SessionResponse,
    get_sessions,
    create_session,
    delete_session
)

router = APIRouter()


@router.delete("/chat/messages")
async def clear_chat_messages(thread_id: str):
    """清空历史消息/会话"""
    logger.info(f"清空历史消息，thread_id: {thread_id}")
    await email_agent.checkpointer.delete_thread(thread_id)
    return {"success": True}


@router.post("/sessions", response_model=SessionResponse, tags=["会话"])
async def create_new_session(session: SessionCreate):
    """创建新会话"""
    return await create_session(session)


@router.get("/sessions", response_model=List[SessionResponse], tags=["会话"])
async def list_sessions(
        user_id: Optional[str] = Query(None, description="用户ID"),
        biz_type: Optional[str] = Query(None, description="业务类型")
):
    """查询会话列表，支持按 user_id 和 biz_type 过滤"""
    return await get_sessions(user_id=user_id, biz_type=biz_type)


@router.delete("/sessions/{thread_id}", tags=["会话"])
async def remove_session(thread_id: str):
    """删除会话及其checkpoint"""
    deleted = await delete_session(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    await email_agent.clear_messages(thread_id)
    return {"message": "Session deleted successfully"}


@router.get("/sessions/{thread_id}/messages", tags=["会话"])
async def get_session_messages(thread_id: str):
    """获取会话的历史消息"""
    try:
        result = await email_agent.get_messages(thread_id)
        return result
    except Exception as e:
        return {"messages": [], "error": str(e)}


@router.get("/chat/messages")
async def get_chat_messages(thread_id: str):
    """获取历史消息"""
    messages = await email_agent.get_messages(thread_id)
    return messages
