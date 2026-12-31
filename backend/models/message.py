"""
Message-related models.
"""

from typing import List, Optional, Union, Literal
from pydantic import BaseModel, Field, AliasChoices, field_validator

# What the user may ask for when they have a message written (docs/generate.md)
MAX_INSTRUCTION_CHARS = 4000


class FileReference(BaseModel):
    """
    Represents a reference to a file with its metadata.

    The FileReference class acts as a model for storing and managing metadata
    related to a file, such as its identifier, name, size, and MIME type.
    This class is used to simplify the organization and retrieval of file
    information in applications interacting with file systems or APIs.

    Note: Accepts both 'id'/'fileId', 'name'/'fileName', 'size'/'fileSize' for
    compatibility with frontend which sends fileId/fileName/fileSize.

    :ivar id: Unique identifier for the file.
    :type id: str
    :ivar name: Name of the file.
    :type name: str
    :ivar size: Size of the file in bytes.
    :type size: int
    :ivar mimeType: MIME type of the file.
    :type mimeType: str
    """

    id: str = Field(validation_alias=AliasChoices("fileId", "id"))
    name: str = Field(validation_alias=AliasChoices("fileName", "name"))
    size: int = Field(validation_alias=AliasChoices("fileSize", "size"))
    mimeType: str


class TextContent(BaseModel):
    """
    Represents a text content model containing text and optional attachments.

    This class is designed to encapsulate textual content and its associated
    attachments, allowing for structured storage and processing.

    :ivar content: Textual content to be stored or processed.
    :type content: str
    :ivar attachments: List of file references associated with the content.
    :type attachments: Optional[List[FileReference]]
    """

    content: str
    attachments: Optional[List[FileReference]] = []


class VoiceContent(BaseModel):
    """
    Represents the content of a voice message including its audio data,
    metadata, and optional details such as transcript or waveform.

    This class serves as a data model for encapsulating audio-related
    information. It contains attributes like the base64-encoded audio data,
    the duration of the audio, and its MIME type. Additional optional
    attributes allow storage of the audio's transcript and waveform data.

    :ivar audioData: Base64 encoded audio data representing the voice content.
    :type audioData: str
    :ivar duration: Duration of the audio in seconds.
    :type duration: float
    :ivar mimeType: MIME type of the audio file (e.g., "audio/wav").
    :type mimeType: str
    :ivar transcript: Optional text transcript of the audio content.
    :type transcript: Optional[str]
    :ivar waveform: Optional list representing the audio waveform data.
    :type waveform: Optional[List[float]]
    """

    audioData: str  # Base64 encoded audio
    duration: float
    mimeType: str
    transcript: Optional[str] = None
    waveform: Optional[List[float]] = None


class MessageUsage(BaseModel):
    """
    Token usage and cost of one assistant message, summed over all model calls.

    Built by backend.llm.types.Usage.to_api() and stored in messages.usage.
    """

    inputTokens: int = 0
    outputTokens: int = 0  # Includes reasoning tokens
    reasoningTokens: Optional[int] = None
    cachedInputTokens: Optional[int] = None
    cost: Optional[float] = None  # None when the model has no prices
    currency: Optional[str] = None


class AgentStep(BaseModel):
    """
    Represents a single step in the agent's reasoning process.

    This class encapsulates the details of an individual reasoning step,
    including its type, title, content, and optional metadata like duration
    for performance tracking or tool-specific data.

    :ivar id: Unique identifier for this step.
    :type id: str
    :ivar type: Type of step (thought, tool_call, tool_result, observation).
    :type type: Literal["thought", "tool_call", "tool_result", "observation"]
    :ivar title: Brief title describing this step.
    :type title: str
    :ivar content: Detailed content of this step.
    :type content: str
    :ivar timestamp: Unix timestamp in milliseconds when this step occurred.
    :type timestamp: int
    :ivar duration: Optional duration in milliseconds for this step.
    :type duration: Optional[int]
    :ivar metadata: Optional tool-specific metadata (e.g., Neo4j query results).
    :type metadata: Optional[dict]
    :ivar callId: The model's tool call id on tool_call and tool_result steps, None otherwise.
    :type callId: Optional[str]
    """

    id: str
    type: Literal["thought", "tool_call", "tool_result", "observation"]
    title: str
    content: str
    timestamp: int
    duration: Optional[int] = None
    metadata: Optional[dict] = None
    callId: Optional[str] = (
        None  # The model's tool call id, links a tool_call step to its tool_result
    )


