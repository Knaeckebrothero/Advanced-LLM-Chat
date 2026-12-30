"""
Settings API endpoints.
"""

import logging
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from backend.services.hidden_content import auto_hide_definition_of
from backend.models.settings import AppSettings, AppSettingsResponse
from backend.catalog.service import (
    CatalogError,
    check_model_choice,
    check_persona_choice,
)
from backend.database import db
from backend.database.db import UNSET
from backend.security.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Settings"])

# Settings fields that an update may leave out to keep the stored value, by database column
OPTIONAL_FIELDS = {
    "background": "background",
    "backgroundDim": "background_dim",
    "backgroundBlur": "background_blur",
    "editingMode": "editing_mode",
}

# How messages are read aloud (docs/read_aloud.md): null is a value here, "the default"
SPEECH_FIELDS = {
    "speechPromptSingle": "speech_prompt_single",
    "speechPromptRoleplay": "speech_prompt_roleplay",
    "speechModelId": "speech_model_id",
    "speechChatModel": "speech_chat_model",
}


def _optional_settings(settings: dict) -> dict:
    """The optional fields of a user_settings row, with defaults for rows from before they existed."""
    defaults = AppSettings.model_fields
    fields = {
        field: settings.get(column)
        if settings.get(column) is not None
        else defaults[field].default
        for field, column in OPTIONAL_FIELDS.items()
    }
    for field, column in SPEECH_FIELDS.items():
        fields[field] = settings.get(column)
    # What agents hide on their own: the user's text, else the server's
    fields["autoHidePrompt"] = auto_hide_definition_of(settings)
    return fields


@router.get(
    "/settings",
    response_model=AppSettingsResponse,
    summary="Get User Settings",
    description="Retrieve application settings for the current user",
    operation_id="getUserSettings",
)
async def get_settings(current_user: dict = Depends(get_current_user)):
    """
    Retrieve application settings for the current user.

    This endpoint handles retrieving user-specific application settings such as theme
    and language preferences. If the user is a guest, default settings along with the
    current timestamp are returned. If a regular user does not have any saved settings
    in the database, the system falls back to default configuration. For users with
    custom settings saved in the database, those settings are retrieved and returned,
    with the updated_at field converted to a Unix timestamp.

    :param current_user: Dictionary containing user authentication and role details
                        (e.g., user_id, is_guest). Provided through dependency injection.
    :type current_user: dict
    :return: An object containing the user's theme, language, and the last updated timestamp.
    :rtype: AppSettingsResponse
    """
    user_id = current_user["user_id"]
    logger.debug(f"Get settings for user_id: {user_id}")

    if current_user.get("is_guest"):
        # Default settings for guests; lastUpdated 0 so they never override settings stored in the browser
        logger.debug("Guest user - returning default settings")
        return AppSettingsResponse(theme="auto", language="en", lastUpdated=0)

    settings = db.get_user_settings(user_id)

    if settings:
        logger.debug(
            f"Found settings for user_id {user_id}: theme={settings['theme']}, language={settings['language']}"
        )
        # Convert datetime to Unix timestamp
        updated_at = settings["updated_at"]
        if isinstance(updated_at, str):
            updated_at_dt = datetime.fromisoformat(updated_at)
        else:
            updated_at_dt = updated_at
        last_updated_ts = int(updated_at_dt.timestamp())

        return AppSettingsResponse(
            theme=settings["theme"],
            language=settings["language"],
            defaultModelId=settings.get("default_model_id"),
            memoryModelId=settings.get("memory_model_id"),
            defaultPersonaId=settings.get("default_persona_id"),
            **_optional_settings(settings),
            lastUpdated=last_updated_ts,
        )
    else:
        # Fallback defaults if user has no settings yet (lastUpdated 0: older than anything stored)
        logger.debug(f"No settings found for user_id {user_id}, returning defaults")
        return AppSettingsResponse(
            theme="auto",
            language="en",
            autoHidePrompt=auto_hide_definition_of(
                None
            ),  # The server's text, until the user has their own
            lastUpdated=0,
        )


