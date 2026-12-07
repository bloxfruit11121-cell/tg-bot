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

# --- Environment Variables ဖတ်ခြင်း ---
API_ID = int(os.getenv("API_ID"))
API_HASH = os.getenv("API_HASH")
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))

USERBOTS = {}
CONFIG = {"sources": [], "target": None, "limit": 50, "delay": 30}
is_running = False
ADDED_MEMBERS = []
pending_logins = {}

def save_added_members():
    with open("added_members.json", "w", encoding="utf-8") as f:
        json.dump(ADDED_MEMBERS, f, ensure_ascii=False, indent=4)

# --- Join Function ---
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

# --- Add Members Function ---
async def add_members_with_client(client, client_name, source_links, target_link, limit, delay_time, reply_message):
    try:
        target_entity = await client.get_entity(target_link)
        added_users = set()
        success_count = 0
        fail_count = 0
        
        await reply_message.edit_text(f"🔍 {client_name} is processing sources...")
        
        for source_link in source_links:
            if not is_running: break
            try:
                source_entity = await client.get_entity(source_link)
                async for message in client.iter_messages(source_entity, limit=limit * 3):
                    if not is_running: break
                    if not message.sender_id: continue
                    if success_count >= limit: break

                    try:
                        user = await client.get_entity(message.sender_id)
                        if user.bot or user.deleted or user.is_self or user.id in added_users:
                            continue

                        if not user.username:
                            try:
                                await client(AddContactRequest(
                                    id=user.id, first_name=user.first_name or "No Name", last_name=user.last_name or "", phone="", add_phone_privacy_exception=False
                                ))
                            except: pass

                        try:
                            await client(functions.channels.InviteToChannelRequest(channel=target_entity, users=[user]))
                            added_users.add(user.id)
                            success_count += 1
                            
                            username = f"@{user.username}" if user.username else "No Username (Contact)"
                            
                            ADDED_MEMBERS.append({"id": user.id, "name": user.first_name, "username": user.username if user.username else None, "added_by": client_name})
                            save_added_members()

                            status_text = (f"📥 Progress: {success_count}/{limit} (by {client_name})\n"
                                           f"✅ Last Added: {user.first_name} ({username})\n"
                                           f"⏱️ Waiting {delay_time}s...")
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
                    except Exception:
                        fail_count += 1
                        continue
            except Exception as e:
                print(f"Error reading source {source_link}: {e}")
                continue
                
        await reply_message.edit_text(f"🏁 {client_name} Finished!\n✅ Added: {success_count}\n❌ Failed: {fail_count}")
        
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

    await reply_message.edit_text(f"🚀 Starting Multi-Userbot Process...\n🎯 Target: {target_link}")
    
    tasks = []
    for name, client in USERBOTS.items():
        tasks.append(add_members_with_client(client, name, source_links, target_link, limit, delay_time, reply_message))
    
    await asyncio.gather(*tasks)
    
    if is_running:
        await reply_message.edit_text("🏁 All Userbots Finished!")
        is_running = False

# --- Commands ---

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 **Commands** -\n"
        "`/bulk_login <phone1, phone2...>` - ဖုန်းနံပါတ်များ တစ်ခါတည်းထည့်ရန်\n"
        "`/bulk_code <otp1, otp2...>` - OTP များ တစ်ခါတည်းရိုက်ရန်\n"
        "`/login <phone>` - အကောင့်တစ်ခုချင်း ဝင်ရန်\n"
        "`/code <otp>` - OTP ရိုက်ရန်\n"
        "`/join <link>` - Source Group ထဲ ဝင်ခိုင်းရန်\n"
        "`/target <link>` - Target Group သတ်မှတ်ရန်\n"
        "`/limit <num>` - Limit\n"
        "`/delay <sec>` - Delay\n"
        "`/start_add` - စတင်ရန်\n"
        "`/stop` - ရပ်ရန်\n"
        "`/list_added` - ထည့်ပြီးသား လူစာရင်း\n"
        "`/list_sessions` - Userbot စာရင်း",
        parse_mode='Markdown'
    )

