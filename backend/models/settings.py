"""
Settings-related models.
"""

from typing import Literal, Optional
from pydantic import BaseModel, Field

# Chat backgrounds: none, the two built-in images, or an image kept in the user's browser
Background = Literal["none", "aurora", "ridges", "custom"]

# Guided: editing your message answers it again. Manual: edit and insert any message, nothing is generated
EditingMode = Literal["guided", "manual"]


class AppSettings(BaseModel):
    """
    Manages application settings such as theme and language preferences.

    Provides storage for user-specified application configurations, enabling
    customization of the application behavior and appearance.

    :ivar theme: The theme preference of the user.
    :type theme: str
    :ivar language: The language preference of the user.
    :type language: str
    :ivar defaultModelId: The catalog model for new conversations; None means the
        first catalog model (or the environment model). Left out in an update,
        the stored value is kept.
    :type defaultModelId: Optional[int]
    :ivar background: The chat background. 'custom' is an image stored only in
        the browser, so other devices show no image. Left out in an update, the
        stored value is kept (as for the two fields below).
    :type background: Background
    :ivar backgroundDim: How much the theme background color covers the image, 0-80 %.
    :type backgroundDim: int
    :ivar backgroundBlur: Blur of the background image, 0-20 px.
    :type backgroundBlur: int
    :ivar editingMode: 'guided' or 'manual' (see EditingMode). Left out in an
        update, the stored value is kept.
    :type editingMode: EditingMode
    :ivar memoryModelId: The catalog model that reviews conversations for the
        memory (backend/services/memory_review.py); it needs tool support. None
        means the conversation's model. Left out in an update, the stored value
        is kept.
    :type memoryModelId: Optional[int]
    :ivar defaultPersonaId: The agent (persona) new conversations start with; None
        means no agent. Left out in an update, the stored value is kept.
    :type defaultPersonaId: Optional[int]
    """

    theme: str
    language: str
    defaultModelId: Optional[int] = None
    background: Background = "none"
    backgroundDim: int = Field(25, ge=0, le=80)
    backgroundBlur: int = Field(0, ge=0, le=20)
    editingMode: EditingMode = "guided"
    memoryModelId: Optional[int] = None
    defaultPersonaId: Optional[int] = None
    # Family mode: what agents hide on their own, in the user's words. The response gives the user's
    # text, else the server's (AUTO_HIDE_DEFINITION); in an update, left out keeps it, null follows the
    # server's again, "" lets agents hide nothing on their own.
    autoHidePrompt: Optional[str] = Field(None, max_length=4000)
    # Read aloud (docs/read_aloud.md): the rules a message is rewritten by, for one voice and for
    # roleplay, null = the default ones (GET /api/speech/prompts); and the model that rewrites,
    # null = the auxiliary model. With speechChatModel the chat's own model does it first, which gets
    # the whole conversation. In an update, left out keeps them
    speechPromptSingle: Optional[str] = Field(None, max_length=8000)
    speechPromptRoleplay: Optional[str] = Field(None, max_length=8000)
    speechModelId: Optional[int] = None
    speechChatModel: Optional[bool] = None  # null = no


class AppSettingsResponse(AppSettings):
    """
    Represents the response format for application settings, extending the
    base application settings functionality.

    This class incorporates additional metadata regarding the last update time
    of the settings, stored as a Unix timestamp.

    :ivar lastUpdated: Indicates the Unix timestamp of the last update to the
        application settings.
    :type lastUpdated: int
    """

    lastUpdated: int  # Unix timestamp