@router.put(
    "/settings",
    response_model=AppSettingsResponse,
    summary="Update User Settings",
    description="Update application settings for the current user",
    operation_id="updateUserSettings",
)
async def update_settings(
    new_settings: AppSettings, current_user: dict = Depends(get_current_user)
):
    """
    Updates user settings in the database with new preferences and returns the updated settings.

    This endpoint is responsible for updating user-specific settings such as theme and language.
    It checks if the user is a guest and, if so, restricts access to saving settings. The database
    handles timestamp updates automatically. After updating or inserting the new settings, the
    function retrieves the updated settings along with the last modified timestamp, which is
    returned to the caller.

    :param new_settings: New settings to be saved for the user.
    :type new_settings: AppSettings
    :param current_user: Dictionary containing current user details, including their ID and permissions.
    :type current_user: dict
    :return: An object containing the updated theme, language, and the timestamp of the last modification.
    :rtype: AppSettingsResponse
    """
    user_id = current_user["user_id"]
    logger.debug(
        f"Update settings for user_id: {user_id} - theme: {new_settings.theme}, language: {new_settings.language}"
    )

    if current_user.get("is_guest"):
        logger.warning(f"Guest user attempted to save settings")
        raise HTTPException(status_code=403, detail="Guests cannot save settings.")

    # The app sends every setting with each change: a choice is only checked when it changes, so one
    # that became unavailable (a disabled model, a hidden agent) doesn't block saving the others
    stored = db.get_user_settings(user_id) or {}

    def changed(field: str, column: str) -> bool:
        return field in new_settings.model_fields_set and getattr(
            new_settings, field
        ) != stored.get(column)

    # Default model: left out = keep the stored one, null = clear it
    default_model_id = UNSET
    if "defaultModelId" in new_settings.model_fields_set:
        default_model_id = new_settings.defaultModelId
        try:
            if changed("defaultModelId", "default_model_id"):
                check_model_choice(current_user, default_model_id)
        except CatalogError as e:
            logger.warning(
                f"Rejected default model {default_model_id} for user_id {user_id}: {e}"
            )
            raise HTTPException(status_code=e.status_code, detail=str(e))

    # Memory model: as the default model, and it must support tools
    memory_model_id = UNSET
    if "memoryModelId" in new_settings.model_fields_set:
        memory_model_id = new_settings.memoryModelId
        if changed("memoryModelId", "memory_model_id"):
            try:
                check_model_choice(current_user, memory_model_id)
            except CatalogError as e:
                logger.warning(
                    f"Rejected memory model {memory_model_id} for user_id {user_id}: {e}"
                )
                raise HTTPException(status_code=e.status_code, detail=str(e))
            model = (
                db.get_llm_model_by_id(memory_model_id)
                if memory_model_id is not None
                else None
            )
            if model is not None and model.get("supports_tools") is False:
                raise HTTPException(
                    status_code=400, detail="The memory model must support tools"
                )

    # Default agent: left out = keep the stored one, null = none
    default_persona_id = UNSET
    if "defaultPersonaId" in new_settings.model_fields_set:
        default_persona_id = new_settings.defaultPersonaId
        try:
            if changed("defaultPersonaId", "default_persona_id"):
                check_persona_choice(current_user, default_persona_id)
        except CatalogError as e:
            logger.warning(
                f"Rejected default agent {default_persona_id} for user_id {user_id}: {e}"
            )
            raise HTTPException(status_code=e.status_code, detail=str(e))

    # Speech model: as the default model
    if changed("speechModelId", "speech_model_id"):
        try:
            check_model_choice(current_user, new_settings.speechModelId)
        except CatalogError as e:
            logger.warning(
                f"Rejected speech model {new_settings.speechModelId} for user_id {user_id}: {e}"
            )
            raise HTTPException(status_code=e.status_code, detail=str(e))

    # Optional settings: left out = keep the stored values
    optional = {
        column: getattr(new_settings, field)
        for field, column in {**OPTIONAL_FIELDS, **SPEECH_FIELDS}.items()
        if field in new_settings.model_fields_set
    }
    for column in ("speech_prompt_single", "speech_prompt_roleplay"):
        if column in optional:  # An empty prompt is the default one
            optional[column] = (optional[column] or "").strip() or None
    if "autoHidePrompt" in new_settings.model_fields_set:
        prompt = new_settings.autoHidePrompt
        optional["auto_hide_prompt"] = prompt.strip() if prompt is not None else None

    # Upsert settings using CRUD method
    settings = db.upsert_user_settings(
        user_id=user_id,
        theme=new_settings.theme,
        language=new_settings.language,
        default_model_id=default_model_id,
        memory_model_id=memory_model_id,
        default_persona_id=default_persona_id,
        **optional,
    )

    logger.info(
        f"Settings updated for user_id {user_id}: theme={new_settings.theme}, language={new_settings.language}, "
        f"default_model_id={settings.get('default_model_id')}"
    )

    # Convert datetime to Unix timestamp
    try:
        updated_at = settings["updated_at"]
        if isinstance(updated_at, str):
            updated_at_dt = datetime.fromisoformat(updated_at)
        else:
            updated_at_dt = updated_at
        last_updated_ts = int(updated_at_dt.timestamp())
    except (ValueError, TypeError) as e:
        # Fallback to current time if parsing fails
        logger.warning(f"Failed to parse updated_at timestamp: {e}, using current time")
        last_updated_ts = int(time.time())

    return AppSettingsResponse(
        theme=settings["theme"],
        language=settings["language"],
        defaultModelId=settings.get("default_model_id"),
        memoryModelId=settings.get("memory_model_id"),
        defaultPersonaId=settings.get("default_persona_id"),
        **_optional_settings(settings),
        lastUpdated=last_updated_ts,
    )