async def bulk_login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        phones_text = " ".join(context.args)
        phones = [p.strip() for p in phones_text.split(',') if p.strip()]
        
        if not phones:
            await update.message.reply_text("ဖုန်းနံပါတ် မပါဝင်ပါဘူး။")
            return

        msg = await update.message.reply_text(f"🔄 ဖုန်းနံပါတ် {len(phones)} ခုအတွက် OTP တောင်းနေပါတယ်...")
        
        success_phones = []
        
        for phone in phones:
            session_name = f"session_{phone[-4:]}"
            if session_name in USERBOTS:
                continue
                
            try:
                client = TelegramClient(session_name, API_ID, API_HASH)
                await client.connect()
                sent_code = await client.send_code_request(phone)
                
                pending_logins[phone] = {
                    "session_name": session_name,
                    "client": client,
                    "phone_code_hash": sent_code.phone_code_hash
                }
                success_phones.append(phone)
                await asyncio.sleep(3)
            except Exception as e:
                print(f"Error sending code to {phone}: {e}")
                
        if success_phones:
            await msg.edit_text(
                f"✅ OTP တောင်းပြီးပါပြီ (အောင်မြင်တဲ့ ဖုန်း - {len(success_phones)} ခု)။\n"
                f"OTP တွေ ဝင်လာရင် အောက်ပါအတိုင်း ရိုက်ပါ -\n"
                f"`/bulk_code OTP1, OTP2, OTP3`", 
                parse_mode='Markdown'
            )
        else:
            await msg.edit_text("❌ OTP တောင်းလို့မရပါဘူး။ ဖုန်းနံပါတ် ပြန်စစ်ပါ။")
            
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def bulk_code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not pending_logins:
        await update.message.reply_text("OTP စောင့်နေတဲ့ ဖုန်းနံပါတ် မရှိပါဘူး။")
        return
        
    try:
        codes_text = " ".join(context.args)
        codes = [c.strip() for c in codes_text.split(',') if c.strip()]
        
        pending_phones = list(pending_logins.keys())
        
        if len(codes) != len(pending_phones):
            await update.message.reply_text(f"⚠️ OTP အရေအတွက် ({len(codes)}) နဲ့ ဖုန်းနံပါတ် အရေအတွက် ({len(pending_phones)}) မကိုက်ညီပါဘူး။")
            return

        msg = await update.message.reply_text("🔄 အကောင့်တွေ Login ဝင်နေပါတယ်...")
        
        success_count = 0
        error_msgs = []
        
        for i, phone in enumerate(pending_phones):
            code = codes[i]
            data = pending_logins[phone]
            client = data["client"]
            session_name = data["session_name"]
            
            try:
                await client.sign_in(phone, code, phone_code_hash=data["phone_code_hash"])
                me = await client.get_me()
                USERBOTS[session_name] = client
                success_count += 1
                del pending_logins[phone]
            except errors.SessionPasswordNeededError:
                error_msgs.append(f"{phone}: 2FA လိုအပ်နေပါတယ်။")
            except Exception as e:
                error_msgs.append(f"{phone}: {str(e)}")
                
        status_text = f"✅ အကောင့် {success_count} ခု Login ဝင်ပြီးပါပြီ။"
        if error_msgs:
            status_text += "\n\n⚠️ Error များ -\n" + "\n".join(error_msgs)
            
        await msg.edit_text(status_text)
        
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

async def login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        phone_number = context.args[0]
        session_name = f"session_{phone_number[-4:]}"
        
        if session_name in USERBOTS:
            await update.message.reply_text("⚠️ ဒီဖုန်းနံပါတ်နဲ့ Session ရှိပြီးသားပါ။")
            return
            
        await update.message.reply_text(f"🔄 `{phone_number}` အတွက် ချိတ်ဆက်နေပါတယ်...\nOTP ပို့ပြီးရင် `/code <otp>` နဲ့ ရိုက်ထည့်ပါ။", parse_mode='Markdown')
        
        client = TelegramClient(session_name, API_ID, API_HASH)
        await client.connect()
        
        sent_code = await client.send_code_request(phone_number)
        pending_logins[session_name] = {"client": client, "phone": phone_number, "phone_code_hash": sent_code.phone_code_hash}
        
    except IndexError:
        await update.message.reply_text("ပုံစံမှားနေပါတယ်။ `/login +959xxxxxxxxx`")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}\nခဏစောင့်ပြီး ပြန်စမ်းပါ။")

async def code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not pending_logins:
        await update.message.reply_text("OTP စောင့်နေတဲ့ Session မရှိပါဘူး။")
        return
    try:
        code = context.args[0]
        session_name = list(pending_logins.keys())[-1]
        data = pending_logins[session_name]
        client = data["client"]
        
        await client.sign_in(data["phone"], code, phone_code_hash=data["phone_code_hash"])
        me = await client.get_me()
        USERBOTS[session_name] = client
        del pending_logins[session_name]
        
        await update.message.reply_text(f"✅ Login အောင်မြင်ပါတယ်။\nUser: {me.first_name} (@{me.username})\nSession `{session_name}` ထည့်ပြီးပါပြီ။", parse_mode='Markdown')
    except errors.SessionPasswordNeededError:
        await update.message.reply_text("🔐 2FA Password လိုအပ်ပါတယ်။")
    except Exception as e:
        await update.message.reply_text(f"❌ OTP မှားနေပါတယ် (သို့) Error: {e}")

