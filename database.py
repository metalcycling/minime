# %% Modules

import os
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import psycopg

# %% Database connection

@asynccontextmanager
async def database_connection():
    async with await psycopg.AsyncConnection.connect(
        host=os.environ.get("POSTGRES_HOST", "minime-database"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
    ) as connection:
        yield connection


# %% Database conversation storage

async def create_database_conversation() -> str:
    conversation_id = str(uuid4())

    async with database_connection() as connection:
        await connection.execute(
            "INSERT INTO conversations (id) VALUES (%s)",
            (conversation_id,),
        )

    return conversation_id


async def get_database_conversation(
    conversation_id: str,
) -> list[dict[str, str]]:
    try:
        parsed_id = UUID(conversation_id)
    except ValueError as exc:
        raise KeyError(conversation_id) from exc

    async with database_connection() as connection:
        cursor = await connection.execute(
            """
            SELECT messages.role, messages.content
            FROM conversations
            LEFT JOIN messages
                ON messages.conversation_id = conversations.id
            WHERE conversations.id = %s
            ORDER BY messages.position
            """,
            (parsed_id,),
        )
        rows = await cursor.fetchall()

    if not rows:
        raise KeyError(conversation_id)

    return [
        {"role": role, "content": content}
        for role, content in rows
        if role is not None
    ]


class ConversationConflictError(Exception):
    pass


async def save_database_exchange(
    conversation_id: str,
    expected_position: int,
    user_content: str,
    assistant_content: str,
) -> None:
    try:
        parsed_id = UUID(conversation_id)
    except ValueError as exc:
        raise KeyError(conversation_id) from exc

    async with database_connection() as connection:
        cursor = await connection.execute(
            "SELECT id FROM conversations WHERE id = %s FOR UPDATE",
            (parsed_id,),
        )
        if await cursor.fetchone() is None:
            raise KeyError(conversation_id)

        cursor = await connection.execute(
            """
            SELECT COALESCE(MAX(position) + 1, 0)
            FROM messages
            WHERE conversation_id = %s
            """,
            (parsed_id,),
        )
        row = await cursor.fetchone()
        next_position = row[0]

        if next_position != expected_position:
            raise ConversationConflictError(
                "Conversation changed while generating the reply."
            )

        await connection.execute(
            """
            INSERT INTO messages
                (conversation_id, position, role, content)
            VALUES
                (%s, %s, 'user', %s),
                (%s, %s, 'assistant', %s)
            """,
            (
                parsed_id,
                next_position,
                user_content,
                parsed_id,
                next_position + 1,
                assistant_content,
            ),
        )