class AgentContent(BaseModel):
    """
    Represents the content of an agent message with reasoning steps and final response.

    This class models the complete output of a reasoning agent, including all
    intermediate steps (thoughts, tool calls, observations) and the final response
    to the user's query.

    :ivar type: Always "agent" for agent messages.
    :type type: Literal["agent"]
    :ivar steps: List of reasoning steps taken by the agent.
    :type steps: List[AgentStep]
    :ivar finalResponse: The final response text to display to the user.
    :type finalResponse: str
    :ivar status: Current status of the agent (thinking, responding, complete, error).
    :type status: Literal["thinking", "responding", "complete", "error"]
    :ivar error: Optional error message if status is "error".
    :type error: Optional[str]
    """

    type: Literal["agent"] = "agent"
    steps: List[AgentStep] = []
    finalResponse: str = ""
    status: Literal["thinking", "responding", "complete", "error"] = "complete"
    error: Optional[str] = None


class StoryPlace(BaseModel):
    """
    In the chat with a story's builder: the place in the story a message is about
    (docs/stories.md, "Marks and places").

    :ivar scene: The scene's id, None if only the marks are given.
    :ivar line: Its line as the page shows it, from 0; None for the whole scene.
    :ivar text: The line's words there ("Mara: [dry] Ninety steps."), which find it in a script
        that was changed.
    :ivar how: It is heard ('playing'), the user stopped there ('paused'), or asks about it
        ('asked').
    :ivar marks: The lines the user marked go with the message.
    """

    scene: Optional[int] = None
    line: Optional[int] = None
    text: Optional[str] = None
    how: Literal["playing", "paused", "asked"] = "asked"
    marks: bool = False


class ApiMessageSend(BaseModel):
    """
    Represents a message being sent via the API.

    This class is used to encapsulate all required and optional data for sending
    a message. It supports different message types such as text and voice, allowing
    for flexibility in content representation. Additional metadata includes
    timestamps and versioning for better traceability and compatibility.

    :ivar conversationId: Unique identifier for the conversation, implemented as a UUID.
    :type conversationId: str
    :ivar roleName: The role name of the sender in the conversation (e.g., user,
        assistant).
    :type roleName: str
    :ivar type: The type of message being sent, restricted to "text" or "voice".
    :type type: Literal["text", "voice"]
    :ivar content: The content of the message. For legacy purposes, this can be a
        string, while for enhanced functionality, it can be an object of TextContent
        or VoiceContent.
    :type content: Union[str, TextContent, VoiceContent]
    :ivar time: Ignored: the server stamps the time when it stores the message, since
        device clocks drift. Optional, older clients still send it.
    :type time: Optional[int]
    :ivar version: Optional integer indicating the version of the message format
        being used. Defaults to 1.
    :type version: Optional[int]
    :ivar lastModified: Optional integer indicating the timestamp of the last
        modification to the message. If not specified, it defaults to None.
    :type lastModified: Optional[int]
    :ivar attachments: Optional list of file attachments (frontend sends at top level).
    :type attachments: Optional[List[dict]]
    :ivar storyPlace: Only to the builder of a story: the place in it the message is about.
    :type storyPlace: Optional[StoryPlace]
    """

    conversationId: str  # Now using UUID
    roleName: str
    type: Literal["text", "voice", "agent"]
    content: Union[
        str, TextContent, VoiceContent, AgentContent
    ]  # Backwards compatible - str for legacy, objects for new types
    time: Optional[int] = None
    version: Optional[int] = 1
    lastModified: Optional[int] = None
    attachments: Optional[List[dict]] = None  # Frontend sends attachments at top level
    storyPlace: Optional[StoryPlace] = None


