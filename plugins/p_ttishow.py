import logging
import asyncio
import psutil
from time import time
from pyrogram import Client, filters, enums
from pyrogram.types import LinkPreviewOptions, InlineKeyboardButton, InlineKeyboardMarkup
from pyrogram.errors.exceptions.bad_request_400 import MessageTooLong, PeerIdInvalid
from pyrogram.errors import ChatAdminRequired
from info import ADMINS, MULTIPLE_DB, SECOND_DB, TRIPLE_DB, LOG_CHANNEL, OWNER_LNK, MELCOW_PHOTO
from database.users_chats_db import db
from database.ia_filterdb import (
    Media,
    Media2,
    Media3,
    db as db_stats,
    db2 as db2_stats,
    db3 as db3_stats,
    client as mongo_client,
    client2 as mongo_client2,
    client3 as mongo_client3,
)
from utils import get_size, temp, get_settings, get_readable_time
from Script import script
from bot import botStartTime

logger = logging.getLogger(__name__)

"""-----------------------------------------https://t.me/dreamxbotz--------------------------------------"""

@Client.on_message(filters.new_chat_members & filters.group)
async def save_group(client, message):
    dreamx_check = [u.id for u in message.new_chat_members]
    if temp.ME in dreamx_check:
        if not await db.get_chat(message.chat.id):
            total=await client.get_chat_members_count(message.chat.id)
            dreamx_botz = message.from_user.mention if message.from_user else "Anonymous" 
            await client.send_message(LOG_CHANNEL, script.LOG_TEXT_G.format(message.chat.title, message.chat.id, total, dreamx_botz))       
            await db.add_chat(message.chat.id, message.chat.title)
        if message.chat.id in temp.BANNED_CHATS:

            buttons = [[InlineKeyboardButton('📌 ᴄᴏɴᴛᴀᴄᴛ ꜱᴜᴘᴘᴏʀᴛ 📌', url=OWNER_LNK)]]
            reply_markup=InlineKeyboardMarkup(buttons)
            k = await message.reply(text=script.CHAT_RESTRICTED_TXT, reply_markup=reply_markup)
            try:
                await k.pin()
            except Exception:
                pass
            await client.leave_chat(message.chat.id)
            return
        buttons = [[
                    InlineKeyboardButton("👩‍🌾 Bot Owner 👩‍🌾", url=OWNER_LNK)
                  ]]
        reply_markup=InlineKeyboardMarkup(buttons)
        await message.reply_text(
            text=script.BOT_ADD_TXT.format(message.chat.title),
            reply_markup=reply_markup)
        try:
            if message.from_user:
                await db.connect_group(message.chat.id, message.from_user.id)
        except Exception as e:
            logger.error(f"DB error connecting group: {e}")
    else:
        settings = await get_settings(message.chat.id)

        if settings.get("welcome"):
            for u in message.new_chat_members:
                if temp.MELCOW.get('welcome'):
                    try:
                        await temp.MELCOW['welcome'].delete()
                    except Exception:
                        pass
                try:
                    temp.MELCOW['welcome'] = await message.reply_photo(
                        photo=MELCOW_PHOTO,
                        caption=script.MELCOW_ENG.format(u.mention, message.chat.title),
                        reply_markup=InlineKeyboardMarkup([
                                [
                                    InlineKeyboardButton("📌 ᴄᴏɴᴛᴀᴄᴛ ꜱᴜᴘᴘᴏʀᴛ 📌", url=OWNER_LNK)
                                ]]),parse_mode=enums.ParseMode.HTML)
                except Exception as e:
                    logger.error("Welcome photo send failed: %s", e)
        if settings.get("auto_delete"):
            await asyncio.sleep(600)
            try:
                if temp.MELCOW.get('welcome'):
                    await temp.MELCOW['welcome'].delete()
                    temp.MELCOW['welcome'] = None 
            except Exception:
                pass
               
