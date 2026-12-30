import logging
import re

from pyrogram import Client, filters

from database.ia_filterdb import (
    get_active_media_models,
    invalidate_search_cache,
    unpack_new_file_id,
)
from info import DELETE_CHANNELS

logger = logging.getLogger(__name__)

media_filter = filters.document | filters.video | filters.audio


@Client.on_message(filters.chat(DELETE_CHANNELS) & media_filter)
async def deletemultiplemedia(client, message):
    """Delete files across all active MongoDB databases (DB1/DB2/DB3)."""
    for file_type in ("document", "video", "audio"):
        media = getattr(message, file_type, None)
        if media is not None:
            break
    else:
        return

    file_id, _ = unpack_new_file_id(media.file_id)
    models = get_active_media_models()
    deleted = False

    for model in models:
        result = await model.collection.delete_one({"_id": file_id})
        if result.deleted_count:
            deleted = True
            break

    if not deleted:
        cleaned_name = re.sub(r"(_|\-|\.|\+)", " ", str(media.file_name))
        for query_name in (cleaned_name, media.file_name):
            for model in models:
                result = await model.collection.delete_many(
                    {
                        "file_name": query_name,
                        "file_size": media.file_size,
                        "mime_type": media.mime_type,
                    }
                )
                if result.deleted_count:
                    deleted = True
                    break
            if deleted:
                break

    if deleted:
        invalidate_search_cache()
        logger.info("File successfully deleted from database.")
    else:
        logger.info("File not found in database.")