class ApiMessageGenerate(BaseModel):
    """
    Represents a message to be generated in an API context.

    This model is used to encapsulate all the necessary information needed
    to generate a message within the API. It includes details about the
    conversation, the participant's role, and other optional configuration
    settings for message generation.

    :ivar conversationId: Unique identifier for the conversation.
                           Formerly using UUID for representation.
    :type conversationId: str
    :ivar roleName: Name of the role for the entity involved in the
                    conversation (e.g., "user" or "assistant").
    :type roleName: str
    :ivar time: Specifies the timestamp associated with the conversation.
    :type time: int
    :ivar temperature: Optional parameter for controlling randomness in
                       message generation.
    :type temperature: float, optional
    :ivar top_p: Optional parameter for nucleus sampling, determining
                 the probability mass of tokens considered.
    :type top_p: float, optional
    :ivar systemPrompt: Optional system-provided prompt that guides the
                        conversation context.
    :type systemPrompt: str, optional
    """

    conversationId: str  # Now using UUID
    roleName: str
    time: int
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    systemPrompt: Optional[str] = None


class ApiMessageSendAndGenerate(BaseModel):
    """
    Represents a message to be sent in a conversation, along with specific parameters
    for generating a response.

    This class is used to format and validate data for sending messages within a
    conversation. It provides attributes to define the conversation details,
    message type, and content, as well as options for response generation. The
    provided data will be used by the system to manage, process, and optionally
    generate responses within a dialogue environment.

    :ivar conversationId: Unique identifier of the conversation.
    :type conversationId: str
    :ivar roleName: Role name for the sender of the message.
    :type roleName: str
    :ivar type: Type of the message (either "text" or "voice").
    :type type: Literal["text", "voice"]
    :ivar content: The content of the message, which may be a string, text content,
        or voice content.
    :type content: Union[str, TextContent, VoiceContent]
    :ivar time: Ignored: the server stamps the time when it stores the message, since
        device clocks drift. Optional, older clients still send it.
    :type time: Optional[int]
    :ivar version: (Optional) Version of the message format. Defaults to 1 if not
        provided.
    :type version: Optional[int]
    :ivar lastModified: (Optional) Timestamp when the message was last modified, in
        seconds since the epoch.
    :type lastModified: Optional[int]
    :ivar generateResponse: Boolean flag indicating whether to generate a response
        for the sent message. Defaults to True if not provided.
    :type generateResponse: bool
    :ivar aiParticipant: Name of the AI participant associated with the message.
        Defaults to "Assistant".
    :type aiParticipant: str
    :ivar attachments: Optional list of file attachments (frontend sends at top level).
    :type attachments: Optional[List[dict]]
    """

    conversationId: str
    roleName: str
    type: Literal["text", "voice", "agent"]
    content: Union[str, TextContent, VoiceContent, AgentContent]
    time: Optional[int] = None
    version: Optional[int] = 1
    lastModified: Optional[int] = None
    generateResponse: bool = True
    aiParticipant: str = "Assistant"
    attachments: Optional[List[dict]] = None  # Frontend sends attachments at top level


