"""
Conversation API endpoints.
"""

import asyncio
import json
import logging
import time
from typing import List, Optional
from fastapi import APIRouter, Response, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from backend.models.common import ErrorResponse
from backend.models.conversation import (
    Conversation,
    ConversationResponse,
    ConversationCreateRequest,
    ConversationUpdateRequest,
    ConversationWithDetails,
    side_chat_fields,
)
from backend.models.conversation_file import ConversationFile
from backend.models.message import ConversationSummary, MessageResponse
from backend.services import answer_runs, chat_search, conversation_file, side_chats
from backend.services.hidden_content import family_mode
from backend.services.message_versions import NO_VERSIONS, versions_for_client
from backend.services.speech import runs as speech_runs
from backend.services.story import runs as story_runs
from backend.catalog.service import (
    CatalogError,
    check_model_choice,
    check_persona_choice,
)
from backend.catalog.resolver import resolve_auxiliary_model
from backend.database import db
from backend.database.db import UNSET
from backend.security.auth import get_current_user, verify_conversation_ownership
from backend.security.guest_limits import guest_limit, guest_write
from backend.security.logging import crud_logger
from backend.utils.hash import generate_hash, generate_sha256_hash
from backend.services.llm import generate_conversation_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Conversation"])

# The most messages one request for a conversation's messages returns
MESSAGES_PAGE_LIMIT = 50


def _check_catalog_choice(
    current_user: dict, model_id: Optional[int], persona_id: Optional[int]
) -> None:
    """
    Reject a model or persona the user can't use for a conversation.

    :raises HTTPException: 400 if the model or persona does not exist, 403 if it is
        disabled or not available to the user (e.g. a guest and a non-guest model).
    """
    try:
        check_model_choice(current_user, model_id)
        check_persona_choice(current_user, persona_id)
    except CatalogError as e:
        logger.warning(
            f"Rejected catalog choice for user {current_user['user_id']}: {e}"
        )
        raise HTTPException(status_code=e.status_code, detail=str(e))


@router.get(
    "/conversations",
    response_model=List[ConversationResponse],
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No conversations found"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Internal server error",
        },
    },
)
async def get_conversations(
    response: Response, current_user: dict = Depends(get_current_user)
):
    """
    Retrieve a list of conversations for the authenticated user. Only authenticated
    users who are not guests will have server-side conversations accessible. The
    conversations are fetched, ordered by the updated timestamp, and corresponding
    details such as participants and messages are processed before constructing
    a response.

    :param response: FastAPI Response object used to set custom HTTP response statuses.
    :type response: Response
    :param current_user: Information about the currently authenticated user, retrieved
        using Depends on get_current_user. Contains keys like `user_id` and
        `is_guest`.
    :type current_user: dict
    :return: A list of `ConversationResponse` objects representing the user's conversations,
        or an empty list if no conversations are found. In case of an error, an
        instance of `ErrorResponse` with the error details.
    :rtype: List[ConversationResponse] or ErrorResponse
    """
    user_id = current_user["user_id"]
    logger.debug(f"Get conversations called for user_id: {user_id}")

    # Guest users don't have server-side conversations
    if current_user.get("is_guest"):
        logger.debug("Guest user - returning empty conversations")
        response.status_code = status.HTTP_204_NO_CONTENT
        return []

    try:
        # Fetch conversations for the current user
        conversations = db.get_conversations_by_user(user_id)

        if not conversations:
            logger.debug(f"No conversations found for user_id: {user_id}")
            response.status_code = status.HTTP_204_NO_CONTENT
            return []

        logger.debug(f"Found {len(conversations)} conversations for user_id: {user_id}")

        conversation_responses = []
        for conv in conversations:
            conversation_id = conv["id"]
            # Fetch messages for each conversation to calculate hash
            messages = db.get_messages_by_conversation(conversation_id, limit=1000)
            message_contents = [{"content": m["content"]} for m in messages]
            hashsum = generate_hash(message_contents)

            # Parse participants (stored as JSON string)
            participants = (
                json.loads(conv["participants"]) if conv["participants"] else []
            )

            conversation_responses.append(
                ConversationResponse(
                    id=conversation_id,
                    userId=conv["userId"],
                    name=conv["name"],
                    participants=participants,
                    createdAt=conv["createdAt"],
                    updatedAt=conv["updatedAt"],
                    lastMessageAt=conv.get("lastMessageAt"),
                    hashsum=hashsum,
                    version=conv["version"] or 1,
                    lastModified=conv["lastModified"] or int(time.time()),
                    modelId=conv.get("model_id"),
                    personaId=conv.get("persona_id"),
                    personaValues=conv.get("persona_values"),
                    hidden=bool(conv.get("hidden")),
                    hiddenBy=conv.get("hidden_by"),
                    **side_chat_fields(conv),
                )
            )

        logger.info(
            f"Returning {len(conversation_responses)} conversations for user_id: {user_id}"
        )
        return conversation_responses

    except Exception as e:
        logger.error(
            f"Error fetching conversations for user_id {user_id}: {str(e)}",
            exc_info=True,
        )
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        return ErrorResponse(error="Could not load the conversations")


