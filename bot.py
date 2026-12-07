import os
import asyncio
import random
import json
from telethon import TelegramClient, functions, errors
from telethon.tl.functions.contacts import AddContactRequest
from telethon.tl.functions.messages import ImportChatInviteRequest
from telethon.tl.functions.channels import JoinChannelRequest
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

API_ID = int(os.getenv("API_ID"))
API_HASH = os.getenv("API_HASH")
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))

USERBOTS = {}
CONFIG = {"sources": [], "target": None, "limit": 50, "delay": 30}
is_running = False
ADDED_MEMBERS = []
pending_logins = {}
SCANNED_USERS = set() # Scan လုပ်ထားတဲ့သူတွေကို မှတ်ထားမယ်

def save_added_members():
    with open("added_members.json", "w", encoding="utf-8") as f:
        json.dump(ADDED_MEMBERS, f, ensure_ascii=False, indent=4)

async def join_group_link(client, link):
    try:
        if "t.me/+" in link or "joinchat/" in link:
            invite_hash = link.split("+")[-1] if "t.me/+" in link else link.split("joinchat/")[-1]
            await client(ImportChatInviteRequest(invite_hash))
            return True, "Joined via Private Link"
        else:
            await client(JoinChannelRequest(channel=link))
            return True, "Joined via Public Link"
    except errors.UserAlreadyParticipantError:
        return True, "Already Joined"
    except errors.rpcerrorlist.InviteHashExpiredError:
        return False, "Invite Link သက်တမ်းကုန်သွားပါပြီ။"
    except errors.rpcerrorlist.InviteHashInvalidError:
        return False, "Invite Link မမှန်ကန်ပါဘူး။"
    except Exception as e:
        return False, str(e)

# --- Scan လုပ်တဲ့ Function ---
async def scan_source_messages(client, source_link, reply_message):
    found_users = []
    try:
        source_entity = await client.get_entity(source_link)
        await reply_message.edit_text(f"🔍 Scanning messages from `{source_link}`... (ခဏစောင့်ပါ)")
        
        # Scan လုပ်မယ့် ပမာဏ (ဥပမာ - ၁၀၀၀ ခု)
        async for message in client.iter_messages(source_entity, limit=1000):
            if not message.sender_id: continue
            
            try:
                user = await client.get_entity(message.sender_id)
                if user.bot or user.deleted or user.is_self: # Bot message တွေကို ကျော်မယ်
                    continue
                    
                if user.id not in SCANNED_USERS:
                    SCANNED_USERS.add(user.id)
                    found_users.append(user)
            except Exception:
                continue
                
        return found_users
    except Exception as e:
        print(f"Scan error: {e}")
        return []

# --- Target Group ထဲက လူဦးရေကို စစ်တဲ့ Function ---
async def get_target_member_count(client, target_link):
    try:
        target_entity = await client.get_entity(target_link)
        full_info = await client(functions.channels.GetFullChannelRequest(channel=target_entity))
        return full_info.full_chat.participants_count
    except Exception:
        return 0

async def add_members_with_client(client, client_name, source_links, target_link, limit, delay_time, reply_message):
    try:
        target_entity = await client.get_entity(target_link)
        added_users = set()
        success_count = 0
        fail_count = 0
        
        # Target Group ရဲ့ လက်ရှိ လူဦးရေ
        current_members = await get_target_member_count(client, target_link)
        
        await reply_message.edit_text(f"🔍 {client_name} is starting...\nTarget လက်ရှိလူဦးရေ - {current_members}")
        
        for source_link in source_links:
            if not is_running: break
            
            # ၁။ Source ကို Scan လုပ်မယ်
            scanned_users = await scan_source_messages(client, source_link, reply_message)
            
            scan_text = (f"📊 Scan ရလဒ် -\n"
                         f"Scan မိတဲ့ လူဦးရေ - {len(scanned_users)} ယောက်\n"
                         f"Target လက်ရှိလူဦးရေ - {current_members} ယောက်\n"
                         f"ထပ်ထည့်ရန် ကျန်ရှိသေးတဲ့ ပမာဏ - {limit} ယောက်\n\n"
                         f"⏳ စတင်ထည့်သွင်းနေပါပြီ...")
            await reply_message.edit_text(scan_text)
            
            # ၂။ Scan မိတဲ့လူတွေကို ထည့်မယ်
            for user in scanned_users:
                if not is_running: break
                if success_count >= limit: break
                
                if user.id in added_users: continue

                try:
                    if not user.username:
                        try:
                            await client(AddContactRequest(
                                id=user.id, first_name=user.first_name or "No Name", last_name=user.last_name or "", phone="", add_phone_privacy_exception=False
                            ))
                        except: pass

                    await client(functions.channels.InviteToChannelRequest(channel=target_entity, users=[user]))
                    added_users.add(user.id)
                    success_count += 1
                    current_members += 1
                    
                    username = f"@{user.username}" if user.username else "No Username"
                    
                    # အခြေအနေပြမယ်
                    status_text = (f"📥 Added: {success_count}/{limit} (by {client_name})\n"
                                   f"✅ Last: {user.first_name} ({username})\n"
                                   f"👥 Target လူဦးရေ - {current_members}\n"
                                   f"⏱️ နောက်တစ်ယောက်ထည့်ရန် {delay_time}s စောင့်မယ်...")
                    await reply_message.edit_text(status_text)
                    
                    await asyncio.sleep(delay_time)

                except errors.UserPrivacyRestrictedError:
                    fail_count += 1
                    continue
                except errors.FloodWaitError as e:
                    await reply_message.edit_text(f"⚠️ {client_name} Flood Wait: {e.seconds}s...")
                    await asyncio.sleep(e.seconds + 10)
                except Exception:
                    fail_count += 1
                    continue
                
        final_text = (f"🏁 {client_name} Finished!\n"
                      f"✅ ထည့်ပြီး - {success_count} ယောက်\n"
                      f"❌ မဝင်သူ - {fail_count} ယောက်\n"
                      f"👥 Target လက်ရှိလူဦးရေ - {current_members} ယောက်")
        await reply_message.edit_text(final_text)
        
    except Exception as e:
        await reply_message.edit_text(f"❌ Error in {client_name}: {e}")

