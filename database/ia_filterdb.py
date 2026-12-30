import asyncio
import base64
import logging
import re
import time
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from struct import pack
from typing import Dict, List

from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import DuplicateKeyError
from pyrogram.file_id import FileId
from umongo import Document, Instance, fields

from info import (
    COLLECTION_NAME,
    COVERX,
    DATABASE_NAME,
    DATABASE_URI,
    DATABASE_URI2,
    DATABASE_URI3,
    DB_SIZE_LIMIT_MB,
    INDEX_CAPTION,
    MAX_B_TN,
    MULTIPLE_DB,
    SEARCH_CACHE_SIZE,
    SEARCH_CACHE_TTL,
    SECOND_DB,
    TRIPLE_DB,
    ULTRA_FAST_MODE,
    USE_CAPTION_FILTER,
)
from utils import LimitedDict, get_settings, save_group_settings

logger = logging.getLogger(__name__)
# ---------------------------------------------------------

# Per-DB stats cache so DB1/DB2/DB3 sizes never overwrite each other
_db_stats_cache: dict[str, tuple[datetime | None, float]] = {
    "primary": (None, 0.0),
    "secondary": (None, 0.0),
    "tertiary": (None, 0.0),
}

# Fast bounded TTL search cache with O(1) version invalidation
_SEARCH_CACHE: OrderedDict[tuple, tuple[float, tuple]] = OrderedDict()
_SEARCH_CACHE_VERSION = 0


def invalidate_search_cache() -> None:
    """Instant O(1) invalidation of cached search results and file lookups."""
    global _SEARCH_CACHE_VERSION
    _SEARCH_CACHE_VERSION += 1
    _FILE_DETAILS_CACHE.clear()


def _cache_get(key: tuple):
    entry = _SEARCH_CACHE.get(key)
    if entry is None:
        return None
    expires_at, value = entry
    if time.monotonic() >= expires_at:
        _SEARCH_CACHE.pop(key, None)
        return None
    _SEARCH_CACHE.move_to_end(key)
    return value


def _cache_set(key: tuple, value: tuple) -> None:
    expires_at = time.monotonic() + max(1, SEARCH_CACHE_TTL)
    _SEARCH_CACHE[key] = (expires_at, value)
    _SEARCH_CACHE.move_to_end(key)
    max_items = max(64, SEARCH_CACHE_SIZE)
    while len(_SEARCH_CACHE) > max_items:
        _SEARCH_CACHE.popitem(last=False)


@lru_cache(maxsize=1024)
def compile_regex(pattern):
    return re.compile(pattern, re.IGNORECASE)


# Primary DB
client = AsyncIOMotorClient(DATABASE_URI)
db = client[DATABASE_NAME]
instance = Instance.from_db(db)

# Secondary DB
if SECOND_DB:
    client2 = AsyncIOMotorClient(DATABASE_URI2)
    db2 = client2[DATABASE_NAME]
    instance2 = Instance.from_db(db2)
else:
    client2 = client
    db2 = db
    instance2 = instance

# Tertiary DB (3rd MongoDB)
if TRIPLE_DB:
    client3 = AsyncIOMotorClient(DATABASE_URI3)
    db3 = client3[DATABASE_NAME]
    instance3 = Instance.from_db(db3)
else:
    client3 = client2
    db3 = db2
    instance3 = instance2


@instance.register
class Media(Document):
    file_id = fields.StrField(attribute="_id")
    file_unique_id = fields.StrField(allow_none=True)
    file_ref = fields.StrField(allow_none=True)
    file_name = fields.StrField(required=True)
    file_size = fields.IntField(required=True)
    file_type = fields.StrField(allow_none=True)
    mime_type = fields.StrField(allow_none=True)
    caption = fields.StrField(allow_none=True)
    cover = fields.StrField(allow_none=True)

    class Meta:
        indexes = ("$file_name",)
        collection_name = COLLECTION_NAME


@instance2.register
class Media2(Document):
    file_id = fields.StrField(attribute="_id")
    file_unique_id = fields.StrField(allow_none=True)
    file_ref = fields.StrField(allow_none=True)
    file_name = fields.StrField(required=True)
    file_size = fields.IntField(required=True)
    file_type = fields.StrField(allow_none=True)
    mime_type = fields.StrField(allow_none=True)
    caption = fields.StrField(allow_none=True)
    cover = fields.StrField(allow_none=True)

    class Meta:
        indexes = ("$file_name",)
        collection_name = COLLECTION_NAME


