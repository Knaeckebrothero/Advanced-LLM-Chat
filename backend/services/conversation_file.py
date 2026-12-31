"""
Export and import of conversation files (docs/conversation_file.md).

An export holds every message of a conversation in the order of their ids (the
server's clock). An import creates a new conversation of the importing user: the
messages keep their times, and the user's default model answers when the
conversation goes on.
"""

import json
from datetime import datetime, timezone

from backend.database import db
from backend.models.conversation_file import (
    CONVERSATION_FILE_TYPE,
    CONVERSATION_FILE_VERSION,
    MAX_IMPORTED_MESSAGES,
    ConversationFile,
)
from backend.models.message import AgentStep
from backend.services.llm import generate_conversation_id
from backend.services.hidden_content import conversation_is_hidden

# The role names of the app; other exports may write the assistant in lower case
ROLE_NAMES = {"user": "user", "assistant": "Assistant", "system": "system"}


class ConversationFileError(ValueError):
    """A conversation file that can't be imported (the message says why)."""


def _utc(value: datetime) -> datetime:
    """The time in UTC; a time without a time zone is taken as UTC (as the database stores them)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    """ISO 8601 in UTC with milliseconds, e.g. 2024-04-28T15:20:16.573Z."""
    return _utc(value).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _split_text(content: str) -> tuple[str, list]:
    """The text and the attachments of a stored text message ({"content", "attachments"} JSON or plain text)."""
    if content and content.startswith("{"):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return content, []
        if isinstance(parsed, dict) and "content" in parsed:
            return parsed.get("content") or "", parsed.get("attachments") or []
    return content or "", []


def _step_to_dict(step: AgentStep) -> dict:
    """An agent step as the server stores it: callId only on tool steps."""
    step_dict = step.model_dump()
    if step_dict.get("callId") is None:
        step_dict.pop("callId", None)
    return step_dict


def _file_id(attachment: dict):
    return attachment.get("fileId", attachment.get("id"))


def _export_content(entry: dict, row: dict) -> dict:
    """Add the content of a message, or of a version of one, to its entry in the file."""
    msg_type = row.get("type") or "text"
    if msg_type == "text":
        entry["content"], attachments = _split_text(row["content"])
        if attachments:
            entry["attachments"] = attachments
    else:
        entry["content"] = row.get("content") or ""
    if row.get("rating") is not None:
        entry["rating"] = row["rating"]
    if msg_type == "agent":
        entry["steps"] = row.get("agent_steps") or []
        entry["status"] = row.get("agent_status") or "complete"
        if row.get("agent_error") is not None:
            entry["error"] = row["agent_error"]
    # Also of a message a model wrote in the user's place (docs/generate.md)
    for key, column in (
        ("modelName", "model_name"),
        ("usage", "usage"),
        ("instruction", "instruction"),
    ):
        if row.get(column) is not None:
            entry[key] = row[column]
    return entry


def _export_messages(messages: list[dict], alternatives: dict, parked: dict) -> list:
    """The entries of these messages, with their other versions and what follows those."""
    exported = []
    for msg in sorted(messages, key=lambda m: m["id"]):
        # The id is the server's clock in milliseconds; rows where it isn't only have the time in seconds
        ms = msg["id"] if msg["id"] // 1000 == msg["time"] else msg["time"] * 1000
        entry = _export_content(
            {
                "roleName": msg["roleName"],
                "type": msg.get("type") or "text",
                "time": _iso(datetime.fromtimestamp(ms / 1000, tz=timezone.utc)),
            },
            msg,
        )
        versions = alternatives.get(msg["id"])
        if versions:
            entry["alternatives"] = [
                _with_branch(
                    _export_content(
                        {
                            "type": version.get("type") or "agent",
                            "time": _iso(
                                datetime.fromtimestamp(version["time"], tz=timezone.utc)
                            ),
                        },
                        version,
                    ),
                    version.get("branch"),
                )
                for version in versions
            ]
            entry["alternativePosition"] = (
                msg.get("alternative_position") or len(versions) + 1
            )
            _with_branch(entry, msg.get("alternative_branch"))
            branches = [
                {
                    "branch": branch,
                    "messages": _export_messages(following, alternatives, parked),
                }
                for branch in sorted({version.get("branch") or 0 for version in versions})
                if (following := parked.get((msg["id"], branch)))
            ]
            if branches:
                entry["branches"] = branches
        exported.append(entry)
    return exported


def _with_branch(entry: dict, branch: int | None) -> dict:
    """The entry of a version that isn't of the first branch says so."""
    if branch:
        entry["branch"] = branch
    return entry


def export_conversation(
    conversation: dict,
    messages: list[dict],
    alternatives: dict | None = None,
    parked: dict | None = None,
) -> dict:
    """
    A conversation and its messages as a conversation file.

    :param conversation: The conversations row.
    :param messages: All messages rows of the conversation.
    :param alternatives: The other versions of its messages (db.get_conversation_alternatives()).
    :param parked: The messages that follow versions that aren't shown (db.get_parked_messages()).
    :return: The conversation file (JSON-serializable).
    """
    exported = _export_messages(messages, alternatives or {}, parked or {})

    return {
        "type": CONVERSATION_FILE_TYPE,
        "version": CONVERSATION_FILE_VERSION,
        "exportedAt": _iso(datetime.now(timezone.utc)),
        "conversation": {
            "name": conversation["name"],
            "createdAt": _iso(conversation["createdAt"]),
            "updatedAt": _iso(conversation["updatedAt"]),
            # hidden through its agent too, since the agent isn't part of the file
            **({"hidden": True} if conversation_is_hidden(conversation["id"]) else {}),
        },
        "messages": exported,
    }