async def process_and_add(reply_message):
    global is_running
    is_running = True
    
    source_links = CONFIG["sources"]
    target_link = CONFIG["target"]
    limit = CONFIG["limit"]
    delay_time = CONFIG["delay"]

    if not source_links or not target_link:
        await reply_message.edit_text("❌ Source နဲ့ Target ကို အရင် သတ်မှတ်ပါဦး။")
        is_running = False
        return

    if not USERBOTS:
        await reply_message.edit_text("❌ Userbot မရှိပါဘူး။ `/bulk_login` နဲ့ အရင်ထည့်ပါ။")
        is_running = False
        return

    tasks = []
    for name, client in USERBOTS.items():
        tasks.append(add_members_with_client(client, name, source_links, target_link, limit, delay_time, reply_message))
    
    await asyncio.gather(*tasks)
    
    if is_running:
        await reply_message.edit_text("🏁 All Userbots Finished!")
        is_running = False

# --- Commands (အရင်ကအတိုင်း) ---
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 **Commands** -\n"
        "`/bulk_login <phone1, phone2...>` - ဖုန်းနံပါတ်များ တစ်ခါတည်းထည့်ရန်\n"
        "`/bulk_code <otp1, otp2...>` - OTP များ တစ်ခါတည်းရိုက်ရန်\n"
        "`/login <phone>` - အကောင့်တစ်ခုချင်း ဝင်ရန်\n"
        "`/code <otp>` - OTP ရိုက်ရန်\n"
        "`/join <link>` - Source Group ထဲ ဝင်ခိုင်းရန်\n"
        "`/target <link>` - Target Group သတ်မှတ်ရန်\n"
        "`/limit <num>` - Limit (ဥပမာ - 50)\n"
        "`/delay <sec>` - Delay (ဥပမာ - 45)\n"
        "`/start_add` - စတင်ရန်\n"
        "`/stop` - ရပ်ရန်\n"
        "`/list_added` - ထည့်ပြီးသား လူစာရင်း",
        parse_mode='Markdown'
    )

# (ကျန်တဲ့ bulk_login, bulk_code, login, code, join, target, list_*, limit, delay, stop တို့က အပေါ်က Code တွေအတိုင်း ထားလိုက်ပါ)
# ဒီနေရာမှာ စာလုံးရေ ကန့်သတ်ချက်ရှိလို့ ကျန်တဲ့ Command တွေကို အောက်မှာ ထည့်ပေးထားပါတယ်။