@Client.on_message(filters.command('leave') & filters.user(ADMINS))
async def leave_a_chat(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a chat id')
    chat = message.command[1]
    try:
        chat = int(chat)
    except Exception:
        chat = chat
    try:
        buttons = [[
                  InlineKeyboardButton("📌 ᴄᴏɴᴛᴀᴄᴛ ꜱᴜᴘᴘᴏʀᴛ 📌", url=OWNER_LNK)
                  ]]
        reply_markup=InlineKeyboardMarkup(buttons)
        await client.send_message(
            chat_id=chat,
            text=script.LEAVE_CHAT_TXT,
            reply_markup=reply_markup,
        )

        await client.leave_chat(chat)
        await message.reply(f"left the chat `{chat}`")
    except Exception as e:
        await message.reply(f'Error - {e}')

@Client.on_message(filters.command('disable') & filters.user(ADMINS))
async def disable_chat(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a chat id')
    r = message.text.split(None)
    if len(r) > 2:
        reason = message.text.split(None, 2)[2]
        chat = message.text.split(None, 2)[1]
    else:
        chat = message.command[1]
        reason = "No reason Provided"
    try:
        chat_ = int(chat)
    except Exception:
        return await message.reply('Give Me A Valid Chat ID')
    cha_t = await db.get_chat(int(chat_))
    if not cha_t:
        return await message.reply("Chat Not Found In DB")
    if cha_t['is_disabled']:
        return await message.reply(f"This chat is already disabled:\nReason-<code> {cha_t['reason']} </code>")
    await db.disable_chat(int(chat_), reason)
    if int(chat_) not in temp.BANNED_CHATS:
        temp.BANNED_CHATS.add(int(chat_))
    await message.reply('Chat Successfully Disabled')
    try:
        buttons = [[
            InlineKeyboardButton('📌 ᴄᴏɴᴛᴀᴄᴛ ꜱᴜᴘᴘᴏʀᴛ 📌', url=OWNER_LNK)
        ]]
        reply_markup=InlineKeyboardMarkup(buttons)
        await client.send_message(
            chat_id=chat_, 
            text=script.LEAVE_CHAT_TXT + f"\nReason : <code>{reason}</code>",
            reply_markup=reply_markup)
        await client.leave_chat(chat_)
    except Exception as e:
        await message.reply(f"Error - {e}")


@Client.on_message(filters.command('enable') & filters.user(ADMINS))
async def re_enable_chat(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a chat id')
    chat = message.command[1]
    try:
        chat_ = int(chat)
    except Exception:
        return await message.reply('Give Me A Valid Chat ID')
    sts = await db.get_chat(int(chat))
    if not sts:
        return await message.reply("Chat Not Found In DB !")
    if not sts.get('is_disabled'):
        return await message.reply('This chat is not yet disabled.')
    await db.re_enable_chat(int(chat_))
    if int(chat_) in temp.BANNED_CHATS:
        temp.BANNED_CHATS.remove(int(chat_))
    await message.reply("Chat Successfully re-enabled")


async def _cluster_stats(m_client, m_db, m_model):
    db_limit = 512 * 1024 * 1024
    file_count = await m_model.count_documents()
    cur_stats = await m_db.command("dbStats")
    cur_size = cur_stats.get("storageSize", 0) + cur_stats.get("indexSize", 0)
    dbs = await m_client.list_database_names()
    total_size = 0
    for db_name in dbs:
        if db_name in ("admin", "local"):
            continue
        s = await m_client[db_name].command("dbStats")
        total_size += s.get("storageSize", 0) + s.get("indexSize", 0)
    free = max(0, db_limit - total_size)
    return file_count, cur_size, total_size, free


async def _render_stats_text():
    total_users, totl_chats, premium = await asyncio.gather(
        db.total_users_count(),
        db.total_chat_count(),
        db.all_premium_users(),
    )
    uptime = get_readable_time(time() - botStartTime)
    ram = psutil.virtual_memory().percent
    cpu = psutil.cpu_percent()

    if TRIPLE_DB:
        s1, s2, s3 = await asyncio.gather(
            _cluster_stats(mongo_client, db_stats, Media),
            _cluster_stats(mongo_client2, db2_stats, Media2),
            _cluster_stats(mongo_client3, db3_stats, Media3),
        )
        total_files = int(s1[0]) + int(s2[0]) + int(s3[0])
        return script.TRIPLE_STATUS_TXT.format(
            total_users, totl_chats, premium,
            s1[0], get_size(s1[1]), get_size(s1[2]), get_size(s1[3]),
            s2[0], get_size(s2[1]), get_size(s2[2]), get_size(s2[3]),
            s3[0], get_size(s3[1]), get_size(s3[2]), get_size(s3[3]),
            uptime, ram, cpu, total_files,
        )

    if SECOND_DB:
        s1, s2 = await asyncio.gather(
            _cluster_stats(mongo_client, db_stats, Media),
            _cluster_stats(mongo_client2, db2_stats, Media2),
        )
        return script.MULTI_STATUS_TXT.format(
            total_users, totl_chats, premium,
            s1[0], get_size(s1[1]), get_size(s1[2]), get_size(s1[3]),
            s2[0], get_size(s2[1]), get_size(s2[2]), get_size(s2[3]),
            uptime, ram, cpu, int(s1[0]) + int(s2[0]),
        )

    s1 = await _cluster_stats(mongo_client, db_stats, Media)
    return script.STATUS_TXT.format(
        total_users, totl_chats, premium,
        s1[0], get_size(s1[1]), get_size(s1[2]), get_size(s1[3]),
        uptime, ram, cpu,
    )


def _stats_markup():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 REFRESH", callback_data="stats_refresh", style=enums.ButtonStyle.PRIMARY),
            InlineKeyboardButton("✖️ CLOSE", callback_data="close_data", style=enums.ButtonStyle.DANGER),
        ]
    ])


@Client.on_message(filters.command('stats') & filters.user(ADMINS))
async def get_stats(client, message):
    try:
        msg = await message.reply('ᴀᴄᴄᴇꜱꜱɪɴɢ ꜱᴛᴀᴛᴜꜱ ᴅᴇᴛᴀɪʟꜱ...')
        text = await _render_stats_text()
        await msg.edit(text, reply_markup=_stats_markup())
    except Exception as e:
        logger.error("Error In stats: %s", e)