class ChatSearchHit(BaseModel):
    """
    A message that matches a search. If it isn't shown now (docs/answer_versions.md), version is the
    one it is in or behind, and position the version of the message itself to show for it, if that is
    another one (POST /api/message/alternatives/show).
    """

    messageId: int
    role: str
    snippet: str
    version: Optional[int] = None
    position: Optional[int] = None


class ChatSearchConversation(BaseModel):
    """A chat with messages that match a search, its newest matches first."""

    id: str
    name: str
    matches: int
    hits: List[ChatSearchHit]


class ChatSearchResponse(BaseModel):
    conversations: List[ChatSearchConversation]
    more: bool


# No "async": the search may take seconds, so it runs in a thread and holds up nothing else
@router.get("/conversations/search", response_model=ChatSearchResponse)
def search_conversations(
    q: str = Query(max_length=chat_search.QUERY_MAX_CHARS),
    conversation: Optional[str] = Query(None),
    hide: bool = Depends(family_mode),
    current_user: dict = Depends(get_current_user),
):
    """
    Search the messages of the user's chats, for the sidebar's search (docs/chat_search.md).

    :param q: The words a message must contain, all of them; text in quotes as it is.
    :param conversation: Only this chat, with all its matches.
    :raises HTTPException: 403 for guests, whose chats only their browser has; 503 if the
        search takes too long.
    """
    if current_user.get("is_guest"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guests' chats are searched in the browser",
        )
    try:
        return chat_search.search(
            current_user["user_id"], q, conversation_id=conversation, family_mode=hide
        )
    except chat_search.SearchTooSlow:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The search took too long. Add a longer word to it.",
        )


@router.get(
    "/conversation/{conversation_id}",
    response_model=ConversationWithDetails,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Conversation not found",
        },
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Access denied",
        },
    },
)
async def get_conversation(
    conversation_id: str,
    response: Response,
    current_user: dict = Depends(get_current_user),
):
    """
    Fetches the details of a specific conversation for the authenticated user.

    The function retrieves a conversation using the provided conversation ID, ensuring
    that it belongs to the current authenticated user. It fetches associated attributes of
    the conversation, such as the participant details, creation and last modification
    timestamps, the number of messages, and optionally computes a SHA-256 hash of the
    content of messages in the conversation. The function responds with the full
    conversation details if successful.

    :param conversation_id: The unique identifier of the conversation to fetch.
    :type conversation_id: str
    :param response: An instance to manipulate the HTTP response properties such as the status code.
    :type response: Response
    :param current_user: The dictionary containing the current authenticated user's information,
        retrieved through dependency injection.
    :type current_user: dict
    :return: A detailed representation of the requested conversation, including metadata
        such as message count and sync hash, if the conversation exists and belongs to the
        current user.
    :rtype: ConversationWithDetails

    :raises status.HTTP_404_NOT_FOUND: If the conversation is not found or does not belong
        to the authenticated user.
    :raises status.HTTP_403_FORBIDDEN: If the user is unauthorized to access the resource.
    :raises status.HTTP_500_INTERNAL_SERVER_ERROR: If unexpected errors occur during database
        operations or processing.
    """
    user_id = current_user["user_id"]
    logger.debug(f"Get conversation {conversation_id} for user_id: {user_id}")

    try:
        # Fetch conversation details
        conv = db.get_conversation_by_id(conversation_id, user_id)

        if not conv:
            # Also for conversations of other users, so their IDs aren't confirmed
            logger.debug(
                f"Conversation {conversation_id} not found for user_id: {user_id}"
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
            )

        # Get message count
        message_count = db.get_message_count(conversation_id)

        # Get all messages to compute hash
        messages = db.get_messages_by_conversation(conversation_id, limit=1000)

        # Compute SHA-256 hash of conversation content
        content_str = "".join(
            [msg["content"] for msg in messages if msg.get("content")]
        )
        sync_hash = generate_sha256_hash(content_str) if content_str else None

        logger.debug(
            f"Returning conversation {conversation_id} with {message_count} messages"
        )

        # Return conversation with details (participants as the stored JSON string,
        # like the Conversation model of the create endpoint)
        return ConversationWithDetails(
            id=conv["id"],
            userId=conv["userId"],
            name=conv["name"],
            participants=conv["participants"],
            createdAt=conv["createdAt"],
            updatedAt=conv["updatedAt"],
            lastMessageAt=conv.get("lastMessageAt"),
            lastModified=conv["updatedAt"],
            messageCount=message_count,
            syncHash=sync_hash,
            modelId=conv.get("model_id"),
            personaId=conv.get("persona_id"),
            personaValues=conv.get("persona_values"),
            hidden=bool(conv.get("hidden")),
            hiddenBy=conv.get("hidden_by"),
            **side_chat_fields(conv),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error fetching conversation {conversation_id}: {str(e)}", exc_info=True
        )
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        return ErrorResponse(error="Could not load the conversation")