async def bulk_login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        phones = [p.strip() for p in " ".join(context.args).split(',') if p.strip()]
        msg = await update.message.reply_text(f"🔄 ဖုန်းနံပါတ် {len(phones)} ခုအတွက် OTP တောင်းနေပါတယ်...")
        success_phones = []
        for phone in phones:
            session_name = f"session_{phone[-4:]}"
            if session_name in USERBOTS: continue
            try:
                client = TelegramClient(session_name, API_ID, API_HASH)
                await client.connect()
                sent_code = await client.send_code_request(phone)
                pending_logins[phone] = {"session_name": session_name, "client": client, "phone_code_hash": sent_code.phone_code_hash}
                success_phones.append(phone)
                await asyncio.sleep(3)
            except Exception: pass
        await msg.edit_text(f"✅ OTP တောင်းပြီးပါပြီ။\n`/bulk_code OTP1, OTP2`", parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def bulk_code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        codes = [c.strip() for c in " ".join(context.args).split(',') if c.strip()]
        pending_phones = list(pending_logins.keys())
        if len(codes) != len(pending_phones): return
        
        msg = await update.message.reply_text("🔄 Login ဝင်နေပါတယ်...")
        success_count = 0
        for i, phone in enumerate(pending_phones):
            data = pending_logins[phone]
            try:
                await data["client"].sign_in(phone, codes[i], phone_code_hash=data["phone_code_hash"])
                USERBOTS[data["session_name"]] = data["client"]
                success_count += 1
                del pending_logins[phone]
            except Exception: pass
        await msg.edit_text(f"✅ အကောင့် {success_count} ခု Login ဝင်ပြီးပါပြီ။")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        phone = context.args[0]
        session_name = f"session_{phone[-4:]}"
        await update.message.reply_text(f"🔄 OTP တောင်းနေပါတယ်... `/code <otp>` နဲ့ ရိုက်ပါ။")
        client = TelegramClient(session_name, API_ID, API_HASH)
        await client.connect()
        sent_code = await client.send_code_request(phone)
        pending_logins[session_name] = {"client": client, "phone": phone, "phone_code_hash": sent_code.phone_code_hash}
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not pending_logins: return
    try:
        code = context.args[0]
        session_name = list(pending_logins.keys())[-1]
        data = pending_logins[session_name]
        await data["client"].sign_in(data["phone"], code, phone_code_hash=data["phone_code_hash"])
        USERBOTS[session_name] = data["client"]
        del pending_logins[session_name]
        await update.message.reply_text(f"✅ Login အောင်မြင်ပါတယ်။")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def join_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        link = context.args[0]
        msg = await update.message.reply_text(f"🔄 Userbots တွေ ဝင်နေပါတယ်...")
        success_count = 0
        for name, client in USERBOTS.items():
            success, _ = await join_group_link(client, link)
            if success: success_count += 1
        if success_count > 0 and link not in CONFIG["sources"]:
            CONFIG["sources"].append(link)
        await msg.edit_text(f"✅ Userbot {success_count} ခု ဝင်ပြီးပါပြီ။")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def target_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        link = context.args[0]
        CONFIG["target"] = link
        msg = await update.message.reply_text("🔄 Userbots တွေ Target ထဲ ဝင်နေပါတယ်...")
        success_count = 0
        for name, client in USERBOTS.items():
            success, _ = await join_group_link(client, link)
            if success: success_count += 1
        await msg.edit_text(f"✅ Target သတ်မှတ်ပြီး၊ Userbot {success_count} ခု ဝင်ပြီးပါပြီ။")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def list_sessions_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    text = "📋 **Userbots** -\n" + "\n".join([f"• `{name}`" for name in USERBOTS.keys()])
    await update.message.reply_text(text if USERBOTS else "မရှိပါ။", parse_mode='Markdown')

async def list_added_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not ADDED_MEMBERS: return await update.message.reply_text("မရှိသေးပါ။")
    text = f"📋 **ထည့်ပြီးသား (နောက်ဆုံး ၅၀)** -\n"
    for i, user in enumerate(ADDED_MEMBERS[-50:], 1):
        username = f"@{user['username']}" if user['username'] else "No Username"
        text += f"{i}. {user['name']} ({username}) - by {user['added_by']}\n"
    await update.message.reply_text(text, parse_mode='Markdown')

async def clear_added_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global ADDED_MEMBERS
    if update.effective_user.id != ADMIN_ID: return
    ADDED_MEMBERS = []
    save_added_members()
    await update.message.reply_text("🗑️ ရှင်းလိုက်ပါပြီ။")

async def limit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        CONFIG["limit"] = int(context.args[0])
        await update.message.reply_text(f"✅ Limit: {CONFIG['limit']}")
    except: await update.message.reply_text("`/limit 50`")

async def delay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        CONFIG["delay"] = int(context.args[0])
        await update.message.reply_text(f"✅ Delay: {CONFIG['delay']}s")
    except: await update.message.reply_text("`/delay 30`")

async def start_add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running
    if update.effective_user.id != ADMIN_ID: return
    if is_running: return await update.message.reply_text("⚠️ လုပ်ဆောင်နေဆဲ။ `/stop` သုံးပါ။")
    reply_msg = await update.message.reply_text("🚀 Starting...")
    asyncio.create_task(process_and_add(reply_msg))

async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running
    if update.effective_user.id != ADMIN_ID: return
    if is_running:
        is_running = False
        await update.message.reply_text("🛑 ရပ်လိုက်ပါပြီ။")
    else:
        await update.message.reply_text("လုပ်ဆောင်နေတာ မရှိပါ။")

async def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("bulk_login", bulk_login_cmd))
    app.add_handler(CommandHandler("bulk_code", bulk_code_cmd))
    app.add_handler(CommandHandler("login", login_cmd))
    app.add_handler(CommandHandler("code", code_cmd))
    app.add_handler(CommandHandler("join", join_cmd))
    app.add_handler(CommandHandler("target", target_cmd))
    app.add_handler(CommandHandler("list_sessions", list_sessions_cmd))
    app.add_handler(CommandHandler("list_added", list_added_cmd))
    app.add_handler(CommandHandler("clear_added", clear_added_cmd))
    app.add_handler(CommandHandler("limit", limit_cmd))
    app.add_handler(CommandHandler("delay", delay_cmd))
    app.add_handler(CommandHandler("start_add", start_add_cmd))
    app.add_handler(CommandHandler("stop", stop_cmd))
    
    print("Bot started.")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    await asyncio.Event().wait()

if __name__ == '__main__':
    asyncio.run(main())
