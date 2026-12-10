# %% Modules

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from utils import ChatRequest, create_conversation, generate_reply, get_conversation
from utils import ConversationMessageRequest, reply_to_conversation

# %% API instantiation

app = FastAPI()

# %% Routes

@app.get("/", response_class=PlainTextResponse)
def hello() -> str:
    return "hello-world"


@app.post("/conversations", status_code=201)
def new_conversation() -> dict[str, str]:
    return {"conversation_id": create_conversation()}


@app.get("/conversations/{conversation_id}")
def read_conversation(conversation_id: str) -> dict:
    try:
        messages = get_conversation(conversation_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        ) from exc

    return {
        "conversation_id": conversation_id,
        "messages": [message.model_dump() for message in messages],
    }


@app.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    request: ConversationMessageRequest,
) -> dict:
    try:
        return await reply_to_conversation(conversation_id, request)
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