@instance3.register
class Media3(Document):
    file_id = fields.StrField(attribute="_id")
    file_unique_id = fields.StrField(allow_none=True)
    file_ref = fields.StrField(allow_none=True)
    file_name = fields.StrField(required=True)
    file_size = fields.IntField(required=True)
    file_type = fields.StrField(allow_none=True)
    mime_type = fields.StrField(allow_none=True)
    caption = fields.StrField(allow_none=True)
    cover = fields.StrField(allow_none=True)

    class Meta:
        indexes = ("$file_name",)
        collection_name = COLLECTION_NAME


def get_active_media_models() -> list:
    models = [Media]
    if SECOND_DB:
        models.append(Media2)
    if TRIPLE_DB:
        models.append(Media3)
    return models


async def check_db_size(target_db, cache_key: str = "primary") -> float:
    try:
        now = datetime.utcnow()
        ts, cached_mb = _db_stats_cache.get(cache_key, (None, 0.0))
        if ts and (now - ts < timedelta(minutes=10)):
            return cached_mb
        stats = await target_db.command("dbstats")
        db_size_mb = (stats.get("dataSize", 0) + stats.get("indexSize", 0)) / (1024 * 1024)
        _db_stats_cache[cache_key] = (now, db_size_mb)
        return db_size_mb
    except Exception:
        logger.exception("Error checking database size (%s)", cache_key)
        return 0.0


async def save_file(media):
    """Save file across up to 3 MongoDB clusters with parallel duplicate checks."""
    file_id, file_ref = unpack_new_file_id(media.file_id)
    file_unique_id = getattr(media, "file_unique_id", None)
    file_name = re.sub(
        r"[_\-\.#+$%^&*()!~`,;:\"'?/<>\[\]{}=|\\]", " ", str(media.file_name)
    )
    file_name = re.sub(r"\s+", " ", file_name).strip()

    duplicate_filter = {"$or": [{"file_id": file_id}]}
    if file_unique_id:
        duplicate_filter["$or"].append({"file_unique_id": file_unique_id})

    active_models = get_active_media_models()
    try:
        dup_checks = await asyncio.gather(
            *(model.find_one(duplicate_filter) for model in active_models)
        )
        if any(dup_checks):
            logger.info("[SKIP] '%s' already exists in DB.", file_name)
            return False, 0
    except Exception as e:
        logger.error("Error during parallel duplicate check; continuing with save.", exc_info=e)

    saveMedia = Media
    target_db = "Primary"
    if MULTIPLE_DB:
        try:
            primary_size = await check_db_size(db, "primary")
            if primary_size >= DB_SIZE_LIMIT_MB:
                if SECOND_DB and TRIPLE_DB:
                    secondary_size = await check_db_size(db2, "secondary")
                    if secondary_size >= DB_SIZE_LIMIT_MB:
                        saveMedia = Media3
                        target_db = "Tertiary"
                        logger.warning("Switching to Tertiary DB (DB3) due to size threshold.")
                    else:
                        saveMedia = Media2
                        target_db = "Secondary"
                        logger.warning("Switching to Secondary DB (DB2) due to size threshold.")
                elif SECOND_DB:
                    saveMedia = Media2
                    target_db = "Secondary"
                    logger.warning("Switching to Secondary DB (DB2) due to size threshold.")
        except Exception as e:
            logger.error("Error during MULTIPLE_DB size check; defaulting to Primary DB.", exc_info=e)

    try:
        cover_media = getattr(media, "video_cover", None) or getattr(media, "cover", None)
        cover_to_use = getattr(cover_media, "file_id", None)
        record = saveMedia(
            file_id=file_id,
            file_unique_id=file_unique_id,
            file_ref=file_ref,
            file_name=file_name,
            file_size=media.file_size,
            file_type=media.file_type,
            mime_type=media.mime_type,
            caption=(media.caption.html if media.caption and INDEX_CAPTION else None),
            cover=cover_to_use if COVERX else None,
        )
    except Exception as e:
        logger.exception("[ERROR] '%s' -> %s", file_name, e)
        return False, 2

    try:
        await record.commit()
    except DuplicateKeyError:
        logger.info("[SKIP] DuplicateKey: '%s' already exists in %s DB.", file_name, target_db)
        return False, 0
    except Exception as e:
        logger.exception("[ERROR] Failed commit of '%s' to %s DB.", file_name, target_db, exc_info=e)
        return False, 3

    invalidate_search_cache()
    return True, 1