@router.post(
    "/conversation/create",
    response_model=Conversation,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(guest_write)],
)
async def create_conversation(
    req: ConversationCreateRequest, current_user: dict = Depends(get_current_user)
):
    """
    Creates a new conversation and saves it into the database. The user must be authenticated
    to create a new conversation. The conversation will include the specified participants and
    other provided details. The function generates a unique conversation ID, saves the conversation
    into the database, and then retrieves and returns the saved conversation details.

    :param req: An object containing details required to create a conversation, including
        name and participants, and optionally the catalog model, persona and persona values.
    :type req: ConversationCreateRequest
    :param current_user: A dictionary holding authentication details of the current user,
        injected via dependency.
    :type current_user: dict
    :return: The newly created conversation.
    :rtype: Conversation
    """
    user_id = current_user["user_id"]
    logger.debug(
        f"Creating conversation for user_id: {user_id}, name: {req.name[:100]}, "
        f"model: {req.modelId}, persona: {req.personaId}"
    )

    participants_json = json.dumps(req.participants)
    new_id = generate_conversation_id()  # Generate UUID

    if req.parentId is not None:
        return _create_side_chat(req, new_id, participants_json, current_user)

    _check_catalog_choice(current_user, req.modelId, req.personaId)

    new_conv = db.create_conversation(
        conversation_id=new_id,
        user_id=user_id,
        name=req.name,
        participants=participants_json,
        model_id=req.modelId,
        persona_id=req.personaId,
        persona_values=req.personaValues,
        hidden=req.hidden,
    )

    crud_logger.info(
        f"Conversation created - id: {new_id}, user_id: {user_id}, name: {req.name[:100]}, "
        f"model_id: {req.modelId}, persona_id: {req.personaId}"
    )

    return Conversation.from_row(new_conv)


