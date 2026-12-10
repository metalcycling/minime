# %% Modules

import asyncio
import os
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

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

# %% Conversation storage

conversations: dict[str, list[ChatMessage]] = {}
conversation_locks: dict[str, asyncio.Lock] = {}


def create_conversation() -> str:
    conversation_id = str(uuid4())
    conversations[conversation_id] = []
    conversation_locks[conversation_id] = asyncio.Lock()
    return conversation_id


def get_conversation(conversation_id: str) -> list[ChatMessage]:
    return [
        message.model_copy()
        for message in conversations[conversation_id]
    ]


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

async def reply_to_conversation(
    conversation_id: str,
    request: ConversationMessageRequest,
) -> dict:
    async with conversation_locks[conversation_id]:
        history = get_conversation(conversation_id)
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

        assistant_message = ChatMessage(role="assistant", content=content)
        conversations[conversation_id].extend(
            [user_message, assistant_message]
        )
        return response