async def get_search_results(chat_id, query, file_type=None, max_results=None, offset=0, filter=False):
    if max_results is None:
        if chat_id is not None:
            settings = await get_settings(int(chat_id))
            if "max_btn" not in settings:
                await save_group_settings(int(chat_id), "max_btn", True)
                settings["max_btn"] = True
            max_results = 10 if settings["max_btn"] else int(MAX_B_TN)
        else:
            max_results = int(MAX_B_TN)

    if isinstance(query, list):
        norm_key = "|".join(sorted(q.strip().lower() for q in query if q and q.strip()))
        raw_pattern = "|".join(re.escape(q.strip()) for q in query if q and q.strip())
        if not raw_pattern:
            return [], None, 0
        regex = compile_regex(raw_pattern)
    else:
        query = query.strip()
        if not query:
            return [], None, 0
        norm_key = query.lower()
        if " " in query:
            words = [re.escape(w) for w in query.split() if w]
            raw_pattern = r".*[\s\.\+\-_]".join(words) if words else r"."
        else:
            raw_pattern = r"(\b|[\.\+\-_])" + re.escape(query) + r"(\b|[\.\+\-_])"
        try:
            regex = compile_regex(raw_pattern)
        except re.error:
            return [], None, 0

    cache_key = (_SEARCH_CACHE_VERSION, norm_key, file_type, int(max_results), int(offset))
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if USE_CAPTION_FILTER:
        filter_mongo = {"$or": [{"file_name": regex}, {"caption": regex}]}
    else:
        filter_mongo = {"file_name": regex}
    if file_type:
        filter_mongo["file_type"] = file_type

    active_models = get_active_media_models()
    if ULTRA_FAST_MODE:
        limit = max_results + 1
        if len(active_models) > 1:
            fetch_limit = offset + limit
            results = await asyncio.gather(
                *(
                    model.find(filter_mongo)
                    .sort("$natural", -1)
                    .limit(fetch_limit)
                    .to_list(length=fetch_limit)
                    for model in active_models
                )
            )
            # Newest DB first: DB3 -> DB2 -> DB1
            merged: list = []
            for batch in reversed(results):
                merged.extend(batch)
            files = merged[offset : offset + limit]
        else:
            files = (
                await Media.find(filter_mongo)
                .sort("$natural", -1)
                .skip(offset)
                .limit(limit)
                .to_list(length=limit)
            )
        has_next_page = len(files) > max_results
        if has_next_page:
            files = files[:-1]
        next_offset = offset + len(files) if has_next_page else ""
        total_results = offset + len(files) + (1 if has_next_page else 0)
    else:
        if len(active_models) > 1:
            fetch_limit = offset + max_results
            count_results, find_results = await asyncio.gather(
                asyncio.gather(*(model.count_documents(filter_mongo) for model in active_models)),
                asyncio.gather(
                    *(
                        model.find(filter_mongo)
                        .sort("$natural", -1)
                        .limit(fetch_limit)
                        .to_list(length=fetch_limit)
                        for model in active_models
                    )
                ),
            )
            total_results = sum(count_results)
            merged = []
            for batch in reversed(find_results):
                merged.extend(batch)
            files = merged[offset : offset + max_results]
        else:
            total_results, files = await asyncio.gather(
                Media.count_documents(filter_mongo),
                Media.find(filter_mongo)
                .sort("$natural", -1)
                .skip(offset)
                .limit(max_results)
                .to_list(length=max_results),
            )
        next_offset = offset + len(files)
        if next_offset >= total_results:
            next_offset = ""

    payload = (files, next_offset, total_results)
    _cache_set(cache_key, payload)
    return payload


async def get_bad_files(query, file_type=None):
    query = query.strip()
    if not query:
        return [], 0
    if " " not in query:
        raw_pattern = r"(\b|[\.\+\-_])" + re.escape(query) + r"(\b|[\.\+\-_])"
    else:
        raw_pattern = r".*[\s\.\+\-_]".join(map(re.escape, query.split()))
    try:
        regex = compile_regex(raw_pattern)
    except re.error:
        return [], 0

    if USE_CAPTION_FILTER:
        filter_mongo = {"$or": [{"file_name": regex}, {"caption": regex}]}
    else:
        filter_mongo = {"file_name": regex}
    if file_type:
        filter_mongo["file_type"] = file_type

    active_models = get_active_media_models()
    results = await asyncio.gather(
        *(model.find(filter_mongo).sort("$natural", -1).to_list(300) for model in active_models)
    )
    files: list = []
    for batch in reversed(results):
        files.extend(batch)
    files = files[:300]
    return files, len(files)


_FILE_DETAILS_CACHE = LimitedDict(maxsize=500)


async def get_file_details(query):
    if not query:
        return []
    if query in _FILE_DETAILS_CACHE:
        return _FILE_DETAILS_CACHE[query]
    flt = {"file_id": query}
    active_models = get_active_media_models()
    results = await asyncio.gather(
        *(model.find(flt).to_list(length=1) for model in active_models)
    )
    for filedetails in results:
        if filedetails:
            _FILE_DETAILS_CACHE[query] = filedetails
            return filedetails
    return []


