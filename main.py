# %% Modules

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from database import (
    ConversationConflictError,
    create_database_conversation,
    get_database_conversation,
)
from utils import (
    ChatRequest,
    ConversationMessageRequest,
    generate_reply,
    reply_to_database_conversation,
)

# %% API instantiation

app = FastAPI()

# %% Routes

@app.get("/", response_class=PlainTextResponse)
def hello() -> str:
    return "hello-world"


@app.post("/conversations", status_code=201)
async def new_conversation() -> dict[str, str]:
    return {"conversation_id": await create_database_conversation()}


@app.get("/conversations/{conversation_id}")
async def read_conversation(conversation_id: str) -> dict:
    try:
        messages = await get_database_conversation(conversation_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        ) from exc

    return {
        "conversation_id": conversation_id,
        "messages": messages,
    }


@app.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    request: ConversationMessageRequest,
) -> dict:
    try:
        return await reply_to_database_conversation(conversation_id, request)
    except ConversationConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail="Conversation changed while generating the reply. Please retry.",
        ) from exc
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        ) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail="The model server timed out.",
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"The model server returned HTTP {exc.response.status_code}.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not communicate with the model server.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="The model server returned an invalid response.",
        ) from exc


@app.post("/chat")
async def chat(request: ChatRequest) -> dict:
    try:
        return await generate_reply(request)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail="The model server timed out.",
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"The model server returned HTTP {exc.response.status_code}.",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail="Could not communicate with the model server.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="The model server returned invalid JSON.",
        ) from exc

# %% End of file