def _create_side_chat(
    req: ConversationCreateRequest,
    new_id: str,
    participants_json: str,
    current_user: dict,
) -> Conversation:
    """
    A side chat (docs/side_chats.md) of the user's conversation req.parentId, forked from its message
    req.forkMessageId. It takes the conversation's agent and model, unless the request picks others
    (modelId, personaId sent), its own system prompt (with the same agent) and its hidden mark.

    :raises HTTPException: 404 if the conversation isn't the user's, 400 if it is a side chat itself
        or the message isn't one of its messages; as _check_catalog_choice() for a model or agent picked.
    """
    user_id = current_user["user_id"]
    parent = db.get_conversation_by_id(req.parentId, user_id)
    if not parent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    if parent.get("side_chat") and parent.get("parent_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A side chat has no side chats of its own",
        )
    if (
        req.forkMessageId is None
        or db.get_message_by_id(req.forkMessageId, req.parentId) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The message to fork from isn't in the conversation",
        )
    # The parent's agent and model, unless the side chat's composer picked others
    picked = req.model_fields_set
    model_id = req.modelId if "modelId" in picked else parent.get("model_id")
    persona_id, persona_values = (
        (req.personaId, req.personaValues)
        if "personaId" in picked
        else (parent.get("persona_id"), parent.get("persona_values"))
    )
    if "modelId" in picked or "personaId" in picked:
        _check_catalog_choice(
            current_user,
            model_id if "modelId" in picked else None,
            persona_id if "personaId" in picked else None,
        )
    same_agent = persona_id == parent.get("persona_id")
    new_conv = db.create_conversation(
        conversation_id=new_id,
        user_id=user_id,
        name=req.name,
        participants=participants_json,
        model_id=model_id,
        persona_id=persona_id,
        persona_values=persona_values,
        hidden=bool(parent.get("hidden")),
        hidden_by=parent.get("hidden_by"),
        # The parent's own system prompt (manual editing) goes with its agent
        system_prompt=parent.get("system_prompt") if same_agent else None,
        parent_id=req.parentId,
        fork_message_id=req.forkMessageId,
        side_chat=True,
    )
    crud_logger.info(
        f"Side chat created - id: {new_id}, user_id: {user_id}, of {req.parentId} "
        f"at message {req.forkMessageId}"
    )
    return Conversation.from_row(new_conv)


@router.post(
    "/conversation/{conversation_id}/promote",
    response_model=Conversation,
    dependencies=[Depends(guest_write)],
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Conversation not found",
        }
    },
)
async def promote_side_chat(
    conversation_id: str, current_user: dict = Depends(get_current_user)
):
    """
    Make a side chat a conversation of its own (docs/side_chats.md): the messages of its
    conversation up to the one it was forked from are copied into it, with their files, and it
    no longer is a side chat. A conversation that isn't a side chat is returned as it is.

    :return: The conversation.
    :raises HTTPException: 404 if the conversation does not exist for the user.
    """
    user_id = current_user["user_id"]
    if not db.get_conversation_by_id(conversation_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    row = await asyncio.to_thread(side_chats.promote, conversation_id, user_id)
    crud_logger.info(
        f"Side chat {conversation_id} made a conversation by user {user_id}"
    )
    return Conversation.from_row(row)


@router.get(
    "/conversation/{conversation_id}/export",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Conversation not found",
        }
    },
)
async def export_conversation(
    conversation_id: str, current_user: dict = Depends(get_current_user)
):
    """
    Exports a conversation with all its messages as a conversation file
    (docs/conversation_file.md). Uploaded files are referenced, not included.

    :param conversation_id: The conversation to export.
    :type conversation_id: str
    :param current_user: The authenticated user, who must own the conversation.
    :type current_user: dict
    :return: The conversation file (JSON, offered as a download).
    :rtype: JSONResponse
    :raises HTTPException: 404 if the conversation does not exist for the user.
    """
    user_id = current_user["user_id"]
    conv = db.get_conversation_by_id(conversation_id, user_id)
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )

    messages = db.get_messages_by_conversation(conversation_id, limit=None)
    alternatives = db.get_conversation_alternatives(conversation_id)
    parked = db.get_parked_messages(conversation_id)
    fork = db.get_fork(conversation_id)
    if fork:
        # A side chat: with its conversation's messages up to the one it was forked from (docs/side_chats.md)
        before = db.get_fork_with_versions(fork)
        messages = [message for message, _ in before] + messages
        alternatives.update({message["id"]: others for message, others in before})
    content = conversation_file.export_conversation(
        conv, messages, alternatives, parked
    )
    crud_logger.info(
        f"Conversation {conversation_id} exported by user {user_id} ({len(messages)} messages)"
    )
    headers = {"Content-Disposition": 'attachment; filename="conversation.json"'}
    return JSONResponse(content=jsonable_encoder(content), headers=headers)