def encode_file_id(s: bytes) -> str:
    r = b""
    n = 0
    for i in s + bytes([22]) + bytes([4]):
        if i == 0:
            n += 1
        else:
            if n:
                r += b"\x00" + bytes([n])
                n = 0
            r += bytes([i])
    return base64.urlsafe_b64encode(r).decode().rstrip("=")


def encode_file_ref(file_ref: bytes) -> str:
    return base64.urlsafe_b64encode(file_ref).decode().rstrip("=")


def unpack_new_file_id(new_file_id):
    """Return file_id, file_ref"""
    decoded = FileId.decode(new_file_id)
    file_id = encode_file_id(
        pack(
            "<iiqq",
            int(decoded.file_type),
            decoded.dc_id,
            decoded.media_id,
            decoded.access_hash,
        )
    )
    file_ref = encode_file_ref(decoded.file_reference)
    return file_id, file_ref


async def dreamxbotz_fetch_media(limit: int) -> List[dict]:
    try:
        target = Media
        if MULTIPLE_DB:
            db1_size = await check_db_size(db, "primary")
            if db1_size >= DB_SIZE_LIMIT_MB:
                if SECOND_DB and TRIPLE_DB:
                    db2_size = await check_db_size(db2, "secondary")
                    target = Media3 if db2_size >= DB_SIZE_LIMIT_MB else Media2
                elif SECOND_DB:
                    target = Media2
        cursor = target.find().sort("$natural", -1).limit(limit)
        return await cursor.to_list(length=limit)
    except Exception as e:
        logger.error("Error in dreamxbotz_fetch_media: %s", e)
        return []


async def dreamxbotz_clean_title(filename: str, is_series: bool = False) -> str:
    try:
        year_match = re.search(r"^(.*?(\d{4}|\(\d{4}\)))", filename, re.IGNORECASE)
        if year_match:
            title = year_match.group(1).replace("(", "").replace(")", "")
            return (
                re.sub(
                    r"(?:@[^ \n\r\t.,:;!?()\[\]{}<>\\\/\"'=_%]+|[._\-\[\]@()]+)",
                    " ",
                    title,
                )
                .strip()
                .title()
            )
        if is_series:
            season_match = re.search(
                r"(.*?)(?:S(\d{1,2})|Season\s*(\d+)|Season(\d+))(?:\s*Combined)?",
                filename,
                re.IGNORECASE,
            )
            if season_match:
                title = season_match.group(1).strip()
                season = (
                    season_match.group(2)
                    or season_match.group(3)
                    or season_match.group(4)
                )
                title = (
                    re.sub(
                        r"(?:@[^ \n\r\t.,:;!?()\[\]{}<>\\\/\"'=_%]+|[._\-\[\]@()]+)",
                        " ",
                        title,
                    )
                    .strip()
                    .title()
                )
                return f"{title} S{int(season):02}"
        return (
            re.sub(
                r"(?:@[^ \n\r\t.,:;!?()\[\]{}<>\\\/\"'=_%]+|[._\-\[\]@()]+)",
                " ",
                filename,
            )
            .strip()
            .title()
        )
    except Exception as e:
        logger.error("Error in dreamxbotz_clean_title: %s", e)
        return filename


async def dreamxbotz_get_movies(limit: int = 20) -> List[str]:
    try:
        cursor = await dreamxbotz_fetch_media(limit * 2)
        results = set()
        pattern = r"(?:s\d{1,2}|season\s*\d+|season\d+)(?:\s*combined)?(?:e\d{1,2}|episode\s*\d+)?\b"
        for file in cursor:
            file_name = getattr(file, "file_name", "")
            if not re.search(pattern, file_name, re.IGNORECASE):
                title = await dreamxbotz_clean_title(file_name)
                results.add(title)
            if len(results) >= limit:
                break
        return sorted(list(results))[:limit]
    except Exception as e:
        logger.error("Error in dreamxbotz_get_movies: %s", e)
        return []


async def dreamxbotz_get_series(limit: int = 30) -> Dict[str, List[int]]:
    try:
        cursor = await dreamxbotz_fetch_media(limit * 5)
        grouped = defaultdict(list)
        pattern = r"(.*?)(?:S(\d{1,2})|Season\s*(\d+)|Season(\d+))(?:\s*Combined)?(?:E(\d{1,2})|Episode\s*(\d+))?\b"
        for file in cursor:
            file_name = getattr(file, "file_name", "")
            match = re.search(pattern, file_name, re.IGNORECASE)
            if match:
                title = await dreamxbotz_clean_title(match.group(1), is_series=True)
                season = int(match.group(2) or match.group(3) or match.group(4))
                grouped[title].append(season)
        return {
            title: sorted(set(seasons))[:10]
            for title, seasons in grouped.items()
            if seasons
        }
    except Exception as e:
        logger.error("Error in dreamxbotz_get_series: %s", e)
        return []
