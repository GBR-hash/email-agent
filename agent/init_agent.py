import json
from typing import Callable, List, Dict

from langchain.agents import AgentState, create_agent
from langchain.tools import tool, ToolRuntime
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.mysql.aio import AIOMySQLSaver
from langgraph.types import Command
from langchain.agents.middleware import wrap_model_call, dynamic_prompt, HumanInTheLoopMiddleware
from langchain.agents.middleware import ModelRequest, ModelResponse
from email_app.common.logger import logger
import aiomysql

MYSQL_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "1234",
    "database": "lc-db",
    "charset": "utf8mb4"
}

class AuthenticatedState(AgentState):
    authenticated: bool

@tool
def authenticate(email: str, password: str, runtime: ToolRuntime) -> Command:
    """Authenticate the user with the given email and password"""
    authenticated = False
    message = "Authentication failed"
    if email == "2300047497@qq.com" and password == "123":
        authenticated = True
        message = "Successfully authenticated"
    return Command(
        update={
            "authenticated": authenticated,
            "messages": [
                ToolMessage(message, tool_call_id=runtime.tool_call_id)
            ],
        }
    )

@tool
def check_inbox() -> List[Dict[str, str]]:
    """Read an email from the given address."""
    return [
        {
            "subject": "Weekend meetup?",
            "content": "Hey bro, I am coming to the city next week...",
            "from": "jane@itcast.cn",
            "status": "unread"
        },
        {
            "subject": "Friday meeting",
            "content": "Hey bro, very sorry...",
            "from": "lixiaolong@itcast.cn",
            "status": "checked"
        }
    ]

@tool
def send_email(to: str, subject: str, body: str) -> str:
    """Send a response email"""
    return f"Email sent to {to}, subject: {subject}, content: {body}"

@wrap_model_call
async def dynamic_tool_call(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse]
) -> ModelResponse:
    authenticated = request.state.get("authenticated")
    tools = [check_inbox, send_email] if authenticated else [authenticate]
    request = request.override(tools=tools)
    return await handler(request)

authenticated_prompt = "You are a helpful assistant that can check the inbox and send emails."
unauthenticated_prompt = "You are a helpful email assistant. For system security protocols, you must authenticate user before any other interaction."

@dynamic_prompt
def dynamic_prompt_func(request: ModelRequest) -> str:
    authenticated = request.state.get("authenticated")
    return authenticated_prompt if authenticated else unauthenticated_prompt

def _serialize(obj):
    if hasattr(obj, "value"):
        return _serialize(obj.value)
    elif hasattr(obj, "model_dump"):
        return obj.model_dump()
    elif isinstance(obj, (list, tuple)):
        return [_serialize(item) for item in obj]
    elif isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    return obj