async def join_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        link = context.args[0]
        if not USERBOTS:
            await update.message.reply_text("❌ Userbot မရှိသေးပါ။ `/login` နဲ့ အရင်ထည့်ပါ။")
            return
        msg = await update.message.reply_text(f"🔄 Userbots တွေ Source Group ထဲ ဝင်နေပါတယ်...")
        
        success_count = 0
        error_msgs = []
        
        for name, client in USERBOTS.items():
            success, info = await join_group_link(client, link)
            if success:
                success_count += 1
            else:
                error_msgs.append(f"❌ **{name}**: {info}")
                
        if success_count > 0 and link not in CONFIG["sources"]:
            CONFIG["sources"].append(link)
            
        status_text = f"✅ Userbot {success_count} ခု Source ထဲ ဝင်ပြီးပါပြီ။\nSource: `{link}`"
        if error_msgs:
            status_text += "\n\n⚠️ **မဝင်နိုင်တဲ့ အကောင့်များ -**\n" + "\n".join(error_msgs)
            
        await msg.edit_text(status_text, parse_mode='Markdown')
    except IndexError:
        await update.message.reply_text("ပုံစံမှားနေပါတယ်။ `/join https://t.me/+link`")

async def target_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        link = context.args[0]
        CONFIG["target"] = link
        if not USERBOTS:
            await update.message.reply_text(f"✅ Target သတ်မှတ်ပြီးပါပြီ (Userbot မရှိသေးပါ)။")
            return
        msg = await update.message.reply_text("🔄 Userbots တွေ Target Group ထဲ အလိုအလျောက် ဝင်နေပါတယ်...")
        
        success_count = 0
        error_msgs = []
        
        for name, client in USERBOTS.items():
            success, info = await join_group_link(client, link)
            if success:
                success_count += 1
            else:
                error_msgs.append(f"❌ **{name}**: {info}")
                
        status_text = f"✅ Target သတ်မှတ်ပြီး၊ Userbot {success_count} ခု ဝင်ပြီးပါပြီ။\nTarget: `{link}`"
        if error_msgs:
            status_text += "\n\n⚠️ **မဝင်နိုင်တဲ့ အကောင့်များ -**\n" + "\n".join(error_msgs)
            
        await msg.edit_text(status_text, parse_mode='Markdown')
    except IndexError:
        await update.message.reply_text("`/target https://t.me/+link`")

async def list_sessions_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not USERBOTS:
        await update.message.reply_text("Userbot မရှိသေးပါ။")
        return
    text = "📋 **လက်ရှိ Userbots** -\n"
    for name in USERBOTS.keys():
        text += f"• `{name}`\n"
    await update.message.reply_text(text, parse_mode='Markdown')

async def list_added_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    if not ADDED_MEMBERS:
        await update.message.reply_text("ထည့်ထားတဲ့ လူစာရင်း မရှိသေးပါဘူး။")
        return
    text = f"📋 **ထည့်ပြီးသား လူစာရင်း (နောက်ဆုံး ၅၀ ယောက်)** -\n\n"
    for i, user in enumerate(ADDED_MEMBERS[-50:], 1):
        username = f"@{user['username']}" if user['username'] else "No Username"
        text += f"{i}. {user['name']} ({username}) - by {user['added_by']}\n"
    if len(ADDED_MEMBERS) > 50:
        text += f"\n... စုစုပေါင်း {len(ADDED_MEMBERS)} ယောက် ရှိပါတယ်။"
    await update.message.reply_text(text, parse_mode='Markdown')

async def clear_added_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global ADDED_MEMBERS
    if update.effective_user.id != ADMIN_ID: return
    ADDED_MEMBERS = []
    save_added_members()
    await update.message.reply_text("🗑️ ထည့်ပြီးသား လူစာရင်းကို ရှင်းလိုက်ပါပြီ။")

async def limit_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        CONFIG["limit"] = int(context.args[0])
        await update.message.reply_text(f"✅ Limit: {CONFIG['limit']}")
    except (IndexError, ValueError):
        await update.message.reply_text("`/limit 50`")

async def delay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    try:
        CONFIG["delay"] = int(context.args[0])
        await update.message.reply_text(f"✅ Delay: {CONFIG['delay']}s")
    except (IndexError, ValueError):
        await update.message.reply_text("`/delay 30`")

async def start_add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running
    if update.effective_user.id != ADMIN_ID: return
    if is_running:
        await update.message.reply_text("⚠️ လုပ်ဆောင်နေဆဲ။ `/stop` သုံးပါ။")
        return
    reply_msg = await update.message.reply_text("🚀 Starting...")
    asyncio.create_task(process_and_add(reply_msg))

async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_running
    if update.effective_user.id != ADMIN_ID: return
    if is_running:
        is_running = False
        await update.message.reply_text("🛑 Stopping all userbots...")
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