class MessagePatch(BaseModel):
    """
    Represents a patch or update to a specific message within a conversation.

    This class is designed to apply changes to existing messages. Each instance
    represents a modification that can be identified, tracked, and validated.
    It also includes support for optimistic locking to handle simultaneous
    updates and ensure data consistency.

    :ivar id: The unique identifier of the message.
    :type id: int
    :ivar conversationId: The identifier of the conversation to which the
        message belongs. It uses a UUID format for unique identification.
    :type conversationId: str
    :ivar content: The updated text of the message (the answer text of an agent
        message); a text message keeps its attachments.
    :type content: str
    :ivar version: The version number of the update used for optimistic
        locking. Ensures that concurrent updates do not overwrite changes.
    :type version: int
    :ivar newVersion: Keep the text it had as another version of the message
        (docs/answer_versions.md).
    :type newVersion: bool
    :ivar fork: A new version that is answered again: the later messages stay with the
        version they followed, and nothing follows the new one yet.
    :type fork: bool
    :ivar deleteFollowing: Only from older versions of the app: delete every later message
        of the conversation, so the edited message can be answered again.
    :type deleteFollowing: bool
    """

    id: int
    conversationId: str  # Now using UUID
    content: str
    version: int  # Required for optimistic locking
    newVersion: bool = False
    fork: bool = False
    deleteFollowing: bool = False


class MessageInsert(BaseModel):
    """
    A text message inserted before or after a message of a conversation, without an answer.

    :ivar conversationId: The conversation.
    :type conversationId: str
    :ivar messageId: The message it goes next to.
    :type messageId: int
    :ivar position: 'before' or 'after' that message.
    :type position: Literal["before", "after"]
    :ivar roleName: Who wrote it: 'user' or 'Assistant', or 'system' for an instruction to the model.
    :type roleName: Literal["user", "Assistant", "system"]
    :ivar content: The text.
    :type content: str
    """

    conversationId: str
    messageId: int
    position: Literal["before", "after"] = "after"
    roleName: Literal["user", "Assistant", "system"]
    content: str = Field(min_length=1)


class MessageResponse(BaseModel):
    """
    Represents a structured response message within a conversation.

    This class models a message with associated metadata, including
    conversation context, role assignment, content, timestamps, and
    optional attributes like type, version, lastModified time, and rating.

    :ivar id: Unique identifier for the message.
    :type id: int
    :ivar conversationId: Identifier of the associated conversation, typically
        a UUID formatted string.
    :type conversationId: str
    :ivar roleName: Role indicating the sender's identity or purpose in the
        conversation (e.g., "user", "assistant").
    :type roleName: str
    :ivar content: Actual message content or body. Plain string for text messages.
    :type content: str
    :ivar time: UNIX epoch timestamp of when the message was created.
    :type time: int
    :ivar type: Optional type of the message for categorization (text, voice, agent).
        Defaults to "text" for backwards compatibility.
    :type type: Optional[str]
    :ivar version: Version of the message structure. Defaults to 1.
    :type version: int
    :ivar lastModified: Optional UNIX epoch timestamp of the last modification
        made to the message.
    :type lastModified: Optional[int]
    :ivar rating: Optional user-provided rating of the message. 1 indicates
        thumbs up, 0 indicates thumbs down, and None indicates unrated.
    :type rating: Optional[int]
    :ivar attachments: Optional list of file attachments for text messages.
    :type attachments: Optional[List[dict]]
    :ivar steps: Agent reasoning steps (only for agent messages).
    :type steps: Optional[List[AgentStep]]
    :ivar finalResponse: Agent final response (only for agent messages).
    :type finalResponse: Optional[str]
    :ivar status: Agent status (only for agent messages).
    :type status: Optional[str]
    :ivar error: Agent error message (only for agent messages).
    :type error: Optional[str]
    """

    id: int
    conversationId: str  # Now using UUID
    roleName: str
    content: str  # Always a plain string (text content only)
    time: int
    type: Optional[str] = "text"  # Default to "text" for backwards compatibility
    version: int = 1
    lastModified: Optional[int] = None
    rating: Optional[int] = None  # 1 for thumbs up, 0 for thumbs down, None for unrated
    attachments: Optional[List[dict]] = None  # File attachments for text messages
    # Additional fields for agent messages (flattened for backwards compatibility)
    steps: Optional[List[AgentStep]] = None
    finalResponse: Optional[str] = None
    status: Optional[str] = None
    error: Optional[str] = None
    # Which model wrote an agent message, or a message of the user in their place (docs/generate.md),
    # its usage, and what the user asked for when they had it written
    modelId: Optional[int] = None
    modelName: Optional[str] = None
    usage: Optional[MessageUsage] = None
    instruction: Optional[str] = None
    # A message with other versions (docs/answer_versions.md): the place of the one shown, and how many
    # there are with it; None for one without. alternativeTails, if a version has messages of its own
    # after it: for each version how many, None for one that shares those of the version shown
    alternativePosition: Optional[int] = None
    alternativeCount: Optional[int] = None
    alternativeTails: Optional[List[Optional[int]]] = None
    # Only on the first message of a page (GET /api/conversation/{id}/messages): the message before it
    # ({"id", "version"}), so that a browser sees whether its copy goes on there. None: it is the first
    previous: Optional[dict] = None
    # In the chat with a story's builder (docs/stories.md, "Marks and places"): {"place": ...}, what a
    # message of the user is about, or {"links": [...]}, where those of an answer lead
    story: Optional[dict] = None