@Client.on_callback_query(filters.regex(r"^stats_refresh$"))
async def stats_refresh_cb(client, query):
    if query.from_user.id not in ADMINS:
        return await query.answer("Admin only!", show_alert=True)
    try:
        await query.answer("Refreshing...")
        text = await _render_stats_text()
        await query.message.edit_text(text, reply_markup=_stats_markup())
    except Exception as e:
        logger.error("Error refreshing stats: %s", e)        

@Client.on_message(filters.command('invite') & filters.user(ADMINS))
async def gen_invite(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a chat id')
    chat = message.command[1]
    try:
        chat = int(chat)
    except Exception:
        return await message.reply('Give Me A Valid Chat ID')
    try:
        link = await client.create_chat_invite_link(chat)
    except ChatAdminRequired:
        return await message.reply("Invite Link Generation Failed, I do not have sufficient rights.")
    except Exception as e:
        return await message.reply(f'Error {e}')
    await message.reply(f'Here is your Invite Link {link.invite_link}')

@Client.on_message(filters.command('ban') & filters.user(ADMINS))
async def ban_a_user(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a user id / username')
    r = message.text.split(None)
    if len(r) > 2:
        reason = message.text.split(None, 2)[2]
        chat = message.text.split(None, 2)[1]
    else:
        chat = message.command[1]
        reason = "No reason Provided"
    try:
        chat = int(chat)
    except Exception:
        pass
    try:
        k = await client.get_users(chat)
    except PeerIdInvalid:
        return await message.reply("This is an invalid user, make sure I have met him before.")
    except IndexError:
        return await message.reply("This might be a channel, make sure its a user.")
    except Exception as e:
        return await message.reply(f'Error - {e}')
    else:
        if str(k.id) in {str(admin) for admin in ADMINS}:
            return await message.reply(f"Nice try 😏 {k.mention} is my admin. Boss ko ban nahi kar sakta!")
        jar = await db.get_ban_status(k.id)
        if jar['is_banned']:
            return await message.reply(f"{k.mention} is already banned\nReason: {jar['ban_reason']}")
        await db.ban_user(k.id, reason)
        if k.id not in temp.BANNED_USERS:
            temp.BANNED_USERS.add(k.id)
        await message.reply(f"Successfully banned {k.mention}")


    
@Client.on_message(filters.command('unban') & filters.user(ADMINS))
async def unban_a_user(client, message):
    if len(message.command) == 1:
        return await message.reply('Give me a user id / username')
    chat = message.command[1]
    try:
        chat = int(chat)
    except Exception:
        pass
    try:
        k = await client.get_users(chat)
    except PeerIdInvalid:
        return await message.reply("This is an invalid user, make sure I have met him before.")
    except IndexError:
        return await message.reply("This might be a channel, make sure its a user.")
    except Exception as e:
        return await message.reply(f'Error - {e}')
    else:
        jar = await db.get_ban_status(k.id)
        if not jar['is_banned']:
            return await message.reply(f"{k.mention} is not yet banned.")
        await db.remove_ban(k.id)
        if k.id in temp.BANNED_USERS:
            temp.BANNED_USERS.remove(k.id)
        await message.reply(f"Successfully unbanned {k.mention}")


    
@Client.on_message(filters.command('users') & filters.user(ADMINS))
async def list_users(client, message):
    dreamxbotz = await message.reply('Getting List Of Users')
    users = await db.get_all_users()
    out = "Users Saved In DB Are:\n\n"
    async for user in users:
        out += f"<a href=tg://user?id={user['id']}>{user['name']}</a>"
        if user['ban_status']['is_banned']:
            out += '( Banned User )'
        out += '\n'
    try:
        await dreamxbotz.edit_text(out)
    except MessageTooLong:
        with open('users.txt', 'w+', encoding='utf-8') as outfile:
            outfile.write(out)
        await message.reply_document('users.txt', caption="List Of Users")

@Client.on_message(filters.command('chats') & filters.user(ADMINS))
async def list_chats(client, message):
    dreamxbotz = await message.reply('Getting List Of chats')
    chats = await db.get_all_chats()
    out = "Chats Saved In DB Are:\n\n"
    async for chat in chats:
        out += f"**Title:** `{chat['title']}`\n**- ID:** `{chat['id']}`"
        if chat['chat_status']['is_disabled']:
            out += '( Disabled Chat )'
        out += '\n'
    try:
        await dreamxbotz.edit_text(out)
    except MessageTooLong:
        with open('chats.txt', 'w+', encoding='utf-8') as outfile:
            outfile.write(out)
        await message.reply_document('chats.txt', caption="List Of Chats")


@Client.on_message(filters.command('group_cmd'))
async def group_commands(client, message):
    await message.reply_text(script.GROUP_CMD, link_preview_options=LinkPreviewOptions(is_disabled=True))

@Client.on_message(filters.command('admin_cmd') & filters.user(ADMINS))
async def admin_commands(client, message):
    await message.reply_text(script.ADMIN_CMD, link_preview_options=LinkPreviewOptions(is_disabled=True))
    