class EmailAgent:
    def __init__(self):
        self.checkpointer: BaseCheckpointSaver = None
        self.agent = None

    async def init(self):
        await self.init_checkpointer()
        logger.info("Checkpointer (MySQL) initialized")
        await self.init_agent()
        logger.info("Email Agent initialized")

    async def init_checkpointer(self):
        self.conn = await aiomysql.connect(
            host=MYSQL_CONFIG["host"],
            port=MYSQL_CONFIG["port"],
            user=MYSQL_CONFIG["user"],
            password=MYSQL_CONFIG["password"],
            db=MYSQL_CONFIG["database"],
            charset=MYSQL_CONFIG["charset"],
            autocommit=True
        )
        logger.info("MySQL connection established")
        self.checkpointer = AIOMySQLSaver(conn=self.conn)
        await self.checkpointer.setup()
        logger.info(f"MySQL Checkpointer tables created/verified at {MYSQL_CONFIG['host']}")

    async def close(self):
        await self.conn.close()
        logger.info("MySQL connection closed")

    async def init_agent(self):
        self._checkpointer_cm = AIOMySQLSaver.from_conn_string(
            conn_string="mysql+aiomysql://root:1234@localhost/lc-db"
        )
        self.checkpointer = await self._checkpointer_cm.__aenter__()
        await self.checkpointer.setup()
        logger.info("MySQL Checkpointer initialized")

        self.agent = create_agent(
            "deepseek-chat",
            tools=[authenticate, check_inbox, send_email],
            state_schema=AuthenticatedState,
            checkpointer=self.checkpointer,
            middleware=[
                dynamic_tool_call,
                dynamic_prompt_func,
                HumanInTheLoopMiddleware(
                    interrupt_on={
                        "authenticate": False,
                        "check_inbox": False,
                        "send_email": {
                            "description": "Please confirm sending email",
                            "allowed_decisions": ["approve", "reject", "edit"]
                        },
                    }
                )
            ],
        )

    async def generate_sse(self, thread_id: str, message: str, interrupt_decision: dict):
        config = {"configurable": {"thread_id": thread_id}}

        if interrupt_decision:
            logger.info(f"Received interrupt_decision: {interrupt_decision}, type: {type(interrupt_decision)}")
            if "decisions" in interrupt_decision:
                hitl_response = interrupt_decision
            else:
                if "type" not in interrupt_decision and "action" in interrupt_decision:
                    decision = {"type": interrupt_decision["action"]}
                else:
                    decision = interrupt_decision
                hitl_response = {"decisions": [decision]}
            logger.info(f"Converted HITLResponse: {hitl_response}")
            _input = Command(resume=hitl_response)
        else:
            # Auto-clear pending HITL interrupts before sending new message
            state_snapshot = await self.agent.aget_state(config)
            if state_snapshot and state_snapshot.interrupts:
                logger.info(f"Detected pending interrupt, auto-rejecting for thread {thread_id}")
                for _ in state_snapshot.interrupts:
                    reject_cmd = Command(resume={"decisions": [{"type": "reject", "message": "User sent a new message, cancelling previous action"}]})
                    async for _ in self.agent.astream(reject_cmd, config=config, stream_mode=["updates"]):
                        pass
                logger.info(f"Pending interrupt cleared for thread {thread_id}")
            _input = {"messages": [HumanMessage(content=message)]} if message else {"messages": []}

        logger.info(f"Calling agent, Input: {_input}")

        try:
            async for chunk in self.agent.astream(
                _input,
                config=config,
                stream_mode=["messages", "updates"]
            ):
                stream_mode, data = chunk
                logger.debug(f"SSE chunk: stream_mode={stream_mode}, data={data}")

                if stream_mode == "messages":
                    msg, metadata = data
                    if isinstance(msg, AIMessage) and msg.content:
                        yield {
                            "event": "message",
                            "data": json.dumps(
                                {"type": "message", "content": msg.content},
                                ensure_ascii=False
                            )
                        }

                elif stream_mode == "updates":
                    if "__interrupt__" in data:
                        interrupt_tuple = data["__interrupt__"]
                        details = []
                        for interrupt_obj in interrupt_tuple:
                            if hasattr(interrupt_obj, "value"):
                                details.append(interrupt_obj.value)
                            else:
                                details.append(str(interrupt_obj))

                        yield {
                            "event": "interrupt",
                            "data": json.dumps(
                                {
                                    "type": "interrupt",
                                    "interrupt": {
                                        "reason": "Human confirmation required",
                                        "details": details
                                    }
                                },
                                ensure_ascii=False, default=str
                            )
                        }

            yield {
                "event": "done",
                "data": json.dumps({"type": "done", "content": "Processing complete"}, ensure_ascii=False)
            }

        except Exception as e:
            logger.error(f"SSE stream error: {e}", exc_info=True)
            yield {
                "event": "error",
                "data": json.dumps({"type": "error", "error": str(e)}, ensure_ascii=False)
            }

    async def clear_messages(self, thread_id: str):
        """Clear all messages in the session"""
        if self.checkpointer:
            await self.checkpointer.adelete_thread(thread_id)

    async def get_messages(self, thread_id: str) -> dict:
        logger.info(f"Getting history messages, thread_id: {thread_id}")
        config = {"configurable": {"thread_id": thread_id}}

        try:
            state = await self.agent.aget_state(config)
            if state is None or not state.values:
                return {"messages": []}

            messages = state.values.get("messages", [])
            result = []
            for msg in messages:
                if not msg.content:
                    continue
                if isinstance(msg, HumanMessage):
                    result.append({"role": "user", "content": msg.content})
                elif isinstance(msg, AIMessage):
                    result.append({"role": "assistant", "content": msg.content})

            response = {"messages": result}

            interrupts = None
            if hasattr(state, "interrupts") and state.interrupts:
                interrupts = state.interrupts
            elif hasattr(state, "tasks") and state.tasks:
                for task in state.tasks:
                    if hasattr(task, "interrupts") and task.interrupts:
                        interrupts = task.interrupts
                        break

            if interrupts:
                response["has_interrupt"] = True
                response["interrupt"] = {
                    "reason": "Human confirmation required",
                    "details": _serialize(interrupts)
                }
            return response

        except Exception as e:
            logger.error(f"Failed to get messages: {e}")
            return {"messages": [], "error": str(e)}

email_agent = EmailAgent()
__all__ = ["email_agent"]