class SendAndGenerateResponse(BaseModel):
    """
    Represents a model for sending and generating responses, combining both user and AI messages.

    This class encapsulates a user message along with an optional AI message, providing a structure
    to process and store conversations. It is primarily designed to handle and manage the interaction
    between users and an AI system.

    :ivar userMessage: The message sent by the user.
    :type userMessage: MessageResponse
    :ivar aiMessage: The message generated by the AI, if available.
    :type aiMessage: Optional[MessageResponse]
    """

    userMessage: MessageResponse
    aiMessage: Optional[MessageResponse] = None


class RateMessageRequest(BaseModel):
    """
    Represents a request to rate a message in a conversation.

    This request model is used to capture user feedback on a specific message within a
    conversation. The feedback is stored as a rating value representing a "thumbs up,"
    "thumbs down," or the removal of a rating. The purpose of this model is to provide a
    standardized structure for transmitting rating data.

    1 for thumbs up, 0 for thumbs down, None to remove rating

    :ivar id: Unique identifier for the rate message request.
    :type id: int
    :ivar conversationId: Unique identifier for the conversation, typically in UUID format.
    :type conversationId: str
    :ivar rating: Feedback rating for the message, where 1 represents a thumbs up, 0 represents
        a thumbs down, and None indicates the removal of the rating.
    :type rating: Optional[int]
    """

    id: int
    conversationId: str  # UUID
    rating: Optional[int] = Field(None, ge=0, le=1)


class AlternativeSwitchRequest(BaseModel):
    """
    Show another version of a message (docs/answer_versions.md).

    :ivar conversationId: The conversation.
    :ivar messageId: The message.
    :ivar position: The version to show, 1 for the first.
    """

    conversationId: str
    messageId: int
    position: int = Field(ge=1)


class AlternativeDeleteRequest(BaseModel):
    """
    Delete the version of a message that is shown; another one is shown in its place
    (docs/answer_versions.md).

    :ivar conversationId: The conversation.
    :ivar messageId: The message.
    """

    conversationId: str
    messageId: int


class MessageShowRequest(BaseModel):
    """
    Show a message that isn't shown, as it follows another version of a message before it
    (docs/answer_versions.md); a search found it.

    :ivar conversationId: The conversation.
    :ivar messageId: The message to show.
    :ivar position: Also show this version of it.
    """

    conversationId: str
    messageId: int
    position: Optional[int] = Field(None, ge=1)


class RegenerateMessageRequest(BaseModel):
    """
    Represents a request to regenerate a message within a specific conversation.

    This class is a model that encapsulates the data required to request the
    regeneration of a message. It contains the unique identifiers for the
    message and the associated conversation.

    :ivar id: Unique identifier for the message to be regenerated.
    :type id: int
    :ivar conversationId: Unique identifier for the conversation associated
                          with the request.
    :type conversationId: str
    """

    id: int
    conversationId: str  # UUID


