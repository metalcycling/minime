# %% Modules

import asyncio
import os
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, Field

from database import get_database_conversation, save_database_exchange

# %% Configuration

MODEL_BASE_URL = os.environ.get(
    "MODEL_BASE_URL",
    "http://minime-model:8000/v1",
)

# %% Request models

class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    max_tokens: int = Field(default=128, ge=1, le=8192)

class ConversationMessageRequest(BaseModel):
    content: str = Field(min_length=1)
    max_tokens: int = Field(default=128, ge=1, le=8192)

# %% Conversation locks

conversation_locks: dict[str, asyncio.Lock] = {}


# %% Model client

async def generate_reply(request: ChatRequest) -> dict:
    payload = {
        "model": "minime-model",
        "messages": [message.model_dump() for message in request.messages],
        "max_tokens": request.max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    async with httpx.AsyncClient(timeout=180.0) as client:
        response = await client.post(
            f"{MODEL_BASE_URL.rstrip('/')}/chat/completions",
            json=payload,
        )
        response.raise_for_status()
        return response.json()


# %% Conversation replies

async def reply_to_database_conversation(
    conversation_id: str,
    request: ConversationMessageRequest,
) -> dict:
    try:
        conversation_id = str(UUID(conversation_id))
    except ValueError as exc:
        raise KeyError(conversation_id) from exc

    lock = conversation_locks.setdefault(
        conversation_id,
        asyncio.Lock(),
    )

    async with lock:
        stored_messages = await get_database_conversation(conversation_id)
        history = [ChatMessage(**message) for message in stored_messages]
        user_message = ChatMessage(role="user", content=request.content)

        response = await generate_reply(
            ChatRequest(
                messages=history + [user_message],
                max_tokens=request.max_tokens,
            )
        )

        try:
            message = response["choices"][0]["message"]
            if message["role"] != "assistant":
                raise ValueError("Expected an assistant response.")
            content = message["content"]
            if not isinstance(content, str):
                raise ValueError("Expected text content.")
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Invalid model response structure.") from exc

        await save_database_exchange(
            conversation_id=conversation_id,
            expected_position=len(history),
            user_content=request.content,
            assistant_content=content,
        )

        return response