def _written_by(msg, message_type: str) -> dict:
    """The model, instruction, steps and status of a message, or of a version of one, from the file."""
    columns = {
        "model_name": msg.modelName,
        "usage": msg.usage.model_dump() if msg.usage else None,
        "instruction": msg.instruction,
    }
    if message_type == "agent":
        columns.update(
            agent_status=msg.status or "complete",
            agent_steps=[_step_to_dict(step) for step in msg.steps or []],
            agent_error=msg.error,
        )
    return columns


def _with_attachments(text: str, attachments: list | None, owned: set) -> str:
    """A text message's content as it is stored, with those of its attachments the user owns."""
    kept = [att for att in attachments or [] if _file_id(att) in owned]
    return json.dumps({"content": text, "attachments": kept}) if kept else text


def _alternatives(msg, role_name: str, owned: set, place: str) -> dict:
    """The other versions of a message from the file, with their positions around the one shown."""
    count = len(msg.alternatives) + 1
    shown = msg.alternativePosition or count
    if shown > count:
        raise ConversationFileError(f"{place} is version {shown} of only {count}")
    versions = []
    for position, version in zip(
        [p for p in range(1, count + 1) if p != shown], msg.alternatives
    ):
        # Only an answer has steps and a status
        version_type = version.type
        if version_type == "agent" and role_name != "Assistant":
            version_type = "text"
        versions.append(
            {
                "position": position,
                "type": version_type,
                "time": round(_utc(version.time).timestamp()),
                "content": _with_attachments(
                    version.content, version.attachments, owned
                )
                if version_type == "text"
                else version.content,
                "rating": version.rating,
                "branch": version.branch,
                **_written_by(version, version_type),
            }
        )
    return {
        "alternatives": versions,
        "alternative_position": shown,
        "alternative_branch": msg.branch,
    }


def _all_messages(messages: list):
    """The messages of a file with the ones that follow versions that aren't shown."""
    for msg in messages:
        yield msg
        for branch in msg.branches or []:
            yield from _all_messages(branch.messages)


def _message_rows(messages: list, owned: set, before: str = "") -> list[dict]:
    """
    The rows of a file's messages for db.import_conversation().

    :param before: Where these messages are, for errors: '' for the ones that are shown.
    """
    rows = []
    for index, msg in enumerate(messages):
        place = f"{before}Message {index + 1}"
        role_name = ROLE_NAMES.get(msg.roleName.lower())
        if role_name is None:
            raise ConversationFileError(
                f"{place} has the unknown role {msg.roleName!r} "
                f"(expected user, Assistant or system)"
            )
        row = {
            "id": round(_utc(msg.time).timestamp() * 1000),
            "roleName": role_name,
            "type": msg.type,
            "content": msg.content,
            "rating": msg.rating,
            **_written_by(msg, msg.type),
        }
        if msg.type == "text":
            row["content"] = _with_attachments(msg.content, msg.attachments, owned)
        if msg.alternatives:
            row.update(_alternatives(msg, role_name, owned, place))
        row["branches"] = _branches(msg, row, owned, place)
        rows.append(row)
    return rows


def _branches(msg, row: dict, owned: set, place: str) -> dict:
    """
    The messages after the versions of the branches that aren't shown: {branch: rows}. The branches
    are numbered anew in the row and its versions, from 0; if all versions are of one, they have none.
    """
    versions = row.get("alternatives") or []
    numbers = sorted({msg.branch, *(version["branch"] for version in versions)})
    new_numbers = {number: index for index, number in enumerate(numbers)}
    for version in versions:
        version["branch"] = new_numbers[version["branch"]] or None
    if versions:
        row["alternative_branch"] = new_numbers[msg.branch] or None

    result = {}
    for branch in msg.branches or []:
        number = new_numbers.get(branch.branch)
        if number is None or branch.branch == msg.branch or number in result:
            raise ConversationFileError(
                f"{place} has messages for branch {branch.branch}, which must be the branch of "
                f"versions that aren't shown, and only once"
            )
        result[number] = _message_rows(
            branch.messages, owned, f"{place}, branch {branch.branch}: "
        )
    return result


def import_conversation(file: ConversationFile, user_id: int) -> dict:
    """
    Create a new conversation of a user from a conversation file.

    Attachments stay only if the user uploaded the file (the file itself isn't in a
    conversation file, and nobody else may open it). The conversation gets no model
    or agent, so the user's default model answers.

    :param file: The validated conversation file.
    :param user_id: The importing user.
    :return: The created conversations row.
    :raises ConversationFileError: If a message has an unknown role, versions that don't fit
        together, or if there are too many messages.
    """
    everything = list(_all_messages(file.messages))
    if len(everything) > MAX_IMPORTED_MESSAGES:
        raise ConversationFileError(
            f"The file has {len(everything)} messages, at most {MAX_IMPORTED_MESSAGES} can be imported"
        )
    referenced = {
        _file_id(att)
        for msg in everything
        for version in (msg, *(msg.alternatives or []))
        for att in version.attachments or []
    }
    owned = db.get_owned_file_ids(
        user_id, {file_id for file_id in referenced if isinstance(file_id, str)}
    )
    rows = _message_rows(file.messages, owned)

    now = datetime.now(timezone.utc)
    first = file.messages[0].time if file.messages else now
    last = file.messages[-1].time if file.messages else now
    created_at = _utc(file.conversation.createdAt or first)
    updated_at = _utc(file.conversation.updatedAt or last)

    return db.import_conversation(
        conversation_id=generate_conversation_id(),
        user_id=user_id,
        name=file.conversation.name.strip() or "Imported conversation",
        created_at=created_at.replace(tzinfo=None),
        updated_at=max(updated_at, created_at).replace(tzinfo=None),
        message_rows=rows,
        hidden=bool(file.conversation.hidden),
    )