class StreamGenerateRequest(BaseModel):
    """
    Represents a request to stream an agent response for a conversation, or the user's next
    message, written in their place (docs/generate.md).

    This class is used to initiate a Server-Sent Events (SSE) stream that
    sends agent reasoning steps and final response tokens in real-time.

    :ivar conversationId: Unique identifier for the conversation.
    :type conversationId: str
    :ivar aiParticipant: Name of the AI participant. Defaults to "Assistant".
    :type aiParticipant: str
    :ivar asUser: Write the user's next message instead of an answer.
    :ivar instruction: What the message should say or do. With regenerateId: what to change about it.
    """

    conversationId: str  # UUID
    aiParticipant: str = "Assistant"
    # Optional: answer with this catalog model instead of the conversation's model
    modelId: Optional[int] = None
    # Optional: write a new version of this message (Regenerate, docs/answer_versions.md): the history
    # ends before it, with an instruction after it, and the earlier version is kept
    regenerateId: Optional[int] = None
    # With regenerateId: the messages after it stay with the earlier version (guided editing)
    fork: bool = False
    asUser: bool = False
    instruction: Optional[str] = Field(None, max_length=MAX_INSTRUCTION_CHARS)

    @field_validator("instruction")
    @classmethod
    def _without_blanks(cls, value: Optional[str]) -> Optional[str]:
        return (value or "").strip() or None


class StopAnswerRequest(BaseModel):
    """
    Stop the answer that is being written in a conversation (POST /api/message/stop,
    docs/background_answers.md).

    :ivar conversationId: The conversation.
    :ivar runId: Only stop this answer (message_start's runId), so a late Stop can't stop a newer one.
    """

    conversationId: str
    runId: Optional[str] = None


class MessageWaitsRequest(BaseModel):
    """
    The user has sent a message that waits in the browser until the running answer ends
    (POST /api/message/waits), or took it back.

    :ivar conversationId: The conversation.
    :ivar waits: Whether one waits.
    """

    conversationId: str
    waits: bool = True


class StopAnswerResponse(BaseModel):
    """Whether an answer was stopped (False: it had ended, or another one runs)."""

    stopped: bool


class SummarizeRequest(BaseModel):
    """
    Asks for a summary of a conversation now (POST /api/message/summarize), not
    only once its history nearly fills the model's context window.

    :ivar conversationId: UUID of the conversation.
    """

    conversationId: str  # UUID


class ContextSizeRequest(BaseModel):
    """
    Asks how large the input of the next answer in a conversation is (POST /api/message/context-size).

    :ivar conversationId: UUID of the conversation.
    :ivar modelId: Count for this catalog model instead of the conversation's model.
    """

    conversationId: str  # UUID
    modelId: Optional[int] = None


class SystemPrompt(BaseModel):
    """
    The system prompt the next answer in a conversation gets (GET /api/message/system-prompt),
    which manual editing shows as the conversation's first message.

    :ivar content: The prompt as the model gets it, without the conversation's system messages
        (they follow it, and the chat shows them where they are). '' for none.
    :ivar custom: It is the conversation's own prompt, set in manual editing, and not built from
        its agent: it is sent as it is, so its memory, tool notes and date don't change any more.
    :ivar tokens: About how many tokens it is.
    """

    content: str
    custom: bool
    tokens: int


class SystemPromptUpdate(BaseModel):
    """
    Sets a conversation's own system prompt (PUT /api/message/system-prompt).

    :ivar conversationId: UUID of the conversation.
    :ivar content: The prompt to send from now on; '' sends none; None goes back to the one
        built from the conversation's agent.
    :ivar modelId: The catalog model the returned prompt is built for (as in the request for it).
    """

    conversationId: str  # UUID
    content: Optional[str] = Field(None, max_length=200_000)
    modelId: Optional[int] = None