@router.get(
    "/conversation/{conversation_id}/summary",
    response_model=Optional[ConversationSummary],
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Conversation not found",
        }
    },
)
async def get_conversation_summary(
    conversation_id: str, current_user: dict = Depends(get_current_user)
):
    """
    Returns the summary the model gets instead of the conversation's oldest messages
    (backend/services/conversation_summary.py), or null if it has none.

    :param conversation_id: The conversation.
    :type conversation_id: str
    :param current_user: The authenticated user, who must own the conversation.
    :type current_user: dict
    :return: The summary, or None.
    :rtype: Optional[ConversationSummary]
    :raises HTTPException: 404 if the conversation does not exist for the user.
    """
    if not db.get_conversation_by_id(conversation_id, current_user["user_id"]):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found"
        )
    row = db.get_conversation_summary(conversation_id)
    return ConversationSummary.from_row(row) if row else None


@router.post(
    "/conversation/import",
    response_model=Conversation,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "model": ErrorResponse,
            "description": "The file can't be imported",
        },
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Guests can't import",
        },
    },
)
async def import_conversation(
    file: ConversationFile, current_user: dict = Depends(get_current_user)
):
    """
    Imports a conversation file (docs/conversation_file.md) as a new conversation
    of the user. The messages keep their times; the conversation has no model or
    agent, so the user's default model answers when it goes on.

    :param file: The conversation file.
    :type file: ConversationFile
    :param current_user: The authenticated user; guests can't import, as their
        conversations are not kept.
    :type current_user: dict
    :return: The new conversation.
    :rtype: Conversation
    :raises HTTPException: 403 for guests, 400 if a message can't be imported.
    """
    if current_user.get("is_guest"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Log in to import conversations",
        )

    user_id = current_user["user_id"]
    try:
        new_conv = conversation_file.import_conversation(file, user_id)
    except conversation_file.ConversationFileError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    crud_logger.info(
        f"Conversation imported - id: {new_conv['id']}, user_id: {user_id}, "
        f"messages: {len(file.messages)}"
    )
    return Conversation.from_row(new_conv)


class GenerateTitleRequest(BaseModel):
    """Request body for title generation."""

    firstMessage: str