class ContextSize(BaseModel):
    """
    About how many input tokens the next answer in a conversation sends, as stream-generate
    builds it. Estimates (about 3 characters per token, 2000 per image), without the tools of
    the agent's MCP servers (counting them would connect to the servers).

    :ivar modelId: The catalog model it was counted for (None for the model from the environment).
    :ivar contextWindow: The model's context window (DEFAULT_CONTEXT_WINDOW for models without one).
    :ivar inputTokens: All of it: systemTokens + toolTokens + historyTokens.
    :ivar systemTokens: The system prompt (persona, tool notes, memory, the conversation's system messages).
    :ivar toolTokens: The tool definitions.
    :ivar historyTokens: The history: the summary, then the newest messages that fit.
    :ivar historyBudget: How many tokens of history fit (the window minus room for the answer,
        tool results, the system prompt and the tools).
    :ivar messageCount: Messages in the history, without the summary.
    :ivar leftOutCount: Messages after the summary that don't fit and are left out.
    :ivar summarizes: The history is past 80 % of its budget: the next answer first folds the
        oldest messages into the summary, so it sends fewer tokens than counted here.
    """

    modelId: Optional[int] = None
    contextWindow: int
    inputTokens: int
    systemTokens: int
    toolTokens: int
    historyTokens: int
    historyBudget: int
    messageCount: int
    leftOutCount: int
    summarizes: bool


class MessageStartEvent(BaseModel):
    """
    Metadata sent at the start of a streaming response.

    This event is sent before any reasoning steps or tokens to provide
    the frontend with message metadata (ID, timestamp) upfront, enabling
    proper message tracking even if the stream is interrupted.

    :ivar messageId: Unique identifier for the message (timestamp-based).
    :type messageId: int
    :ivar conversationId: UUID of the conversation this message belongs to.
    :type conversationId: str
    :ivar roleName: Name of the AI participant (e.g., "Assistant").
    :type roleName: str
    :ivar time: Unix timestamp (seconds) when the message was created.
    :type time: int
    :ivar type: "agent" for an answer, "text" for a message written in the user's place
        (docs/generate.md), whose roleName is "user".
    :type type: Literal["agent", "text"]
    """

    messageId: int
    conversationId: str
    roleName: str
    time: int
    type: Literal["agent", "text"] = "agent"
    modelId: Optional[int] = None  # None for the environment model
    modelName: Optional[str] = None
    instruction: Optional[str] = None  # What the user asked for
    # The answer's run (docs/background_answers.md): follow it again with
    # GET /api/message/stream/{conversationId}?runId=, stop it with POST /api/message/stop
    runId: Optional[str] = None


class ConversationSummary(BaseModel):
    """
    The summary the model gets instead of a conversation's oldest messages.

    Sent in the summary event of the stream when one is written, and by
    GET /api/conversation/{id}/summary.

    :ivar conversationId: UUID of the conversation.
    :ivar coversUntil: Id of the newest message it covers; it covers every message up to it.
    :ivar messageCount: How many messages it covers.
    :ivar content: The summary (Markdown).
    :ivar modelName: The model that wrote it.
    :ivar createdAt: Unix timestamp (seconds) when it was written.
    """

    conversationId: str
    coversUntil: int
    messageCount: int
    content: str
    modelName: Optional[str] = None
    createdAt: int

    @classmethod
    def from_row(cls, row: dict) -> "ConversationSummary":
        """From a conversation_summaries row."""
        return cls(
            conversationId=row["conversation_id"],
            coversUntil=row["covers_until"],
            messageCount=row["message_count"],
            content=row["content"],
            modelName=row.get("model_name"),
            createdAt=row["created_at"],
        )


class StreamEvent(BaseModel):
    """
    Represents an event in the SSE stream.

    :ivar event: Type of event (message_start, step, step_delta, token, summary, done, error).
    :type event: Literal["message_start", "step", "step_delta", "token", "summary", "done", "error"]
    :ivar data: Event payload (MessageStartEvent for message_start, AgentStep for step, string for token, etc.).
    :type data: Union[MessageStartEvent, AgentStep, str, dict]
    """

    event: Literal[
        "message_start", "step", "step_delta", "token", "summary", "done", "error"
    ]
    data: Union[MessageStartEvent, AgentStep, ConversationSummary, str, dict]