@router.post(
    "/conversation/{conversation_id}/generate-title",
    response_model=Conversation,
    dependencies=[Depends(guest_limit("titles"))],
)
async def generate_title(
    conversation_id: str,
    req: GenerateTitleRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Generate an AI title for a conversation based on the first message.
    This endpoint is designed to be called asynchronously after conversation creation.

    :param conversation_id: The conversation to update with the generated title.
    :param req: Request containing the first message for title generation.
    :param current_user: The authenticated user.
    :return: The updated conversation with the new title.
    """
    user_id = current_user["user_id"]
    logger.debug(f"Generating title for conversation {conversation_id}")

    # Verify conversation exists and belongs to user
    existing = db.get_conversation_by_id(conversation_id, user_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Conversation not found")

    try:
        from backend.services.title_generator import generate_conversation_title

        new_title = await generate_conversation_title(
            first_message=req.firstMessage,
            fallback_title=existing["name"],
            config=resolve_auxiliary_model(),
        )
        logger.info(
            f"Generated AI title for conversation {conversation_id}: {new_title}"
        )
    except Exception as e:
        logger.error(f"Failed to generate title: {e}")
        # Return existing conversation without changes
        return Conversation.from_row(existing)

    # Update conversation with new title
    updated_conv = db.update_conversation(
        conversation_id=conversation_id, user_id=user_id, name=new_title
    )

    crud_logger.info(f"Conversation {conversation_id} title updated to '{new_title}'")
    return Conversation.from_row(updated_conv)


@router.patch(
    "/conversation/{conversation_id}",
    response_model=Conversation,
    dependencies=[Depends(guest_write)],
)
async def update_conversation(
    conversation_id: str,
    req: ConversationUpdateRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Handles the updating of a specific conversation for the currently authorized user.

    This endpoint allows the user to update the name, the catalog model, the persona,
    the persona values and the hidden mark of a conversation if the specified conversation
    belongs to the user. Only the fields that are sent change; null clears the model or persona.
    The request validates the existence of the conversation and that the user may use
    the chosen model and persona, then updates the record in the database.
    Returns the updated conversation details on success.

    :param conversation_id: Identifier of the conversation to be updated.
    :type conversation_id: str
    :param req: Data required for updating the conversation.
    :type req: ConversationUpdateRequest
    :param current_user: Dictionary containing details of the currently authorized user.
    :type current_user: dict
    :return: An instance of the updated conversation.
    :rtype: Conversation
    :raises HTTPException: 404 if the conversation does not exist for the user, 400/403 if
        the model or persona is unknown or not available to the user.
    """
    user_id = current_user["user_id"]
    sent = req.model_fields_set
    logger.debug(
        f"Updating conversation {conversation_id} for user_id: {user_id}, fields: {sorted(sent)}"
    )

    # Check if conversation exists and belongs to user
    existing = db.get_conversation_by_id(conversation_id, user_id)
    if not existing:
        logger.debug(f"Conversation {conversation_id} not found for update")
        raise HTTPException(status_code=404, detail="Conversation not found")

    _check_catalog_choice(
        current_user,
        req.modelId if "modelId" in sent else None,
        req.personaId if "personaId" in sent else None,
    )

    # Catalog fields: left out = unchanged, null = cleared
    model_id = req.modelId if "modelId" in sent else UNSET
    persona_id = req.personaId if "personaId" in sent else UNSET
    persona_values = req.personaValues if "personaValues" in sent else UNSET
    if "personaId" in sent and req.personaId is None and persona_values is UNSET:
        persona_values = None  # No persona, no values

    # Update conversation
    updated_conv = db.update_conversation(
        conversation_id=conversation_id,
        user_id=user_id,
        name=req.name,
        model_id=model_id,
        persona_id=persona_id,
        persona_values=persona_values,
        hidden=req.hidden if req.hidden is not None else UNSET,
        # The user's own decision, which agents leave alone
        hidden_by="user" if req.hidden is not None else UNSET,
    )

    if req.name is not None:
        crud_logger.info(
            f"Conversation {conversation_id} renamed to '{req.name[:100]}' by user {user_id}"
        )
    if req.hidden is not None:
        crud_logger.info(
            f"Conversation {conversation_id} {'hidden' if req.hidden else 'unhidden'} by user {user_id}"
        )
    if sent & {"modelId", "personaId", "personaValues"}:
        crud_logger.info(
            f"Conversation {conversation_id} catalog selection updated by user {user_id} - "
            f"model_id: {updated_conv.get('model_id')}, persona_id: {updated_conv.get('persona_id')}"
        )

    return Conversation.from_row(updated_conv)


@router.delete("/conversation/{conversation_id}", status_code=status.HTTP_200_OK)
async def delete_conversation(
    conversation_id: str,
    sideChats: str = Query("keep", pattern="^(keep|delete)$"),
    current_user: dict = Depends(get_current_user),
):
    """
    Deletes a conversation along with all its associated messages for the
    current user. If the specified conversation does not exist or does not
    belong to the user, a 204 No Content response is returned.

    Its side chats (docs/side_chats.md) are kept as conversations of their own (sideChats=keep,
    also what an older version of the app gets), or deleted with it (sideChats=delete).

    :param current_user: Dictionary containing details of the currently authorized user.
    :param conversation_id: The unique identifier of the conversation to be deleted.
    :type conversation_id: str
    :param sideChats: "keep" or "delete": what becomes of its side chats.
    :type sideChats: str
    """
    user_id = current_user["user_id"]
    logger.debug(f"Deleting conversation {conversation_id} for user_id: {user_id}")

    # An answer that is being written goes with the conversation: stopped first, so it isn't stored after
    if verify_conversation_ownership(conversation_id, user_id):
        for side_chat in db.get_side_chats(conversation_id):
            if sideChats == "delete":
                await answer_runs.stop_conversation(side_chat["id"])
                speech_runs.forget(side_chat["id"])
                await story_runs.forget(side_chat["id"])
                db.delete_conversation(side_chat["id"], user_id)
            else:
                await asyncio.to_thread(side_chats.promote, side_chat["id"], user_id)
            crud_logger.info(
                f"Side chat {side_chat['id']} of {conversation_id} "
                f"{'deleted' if sideChats == 'delete' else 'kept as a conversation'}"
            )
        await answer_runs.stop_conversation(conversation_id)
        speech_runs.forget(conversation_id)
        await story_runs.forget(conversation_id)

    # Delete conversation (messages are cascade-deleted via ON DELETE CASCADE)
    deleted = db.delete_conversation(conversation_id, user_id)

    if not deleted:
        # Return 204 No Content if conversation doesn't exist
        logger.debug(f"Conversation {conversation_id} not found for deletion")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    crud_logger.info(
        f"Conversation {conversation_id} and all messages deleted by user {user_id}"
    )

    return {"message": "Conversation deleted successfully"}


def format_messages_for_client(messages_data: List[dict]) -> None:
    """
    Turn stored message rows into what the frontend expects, in place: an agent message's
    columns become steps, finalResponse, status, error and its model, a text message
    stored as JSON becomes its text and its attachments. A message with other versions gets
    the place of the one shown and their number (docs/answer_versions.md). In the chat with a
    story's builder they get what they point at in the story.
    """
    versions = versions_for_client(messages_data)
    places = db.get_story_places([msg["id"] for msg in messages_data])
    for msg in messages_data:
        msg["story"] = places.get(msg["id"])
        msg.update(versions.get(msg["id"], NO_VERSIONS))
        if msg.get("type") == "agent":
            # Steps come directly as array from JSONB, the response text is in 'content'
            msg["steps"] = msg.get("agent_steps", [])
            msg["finalResponse"] = msg.get("content", "")
            msg["status"] = msg.get("agent_status", "complete")
            msg["error"] = msg.get("agent_error")
            # Which model wrote the message, and its token usage
            msg["modelId"] = msg.get("model_id")
            msg["modelName"] = msg.get("model_name")
            msg["usage"] = msg.get("usage")

            # Clean up internal column names
            msg.pop("agent_steps", None)
            msg.pop("agent_status", None)
            msg.pop("agent_error", None)
            msg.pop("model_id", None)
            msg.pop("model_name", None)
        elif msg.get("type") == "text" or not msg.get("type"):
            # Parse JSON content for text messages with attachments
            content = msg.get("content", "")
            if content and isinstance(content, str) and content.startswith("{"):
                try:
                    content_obj = json.loads(content)
                    if isinstance(content_obj, dict) and "content" in content_obj:
                        msg["content"] = content_obj.get("content", "")
                        if "attachments" in content_obj:
                            msg["attachments"] = content_obj["attachments"]
                except json.JSONDecodeError:
                    # Not valid JSON, keep as-is
                    pass


@router.get(
    "/conversation/{conversation_id}/messages",
    response_model=List[MessageResponse],
    responses={
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Access denied",
        }
    },
)
async def get_newest_messages(
    conversation_id: str,
    limit: int = Query(20, ge=1, le=MESSAGES_PAGE_LIMIT),
    before_id: Optional[int] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """
    A conversation's newest messages, oldest first: what a browser merges into its copy
    of the conversation (by message id) every time it syncs, and with ``before_id`` the
    page before a message, for scrolling up.

    The messages are picked and ordered by id, never by time or by the browser's clock:
    an answer carries the second its generation started in, the same as the message it
    answers, and is stored only when it is complete. A browser that asked for "messages
    later than my newest" in between never got the answer.

    :param conversation_id: The conversation.
    :param limit: How many messages at most.
    :param before_id: Only the messages before this one.
    :param current_user: The authenticated user.
    :return: The messages, oldest first, an empty list if there are none. The first one names the
        message before it (previous), so that a browser sees whether its copy goes on there.
    :raises HTTPException: 403 without access to the conversation.
    """
    if not verify_conversation_ownership(conversation_id, current_user["user_id"]):
        logger.warning(
            f"Access denied for user {current_user['user_id']} to conversation {conversation_id}"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this conversation",
        )

    messages_data = db.get_newest_messages(
        conversation_id, limit=limit + 1, before_id=before_id
    )
    previous = messages_data.pop(0) if len(messages_data) > limit else None
    format_messages_for_client(messages_data)
    if previous:
        messages_data[0]["previous"] = {
            "id": previous["id"],
            "version": previous["version"] or 1,
        }
    return messages_data


@router.get(
    "/conversation/messages/{conversation_id}/{timestamp}/{messages_count}",
    response_model=List[MessageResponse],
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No messages found"},
        status.HTTP_206_PARTIAL_CONTENT: {
            "description": "Partial content, more messages available"
        },
        status.HTTP_400_BAD_REQUEST: {
            "model": ErrorResponse,
            "description": "Conversation ID or timestamp missing",
        },
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Access denied",
        },
        status.HTTP_404_NOT_FOUND: {
            "model": ErrorResponse,
            "description": "Conversation not found",
        },
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Internal server error",
        },
    },
)
async def get_conversation_messages(
    conversation_id: str,
    timestamp: int,
    messages_count: int,
    response: Response,
    current_user: dict = Depends(get_current_user),
    after_timestamp: Optional[int] = None,
):
    """
    Fetches messages from a specific conversation based on the provided pagination
    or timestamp criteria. This endpoint supports both incremental synchronization
    and traditional pagination of conversation messages.

    Only kept for browsers that still run an older version of the app: asking by time
    misses messages (see get_newest_messages(), which the app uses now).

    :param conversation_id: The unique identifier of the conversation to fetch messages from
    :param timestamp: The reference timestamp used for paginated message retrieval
    :param messages_count: The maximum number of messages to retrieve
    :param response: An instance of FastAPI response used for setting headers and status codes
    :param current_user: The user object of the current authenticated user
        (includes user_id and other attributes as needed)
    :param after_timestamp: Optional parameter used for incremental sync. When provided,
        retrieves messages newer than the given timestamp
    :return: A list of messages (formatted as dictionaries) from the requested conversation
    """
    logger.debug(
        f"Get conversation messages - conversation_id: {conversation_id}, "
        f"timestamp: {timestamp}, after_timestamp: {after_timestamp}"
    )

    try:
        if not conversation_id or timestamp is None:
            logger.warning("Missing conversation_id or timestamp in request")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Conversation ID and latest timestamp are required",
            )

        # Verify ownership
        if not verify_conversation_ownership(conversation_id, current_user["user_id"]):
            logger.warning(
                f"Access denied for user {current_user['user_id']} to conversation {conversation_id}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to this conversation",
            )

        # Different queries for incremental sync vs pagination
        if after_timestamp is not None:
            # Incremental sync: get messages newer than after_timestamp
            messages = db.get_messages_by_conversation(
                conversation_id, after_timestamp=after_timestamp
            )
        else:
            # Normal pagination: get messages before timestamp
            limit = min(messages_count, 30)
            messages = db.get_messages_by_conversation(
                conversation_id, before_timestamp=timestamp, limit=limit
            )

        if messages:
            messages_data = messages
            logger.debug(
                f"Retrieved {len(messages)} messages for conversation {conversation_id}"
            )

            # For pagination, reverse to get chronological order (already DESC from DB)
            if after_timestamp is None:
                messages_data = list(reversed(messages_data))

            format_messages_for_client(messages_data)

            # Check if there might be more messages
            has_more = False
            if (
                after_timestamp is None
                and messages_count > 30
                and len(messages_data) == 30
            ):
                has_more = True
                response.status_code = status.HTTP_206_PARTIAL_CONTENT
            else:
                response.status_code = status.HTTP_200_OK

            # Add header to indicate if more messages exist
            if after_timestamp is not None:
                # For incremental sync, check if there are any messages we didn't fetch
                if messages_data:
                    oldest_fetched = messages_data[0]["time"]
                    total_count = db.get_message_count(conversation_id)
                    older_messages = db.get_messages_by_conversation(
                        conversation_id, before_timestamp=oldest_fetched, limit=1
                    )
                    response.headers["X-Has-More-Messages"] = str(
                        len(older_messages) > 0
                    )
                else:
                    # No new messages, but check if there are any messages at all
                    total_count = db.get_message_count(conversation_id)
                    response.headers["X-Has-More-Messages"] = str(total_count > 0)
            else:
                # For initial load, use the has_more flag
                response.headers["X-Has-More-Messages"] = str(has_more)

            return messages_data
        else:
            # Return empty list instead of None to satisfy response model
            response.status_code = status.HTTP_200_OK
            # Add header for incremental sync
            if after_timestamp is not None:
                response.headers["X-Has-More-Messages"] = "false"
            return []

    except HTTPException:
        raise  # 400 and 403 above, not a server error
    except Exception as e:
        logger.error(
            f"Error in get_conversation_messages for {conversation_id}: {str(e)}",
            exc_info=True,
        )
        # Return empty list on error to satisfy the response model
        response.status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        return []
