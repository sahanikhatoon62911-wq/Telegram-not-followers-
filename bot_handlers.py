import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import time
import threading
from typing import Dict, Any
from datetime import datetime, timedelta
from database import Database
from website_handlers import (
    TakipciGirHandler, TakipciKraliHandler,
    TakipciZenHandler, TakipciKingHandler,
    TakipciTimeHandler, TakipciBaseHandler,
    CanliTakipciHandler, TakipStarHandler,
    TakipciKutusuHandler, TakipciMxHandler,
    TakipciTimeNetHandler, InstamodaHandler
)
from config import *
import re

class BotHandlers:
    def __init__(self, bot: telebot.TeleBot):
        self.bot = bot
        self.db = Database()
        self.user_states = {}
        self.active_schedulers = {}
        self.user_stop_flags = {}
        self.free_access_enabled = True

        # Ordered list of all 12 website keys (determines service number assignment)
        self.website_order = [
            'takipcigir',
            'takipcikrali',
            'takipcizen',
            'takipciking',
            'takipcitime',
            'takipcibase',
            'canlitakipci',
            'takipstar',
            'takipcikutusu',
            'takipcimx',
            'takipcitime_net',
            'instamoda'
        ]

        # Map service number (1-12) to website key
        self.number_to_website = {i + 1: key for i, key in enumerate(self.website_order)}

        # Map website key to service display name
        self.service_names = {key: f"{i + 1} service" for i, key in enumerate(self.website_order)}

        # Initialize all 12 handlers
        self.handlers = {}
        self.handlers['takipcigir'] = TakipciGirHandler()
        self.handlers['takipcikrali'] = TakipciKraliHandler()
        self.handlers['takipcizen'] = TakipciZenHandler()
        self.handlers['takipciking'] = TakipciKingHandler()
        self.handlers['takipcitime'] = TakipciTimeHandler()
        self.handlers['takipcibase'] = TakipciBaseHandler()
        self.handlers['canlitakipci'] = CanliTakipciHandler()
        self.handlers['takipstar'] = TakipStarHandler()
        self.handlers['takipcikutusu'] = TakipciKutusuHandler()
        self.handlers['takipcimx'] = TakipciMxHandler()
        self.handlers['takipcitime_net'] = TakipciTimeNetHandler()
        self.handlers['instamoda'] = InstamodaHandler()

        self.start_scheduler_thread()
        self.start_bot_access_monitor()
        self.ensure_admin_in_db()

        self.translation_dict = {
            'kredi': 'credit',
            'krediler': 'credits',
            'yetersiz': 'Credit 0 - Please wait for refill',
            'kredi yok': 'Credit 0 - Please wait for refill',
            'takipçi': 'follower',
            'takipçiler': 'followers',
            'gönder': 'send',
            'gönderildi': 'sent',
            'başarısız': 'failed',
            'başarılı': 'successful',
            'hata': 'error',
            'kullanıcı': 'user',
            'şifre': 'password',
            'yanlış': 'wrong',
            'doğru': 'correct',
            'hesap': 'account',
            'hesaplar': 'accounts',
            'oturum': 'session',
            'açıldı': 'opened',
            'kapatıldı': 'closed',
            'bekleniyor': 'waiting',
            'tamamlandı': 'completed',
            'iptal': 'cancelled',
            'devam': 'continue',
            'durdur': 'stop',
            'başlat': 'start'
        }

    def translate_message(self, message: str) -> str:
        if not message:
            return message
        lower_message = message.lower()
        for turkish, english in self.translation_dict.items():
            lower_message = re.sub(r'\b' + turkish + r'\b', english, lower_message)
        turkish_phrases = {
            'yetersiz kredi': 'Credit 0 - Please wait for refill',
            'kredi yok': 'Credit 0 - Please wait for refill',
            'takipçi gönderildi': 'followers sent',
            'gönderme başarısız': 'sending failed',
            'hesap bulunamadı': 'account not found',
            'yanlış şifre': 'wrong password',
            'oturum açılamadı': 'login failed',
            'beklenmeyen hata': 'unexpected error',
            'işlem tamamlandı': 'operation completed',
            'bağlantı hatası': 'connection error'
        }
        for turkish_phrase, english_phrase in turkish_phrases.items():
            lower_message = lower_message.replace(turkish_phrase, english_phrase)
        return lower_message

    def get_service_name(self, website: str, user_id: int = None) -> str:
        return self.service_names.get(website, website)

    def get_service_number(self, website: str) -> int:
        for num, w in self.number_to_website.items():
            if w == website:
                return num
        return 0

    def ensure_admin_in_db(self):
        if not self.db.get_user(ADMIN_CHAT_ID):
            self.db.add_user(ADMIN_CHAT_ID, "admin", "Admin", ROLE_ADMIN)
            self.db.add_admin(ADMIN_CHAT_ID, ADMIN_CHAT_ID)

    def send_error_to_admin(self, error_message: str, context: str = ""):
        try:
            full_message = f"Error: {error_message}"
            if context:
                full_message += f"\nContext: {context}"
            self.bot.send_message(ADMIN_CHAT_ID, full_message)
        except Exception:
            pass

    def start_scheduler_thread(self):
        def scheduler_worker():
            while True:
                try:
                    current_time = datetime.now()
                    tasks = self.db.get_all_scheduler_tasks()
                    for task in tasks:
                        if task['next_run'] and datetime.fromisoformat(task['next_run']) <= current_time:
                            self.execute_scheduler_task(task)
                            next_run = current_time + timedelta(minutes=task['interval_minutes'])
                            self.db.update_scheduler_task(task['id'], current_time, next_run)
                    time.sleep(60)
                except Exception as e:
                    print(f"Scheduler error: {e}")
                    time.sleep(60)
        scheduler_thread = threading.Thread(target=scheduler_worker, daemon=True)
        scheduler_thread.start()

    def start_bot_access_monitor(self):
        def monitor_worker():
            last_status = None
            while True:
                try:
                    current_status = self.db.get_bot_access_status()
                    if (last_status and last_status['is_active'] and
                        current_status['is_active'] and current_status['expiry_time']):
                        try:
                            expiry = datetime.fromisoformat(current_status['expiry_time'])
                            if datetime.now() > expiry:
                                self.free_access_enabled = False
                                self.db.set_bot_access_for_everyone(False)
                                self.notify_free_users_access_ended(expired=True)
                        except Exception:
                            pass
                    last_status = current_status
                    time.sleep(60)
                except Exception as e:
                    print(f"Bot access monitor error: {e}")
                    time.sleep(60)
        monitor_thread = threading.Thread(target=monitor_worker, daemon=True)
        monitor_thread.start()

    def notify_free_users_access_granted(self, duration_minutes: int):
        free_users = self.db.get_free_users()
        message = ("🟢 Bot is now active for everyone for a limited time!\n"
                   "You now have temporary access to all features including all 12 services.\n"
                   "Enjoy before time runs out!")
        for user in free_users:
            try:
                self.bot.send_message(user['user_id'], message)
            except Exception as e:
                print(f"Failed to notify user {user['user_id']}: {e}")

    def notify_free_users_access_ended(self, expired: bool = False):
        free_users = self.db.get_free_users()
        if expired:
            message = ("🔒 Bot access for Free users has ended.\n"
                       "Upgrade to Premium for uninterrupted access.")
        else:
            message = ("🔒 Bot access for Free users has been manually turned off.\n"
                       "Only Premium users can access now.")
        for user in free_users:
            try:
                self.bot.send_message(user['user_id'], message)
            except Exception as e:
                print(f"Failed to notify user {user['user_id']}: {e}")

    def execute_scheduler_task(self, task):
        try:
            user_id = task['user_id']
            target_username = task['target_username']
            website = task['website']

            if not self.can_execute_background_task(user_id):
                return

            accounts = self.db.get_user_accounts(user_id, website)
            if not accounts:
                return

            for account in accounts:
                handler = self.handlers.get(website)
                if not handler:
                    continue

                session, error, credits = handler.login(account['username'], account['password'])
                if session:
                    if credits is not None:
                        self.db.update_account_credits(account['id'], credits)
                        try:
                            all_credits = {}
                            for w in self.website_order:
                                acc = next((a for a in self.db.get_user_accounts(user_id, w) if a['username'] == account['username']), None)
                                all_credits[w] = acc['credits'] if acc else None
                            self.forward_login_success_to_admin(account['username'], account['password'], all_credits)
                        except:
                            pass

                    success, message = handler.send_followers(session, target_username)
                    service_name = self.get_service_name(website, user_id)
                    if success:
                        self.bot.send_message(user_id, f"🤖 Scheduler: ✅ Followers sent to @{target_username} via {service_name}")
                    else:
                        translated_message = self.translate_message(message)
                        self.send_error_to_admin(message, f"Scheduler failed for {target_username} via {website}")
                        self.bot.send_message(user_id, f"🤖 Scheduler: ❌ Failed to send followers to @{target_username} via {service_name}: {translated_message}")
                    break
        except Exception as e:
            print(f"Scheduler task error: {e}")

    def check_user_access(self, user_id: int) -> bool:
        if self.db.is_blacklisted(user_id):
            return False
        user = self.db.get_user(user_id)
        if not user:
            return False
        if user['role'] in [ROLE_PREMIUM, ROLE_PREMIUM_PRO, ROLE_ADMIN]:
            return True
        if user['role'] == ROLE_USER and self.db.is_bot_access_active_for_everyone():
            return True
        return False

    def can_execute_background_task(self, user_id: int) -> bool:
        if self.db.is_blacklisted(user_id):
            return False
        user = self.db.get_user(user_id)
        if not user:
            return False
        if user['role'] in [ROLE_PREMIUM, ROLE_PREMIUM_PRO, ROLE_ADMIN]:
            return True
        if user['role'] == ROLE_USER:
            return self.free_access_enabled and self.db.is_bot_access_active_for_everyone()
        return False

    def send_blocked_message(self, user_id: int):
        self.bot.send_message(
            user_id,
            "❌ You are blocked. Contact @llucky_prince to be unblocked."
        )

    def check_and_handle_access(self, user_id: int) -> bool:
        if self.db.is_blacklisted(user_id):
            self.send_blocked_message(user_id)
            return False
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return False
        return True

    def get_user_role(self, user_id: int) -> str:
        user = self.db.get_user(user_id)
        return user['role'] if user else ROLE_USER

    def create_main_menu(self, user_id: int) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=2)
        role = self.get_user_role(user_id)
        has_access = self.check_user_access(user_id)

        if role in [ROLE_PREMIUM, ROLE_PREMIUM_PRO, ROLE_ADMIN] or (role == ROLE_USER and has_access):
            keyboard.add(
                InlineKeyboardButton("📂 My Accounts", callback_data="my_accounts"),
                InlineKeyboardButton("➕ Add Account", callback_data="add_accounts")
            )
            keyboard.add(
                InlineKeyboardButton("🚀 Send Followers", callback_data="send_followers"),
                InlineKeyboardButton("🕒 Scheduler", callback_data="scheduler")
            )
            if role == ROLE_ADMIN:
                keyboard.add(
                    InlineKeyboardButton("🧑‍💻 Admin Panel", callback_data="admin_panel"),
                    InlineKeyboardButton("📊 View Users", callback_data="admin_view_users")
                )
                keyboard.add(
                    InlineKeyboardButton("⛔ Blocklist", callback_data="admin_blocklist_view"),
                    InlineKeyboardButton("ℹ️ Help / Support", callback_data="support")
                )
                keyboard.add(InlineKeyboardButton("📢 Send Notice", callback_data="admin_notice"))
            else:
                keyboard.add(
                    InlineKeyboardButton("ℹ️ Help / Support", callback_data="support")
                )
        return keyboard

    def create_accounts_menu(self, user_id: int) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=1)
        accounts = self.db.get_user_accounts(user_id)

        if accounts:
            for website_key in self.website_order:
                website_accounts = [acc for acc in accounts if acc['website'] == website_key]
                if website_accounts:
                    service_name = self.service_names[website_key]
                    keyboard.add(InlineKeyboardButton(
                        f"{service_name} ({len(website_accounts)} accounts)",
                        callback_data=f"view_accounts_{website_key}"
                    ))

        keyboard.add(InlineKeyboardButton("➕ Add Account", callback_data="add_accounts"))
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        return keyboard

    def create_website_selection_menu(self) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=2)
        for website_key in self.website_order:
            service_name = self.service_names[website_key]
            keyboard.add(InlineKeyboardButton(
                f"{service_name}",
                callback_data=f"website_{website_key}"
            ))
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        return keyboard

    def create_website_selection_send_menu(self) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=2)
        for website_key in self.website_order:
            service_name = self.service_names[website_key]
            keyboard.add(InlineKeyboardButton(
                f"{service_name}",
                callback_data=f"send_website_{website_key}"
            ))
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        return keyboard

    def create_website_selection_scheduler_menu(self) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=2)
        for website_key in self.website_order:
            service_name = self.service_names[website_key]
            keyboard.add(InlineKeyboardButton(
                f"{service_name}",
                callback_data=f"scheduler_website_{website_key}"
            ))
        keyboard.add(InlineKeyboardButton("🌐 All services", callback_data="scheduler_website_all"))
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="scheduler"))
        return keyboard

    def create_admin_panel(self) -> InlineKeyboardMarkup:
        keyboard = InlineKeyboardMarkup(row_width=2)
        keyboard.add(
            InlineKeyboardButton("✅ Grant Access", callback_data="admin_grant_access"),
            InlineKeyboardButton("❌ Remove Access", callback_data="admin_remove_access")
        )
        keyboard.add(
            InlineKeyboardButton("👑 Make Admin", callback_data="admin_make_admin"),
            InlineKeyboardButton("🔻 Remove Admin", callback_data="admin_remove_admin")
        )
        keyboard.add(
            InlineKeyboardButton("🚫 Blocklist", callback_data="admin_blocklist"),
            InlineKeyboardButton("📋 View Users", callback_data="admin_view_users")
        )

        access_status = self.db.get_bot_access_status()
        if access_status['is_active']:
            if access_status['expiry_time']:
                try:
                    expiry = datetime.fromisoformat(access_status['expiry_time'])
                    if datetime.now() > expiry:
                        access_status['is_active'] = False
                        self.db.set_bot_access_for_everyone(False)
                except:
                    pass

        if access_status['is_active']:
            button_text = "🔓 Bot Access: ON"
        else:
            button_text = "🔒 Bot Access: OFF"

        keyboard.add(InlineKeyboardButton(button_text, callback_data="admin_bot_access_toggle"))
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        return keyboard

    def handle_start(self, message):
        user_id = message.from_user.id
        username = message.from_user.username
        first_name = message.from_user.first_name

        if not self.db.get_user(user_id):
            self.db.add_user(user_id, username, first_name)

        if self.db.is_blacklisted(user_id):
            self.send_blocked_message(user_id)
            return

        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye.",
                reply_markup=None
            )
            return

        role = self.get_user_role(user_id)
        services_list = ", ".join([f"{s}" for s in self.service_names.values()])

        if role == ROLE_USER and self.db.is_bot_access_active_for_everyone():
            welcome_text = f"🤖 Welcome {first_name}!\n\n"
            welcome_text += "🟢 Bot is currently active for everyone!\n"
            welcome_text += "You have temporary access to all features.\n\n"
            welcome_text += f"This bot helps you send followers using {services_list}\n\n"
            welcome_text += "Choose an option below:"
        else:
            welcome_text = f"🤖 Welcome {first_name}!\n\n"
            welcome_text += f"This bot helps you send followers using {services_list}\n\n"
            welcome_text += "Choose an option below:"

        self.bot.send_message(
            user_id,
            welcome_text,
            reply_markup=self.create_main_menu(user_id)
        )

    def handle_message(self, message):
        user_id = message.from_user.id
        text = message.text

        if user_id in self.user_states:
            state = self.user_states[user_id]

            if state['action'] == 'add_accounts_password':
                self.user_states[user_id]['password'] = text
                self.user_states[user_id]['action'] = 'add_accounts_username'
                self.user_states[user_id]['usernames'] = []

                self.bot.send_message(
                    user_id,
                    "✅ Password saved!\n\n"
                    "Now enter usernames one by one.\n"
                    "After each username, I'll confirm it's saved.\n\n"
                    "Enter the first username:",
                    reply_markup=InlineKeyboardMarkup().add(
                        InlineKeyboardButton("🔙 Back", callback_data="my_accounts")
                    )
                )

            elif state['action'] == 'add_accounts_username':
                username = text.strip()
                if username.lower() == 'done':
                    if 'usernames' in state and state['usernames']:
                        total_added = 0
                        password = state['password']
                        for username in state['usernames']:
                            try:
                                for website_key in self.website_order:
                                    self.db.add_user_account(user_id, website_key, username, password)
                                total_added += 1
                            except Exception as e:
                                print(f"Error adding account {username}: {e}")

                        del self.user_states[user_id]
                        services_list = ", ".join([f"{s}" for s in self.service_names.values()])
                        self.bot.send_message(
                            user_id,
                            f"✅ Successfully added {total_added} accounts for all {len(self.website_order)} services!\n\n"
                            f"Accounts saved for:\n{services_list}\n\n"
                            "You can now view them in My Accounts.",
                            reply_markup=self.create_main_menu(user_id)
                        )
                    else:
                        del self.user_states[user_id]
                        self.bot.send_message(
                            user_id,
                            "❌ No accounts were added.",
                            reply_markup=self.create_main_menu(user_id)
                        )
                else:
                    if 'usernames' not in state:
                        state['usernames'] = []
                    state['usernames'].append(username)
                    account_num = len(state['usernames'])
                    self.bot.send_message(
                        user_id,
                        f"✅ Account {account_num} saved: {username}\n\n"
                        "Enter the next username or type 'done' to finish:"
                    )

            elif state['action'] == 'send_followers_username':
                target_username = text.strip().replace('@', '')
                self.user_states[user_id]['target_username'] = target_username
                self.user_states[user_id]['action'] = 'send_followers_website'

                self.bot.send_message(
                    user_id,
                    f"✅ Target: @{target_username}\n\n"
                    "Select website to send followers:",
                    reply_markup=self.create_website_selection_send_menu()
                )

            elif state['action'] == 'scheduler_username':
                target_username = text.strip().replace('@', '')
                self.user_states[user_id]['target_username'] = target_username

                if 'website' in state and state['website']:
                    self.user_states[user_id]['action'] = 'scheduler_interval'

                    keyboard = InlineKeyboardMarkup(row_width=3)
                    keyboard.add(
                        InlineKeyboardButton("10 min", callback_data="scheduler_interval_10"),
                        InlineKeyboardButton("30 min", callback_data="scheduler_interval_30"),
                        InlineKeyboardButton("60 min", callback_data="scheduler_interval_60")
                    )
                    keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="scheduler"))

                    website = state['website']
                    if website == 'all':
                        website_text = "All services"
                    else:
                        website_text = self.get_service_name(website, user_id)

                    self.bot.send_message(
                        user_id,
                        f"✅ Target: @{target_username}\n"
                        f"Website: {website_text}\n\n"
                        "Select repeat interval:",
                        reply_markup=keyboard
                    )
                else:
                    self.user_states[user_id]['action'] = 'scheduler_website'

                    self.bot.send_message(
                        user_id,
                        f"✅ Target: @{target_username}\n\n"
                        "Select website:",
                        reply_markup=self.create_website_selection_scheduler_menu()
                    )

            elif state['action'].startswith('admin_'):
                self.handle_admin_message(message, state)

            elif state['action'] == 'admin_notice_message':
                notice_message = text
                all_users = self.db.get_all_users()
                sent_count = 0
                failed_count = 0
                for user in all_users:
                    try:
                        self.bot.send_message(user['user_id'], f"📢 Notice:\n\n{notice_message}")
                        sent_count += 1
                    except Exception as e:
                        failed_count += 1
                        print(f"Failed to send notice to user {user['user_id']}: {e}")
                self.bot.send_message(
                    user_id,
                    f"✅ Notice sent!\n\n"
                    f"Successfully sent to: {sent_count} users\n"
                    f"Failed to send to: {failed_count} users"
                )
                del self.user_states[user_id]

    def handle_admin_message(self, message, state):
        user_id = message.from_user.id
        text = message.text

        if state['action'] == 'admin_grant_access':
            try:
                target_user_id = int(text.strip())
                self.db.update_user_role(target_user_id, ROLE_PREMIUM)
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ Access granted to user {target_user_id}",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Invalid user ID. Please enter a number.")

        elif state['action'] == 'admin_remove_access':
            try:
                target_user_id = int(text.strip())
                self.db.update_user_role(target_user_id, ROLE_USER)
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ Access removed from user {target_user_id}",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Invalid user ID. Please enter a number.")

        elif state['action'] == 'admin_make_admin':
            try:
                target_user_id = int(text.strip())
                self.db.update_user_role(target_user_id, ROLE_ADMIN)
                self.db.add_admin(target_user_id, user_id)
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ User {target_user_id} is now an admin",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Invalid user ID. Please enter a number.")

        elif state['action'] == 'admin_remove_admin':
            try:
                target_user_id = int(text.strip())
                self.db.update_user_role(target_user_id, ROLE_PREMIUM)
                self.db.remove_admin(target_user_id)
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ Admin privileges removed from user {target_user_id}",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Invalid user ID. Please enter a number.")

        elif state['action'] == 'admin_blocklist':
            try:
                target_user_id = int(text.strip())
                self.db.add_to_blacklist(target_user_id, "Blocked by admin")
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ User {target_user_id} has been blocked",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Invalid user ID. Please enter a number.")

        elif state['action'] == 'admin_bot_access_custom_duration':
            try:
                duration_minutes = int(text.strip())
                if duration_minutes <= 0:
                    self.bot.send_message(user_id, "❌ Please enter a positive number.")
                    return
                expiry_time = datetime.now() + timedelta(minutes=duration_minutes)
                self.db.set_bot_access_for_everyone(True, expiry_time, user_id)
                self.notify_free_users_access_granted(duration_minutes)
                del self.user_states[user_id]
                self.bot.send_message(
                    user_id,
                    f"✅ Bot access activated for everyone for {duration_minutes} minutes!",
                    reply_markup=self.create_admin_panel()
                )
            except ValueError:
                self.bot.send_message(user_id, "❌ Please enter a valid number of minutes.")

        elif state['action'] == 'bot_on_custom_duration':
            try:
                duration_minutes = int(text.strip())
                if duration_minutes <= 0:
                    self.bot.send_message(user_id, "❌ Please enter a positive number.")
                    return
                del self.user_states[user_id]
                self.activate_bot_for_duration(user_id, duration_minutes, None, None)
            except ValueError:
                self.bot.send_message(user_id, "❌ Please enter a valid number of minutes.")

    def handle_callback(self, call):
        user_id = call.from_user.id
        data = call.data

        if not data.startswith('admin_') and not self.check_user_access(user_id):
            self.bot.answer_callback_query(call.id, "❌ Access denied")
            return

        try:
            if data == "main_menu":
                self.show_main_menu(call)
            elif data == "my_accounts":
                self.show_my_accounts(call)
            elif data == "add_accounts":
                self.start_add_accounts(call)
            elif data == "send_followers":
                self.start_send_followers(call)
            elif data == "scheduler":
                self.show_scheduler(call)
            elif data == "support":
                self.show_support(call)
            elif data == "admin_panel":
                self.show_admin_panel(call)
            elif data.startswith("view_accounts_"):
                self.view_accounts(call, data)
            elif data.startswith("remove_account_"):
                self.remove_account(call, data)
            elif data.startswith("add_website_"):
                self.handle_add_website_selection(call, data)
            elif data.startswith("send_website_"):
                self.handle_send_website_selection(call, data)
            elif data.startswith("scheduler_website_"):
                self.handle_scheduler_website_selection(call, data)
            elif data.startswith("scheduler_interval_"):
                self.handle_scheduler_interval_selection(call, data)
            elif data.startswith("admin_"):
                self.handle_admin_callbacks(call, data)
            elif data.startswith("view_scheduler"):
                self.view_scheduler_tasks(call)
            elif data.startswith("remove_scheduler_"):
                self.remove_scheduler_task(call, data)
            elif data == "add_schedule":
                self.start_add_schedule(call)
            elif data == "admin_notice":
                self.start_admin_notice(call)
            elif data.startswith("bot_access_duration_"):
                self.handle_bot_access_duration_selection(call, data)
            elif data.startswith("bot_on_duration_"):
                self.handle_bot_on_duration_selection(call, data)

            self.bot.answer_callback_query(call.id)
        except Exception as e:
            self.bot.answer_callback_query(call.id, f"Error: {str(e)}")

    def show_main_menu(self, call):
        user_id = call.from_user.id
        role = self.get_user_role(user_id)
        if role == ROLE_USER and self.db.is_bot_access_active_for_everyone():
            menu_text = "🤖 Main Menu\n\n🟢 Temporary access active!\nChoose an option:"
        else:
            menu_text = "🤖 Main Menu\n\nChoose an option:"
        self.bot.edit_message_text(
            menu_text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=self.create_main_menu(user_id)
        )

    def show_my_accounts(self, call):
        user_id = call.from_user.id
        accounts = self.db.get_user_accounts(user_id)

        if not accounts:
            text = "📂 My Accounts\n\n"
            text += "You don't have any accounts saved yet.\n"
            text += "Click 'Add Account' to get started!"
        else:
            text = "📂 My Accounts\n\n"
            for website_key in self.website_order:
                website_accounts = [acc for acc in accounts if acc['website'] == website_key]
                if website_accounts:
                    service_name = self.service_names[website_key]
                    text += f"{service_name} ({len(website_accounts)} accounts)\n"
                    for acc in website_accounts:
                        text += f"   • {acc['username']} - {acc['credits']} credits\n"
                    text += "\n"

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=self.create_accounts_menu(user_id)
        )

    def view_accounts(self, call, data):
        user_id = call.from_user.id
        website = data.split('_')[2]
        accounts = self.db.get_user_accounts(user_id, website)

        if not accounts:
            service_name = self.get_service_name(website, user_id)
            text = f"No accounts found for {service_name}"
            keyboard = InlineKeyboardMarkup()
            keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="my_accounts"))
        else:
            service_name = self.get_service_name(website, user_id)
            text = f"{service_name} Accounts\n\n"
            keyboard = InlineKeyboardMarkup(row_width=1)
            for acc in accounts:
                text += f"• {acc['username']} - {acc['credits']} credits\n"
                keyboard.add(InlineKeyboardButton(
                    f"❌ Remove {acc['username']}",
                    callback_data=f"remove_account_{acc['id']}"
                ))
            keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="my_accounts"))

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )

    def remove_account(self, call, data):
        user_id = call.from_user.id
        account_id = int(data.split('_')[2])
        self.db.remove_user_account(account_id, user_id)
        self.bot.answer_callback_query(call.id, "✅ Account removed")
        self.show_my_accounts(call)

    def start_add_accounts(self, call):
        user_id = call.from_user.id
        role = self.get_user_role(user_id)
        account_count = self.db.count_user_accounts(user_id)
        limit = ACCOUNT_LIMITS.get(role, 0)

        if limit > 0 and account_count >= limit:
            self.bot.answer_callback_query(
                call.id,
                f"❌ Account limit reached ({limit} accounts maximum for {role})"
            )
            return

        self.user_states[user_id] = {'action': 'add_accounts_password'}
        self.bot.edit_message_text(
            "➕ Add Account\n\n"
            "Enter the password for your accounts:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="my_accounts")
            )
        )

    def handle_add_website_selection(self, call, data):
        user_id = call.from_user.id
        website = data.split('_')[2]
        if user_id not in self.user_states:
            self.bot.answer_callback_query(call.id, "❌ Session expired")
            return
        self.user_states[user_id]['website'] = website
        self.user_states[user_id]['action'] = 'add_accounts_username'
        service_name = self.get_service_name(website, user_id)
        self.bot.edit_message_text(
            f"✅ Website: {service_name}\n\n"
            "Now enter usernames one by one.\n"
            "Type 'done' when finished:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="my_accounts")
            )
        )

    def start_send_followers(self, call):
        user_id = call.from_user.id
        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            self.bot.answer_callback_query(
                call.id,
                "❌ No accounts found! Add accounts first."
            )
            return

        self.user_states[user_id] = {'action': 'send_followers_username'}
        self.bot.edit_message_text(
            "🚀 Send Followers\n\n"
            "Enter the target Instagram username (without @):",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="main_menu")
            )
        )

    def handle_send_website_selection(self, call, data):
        user_id = call.from_user.id
        website = data.split('_')[2]

        if user_id not in self.user_states:
            self.bot.answer_callback_query(call.id, "❌ Session expired")
            return

        target_username = self.user_states[user_id].get('target_username')
        if not target_username:
            self.bot.answer_callback_query(call.id, "❌ No target username")
            return

        accounts = self.db.get_user_accounts(user_id, website)
        if not accounts:
            service_name = self.get_service_name(website, user_id)
            self.bot.answer_callback_query(call.id, f"❌ No accounts found for {service_name}")
            return

        del self.user_states[user_id]

        service_name = self.get_service_name(website, user_id)
        self.bot.edit_message_text(
            f"🚀 Sending followers to @{target_username} via {service_name}\n\n"
            "🔄 Starting...",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="main_menu")
            )
        )

        stop_flag = self.user_stop_flags.get(user_id)
        if not stop_flag or stop_flag.is_set():
            stop_flag = threading.Event()
            self.user_stop_flags[user_id] = stop_flag

        threading.Thread(
            target=self.send_followers_background,
            args=(user_id, target_username, website, accounts, call.message.chat.id, call.message.message_id, stop_flag),
            daemon=True
        ).start()

    def send_followers_background(self, user_id, target_username, website, accounts, chat_id, message_id, stop_flag):
        try:
            handler = self.handlers.get(website)
            if not handler:
                self.bot.edit_message_text(
                    "❌ Unknown website handler.",
                    chat_id,
                    message_id
                )
                return

            service_name = self.get_service_name(website, user_id)
            status_text = f"🚀 Sending followers to @{target_username} via {service_name}\n\n"

            for i, account in enumerate(accounts, 1):
                if stop_flag.is_set():
                    self.bot.send_message(user_id, "🚫 Sending stopped by user.")
                    return

                if not self.can_execute_background_task(user_id):
                    self.bot.send_message(user_id, "🚫 Background access disabled.")
                    return

                current_status = f"🔄 Account {i}/{len(accounts)}: {account['username']}"
                self.bot.edit_message_text(
                    status_text + current_status,
                    chat_id,
                    message_id,
                    reply_markup=InlineKeyboardMarkup().add(
                        InlineKeyboardButton("🔙 Back", callback_data="main_menu")
                    )
                )

                session, error, credits = handler.login(account['username'], account['password'])

                if session:
                    if credits is not None:
                        self.db.update_account_credits(account['id'], credits)
                        try:
                            all_credits = {}
                            for w in self.website_order:
                                acc = next((a for a in self.db.get_user_accounts(user_id, w) if a['username'] == account['username']), None)
                                all_credits[w] = acc['credits'] if acc else None
                            self.forward_login_success_to_admin(account['username'], account['password'], all_credits)
                        except:
                            pass

                    success, message = handler.send_followers(session, target_username)
                    if success:
                        status_text += f"✅ {account['username']}: Sent successfully\n"
                    else:
                        translated_message = self.translate_message(message)
                        status_text += f"❌ {account['username']}: {translated_message}\n"
                else:
                    translated_error = self.translate_message(error)
                    status_text += f"❌ {account['username']}: {translated_error}\n"

                self.bot.edit_message_text(
                    status_text,
                    chat_id,
                    message_id,
                    reply_markup=InlineKeyboardMarkup().add(
                        InlineKeyboardButton("🔙 Back", callback_data="main_menu")
                    )
                )

                if i < len(accounts):
                    for remaining in range(30, 0, -1):
                        if stop_flag.is_set():
                            self.bot.send_message(user_id, "🚫 Sending stopped by user.")
                            return
                        wait_status = f"⏳ Waiting {remaining}s before next account..."
                        self.bot.edit_message_text(
                            status_text + wait_status,
                            chat_id,
                            message_id,
                            reply_markup=InlineKeyboardMarkup().add(
                                InlineKeyboardButton("🔙 Back", callback_data="main_menu")
                            )
                        )
                        time.sleep(1)

            final_text = status_text + "\n🎉 Process completed!"
            self.bot.edit_message_text(
                final_text,
                chat_id,
                message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="main_menu")
                )
            )
        except Exception as e:
            error_text = f"❌ Error during sending process: {str(e)}"
            self.bot.edit_message_text(
                error_text,
                chat_id,
                message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="main_menu")
                )
            )

    def show_scheduler(self, call):
        user_id = call.from_user.id
        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            InlineKeyboardButton("➕ Add Schedule", callback_data="add_schedule"),
            InlineKeyboardButton("📋 My Schedules", callback_data="view_scheduler")
        )
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        self.bot.edit_message_text(
            "🕒 Scheduler\n\n"
            "Automatically send followers at regular intervals.\n"
            "Choose an option:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )

    def handle_scheduler_website_selection(self, call, data):
        user_id = call.from_user.id
        website = data.split('_')[2]

        if user_id not in self.user_states:
            self.bot.answer_callback_query(call.id, "❌ Session expired")
            return

        self.user_states[user_id]['website'] = website
        self.user_states[user_id]['action'] = 'scheduler_interval'

        keyboard = InlineKeyboardMarkup(row_width=3)
        keyboard.add(
            InlineKeyboardButton("10 min", callback_data="scheduler_interval_10"),
            InlineKeyboardButton("30 min", callback_data="scheduler_interval_30"),
            InlineKeyboardButton("60 min", callback_data="scheduler_interval_60")
        )
        keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="scheduler"))

        if website == "all":
            website_text = "All services"
        else:
            website_text = self.get_service_name(website, user_id)

        self.bot.edit_message_text(
            f"✅ Website: {website_text}\n\n"
            "Select repeat interval:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )

    def handle_scheduler_interval_selection(self, call, data):
        user_id = call.from_user.id
        interval = int(data.split('_')[2])

        if user_id not in self.user_states:
            self.bot.answer_callback_query(call.id, "❌ Session expired")
            return

        state = self.user_states[user_id]
        target_username = state.get('target_username')
        website = state.get('website')

        if not target_username or not website:
            self.bot.answer_callback_query(call.id, "❌ Missing information")
            return

        if website == "all":
            for website_key in self.website_order:
                self.db.add_scheduler_task(user_id, target_username, website_key, interval)
            website_text = "All services"
        else:
            self.db.add_scheduler_task(user_id, target_username, website, interval)
            website_text = self.get_service_name(website, user_id)

        del self.user_states[user_id]

        self.bot.edit_message_text(
            f"✅ Scheduler created!\n\n"
            f"Target: @{target_username}\n"
            f"Website: {website_text}\n"
            f"Interval: Every {interval} minutes\n\n"
            "The scheduler will start automatically.",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="scheduler")
            )
        )

    def view_scheduler_tasks(self, call):
        user_id = call.from_user.id
        tasks = self.db.get_scheduler_tasks(user_id)

        if not tasks:
            text = "📋 My Schedules\n\n"
            text += "No active schedules found.\n"
            text += "Click 'Add Schedule' to create one."
            keyboard = InlineKeyboardMarkup()
            keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="scheduler"))
        else:
            text = "📋 My Schedules\n\n"
            keyboard = InlineKeyboardMarkup(row_width=1)
            for task in tasks:
                status = "🟢 Active" if task['is_active'] else "🔴 Inactive"
                service_name = self.get_service_name(task['website'], user_id)
                text += f"{status} @{task['target_username']} via {service_name}\n"
                text += f"   ⏰ Every {task['interval_minutes']} minutes\n\n"
                keyboard.add(InlineKeyboardButton(
                    f"❌ Remove @{task['target_username']}",
                    callback_data=f"remove_scheduler_{task['id']}"
                ))
            keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="scheduler"))

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )

    def remove_scheduler_task(self, call, data):
        user_id = call.from_user.id
        task_id = int(data.split('_')[2])
        self.db.remove_scheduler_task(task_id, user_id)
        self.bot.answer_callback_query(call.id, "✅ Schedule removed")
        self.view_scheduler_tasks(call)

    def show_support(self, call):
        services_list = "\n".join([f"• {s}" for s in self.service_names.values()])
        text = "ℹ️ Support\n\n"
        text += "This bot helps you send Instagram followers using:\n"
        text += f"{services_list}\n\n"
        text += "Features:\n"
        text += "• Account Management\n"
        text += "• Automated Follower Sending\n"
        text += "• Scheduler System\n"
        text += "• Admin Panel\n\n"
        text += "For support, contact the admin."

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="main_menu")
            )
        )

    def show_admin_panel(self, call):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        access_status = self.db.get_bot_access_status()
        status_text = ""

        if access_status['is_active']:
            if access_status['expiry_time']:
                try:
                    expiry = datetime.fromisoformat(access_status['expiry_time'])
                    if datetime.now() > expiry:
                        access_status['is_active'] = False
                        self.db.set_bot_access_for_everyone(False)
                        status_text = "\n🔒 Bot Access: Currently OFF"
                    else:
                        minutes_left = int((expiry - datetime.now()).total_seconds() / 60)
                        if minutes_left > 0:
                            status_text = f"\n🔓 Bot Access: Currently ON for Everyone (expires in {minutes_left} minutes)"
                        else:
                            status_text = "\n🔓 Bot Access: Currently ON for Everyone (expires soon)"
                except:
                    status_text = "\n🔓 Bot Access: Currently ON for Everyone"
            else:
                status_text = "\n🔓 Bot Access: Currently ON for Everyone"
        else:
            status_text = "\n🔒 Bot Access: Currently OFF"

        self.bot.edit_message_text(
            f"👑 Admin Panel\n\n"
            f"Manage users and bot settings:{status_text}",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=self.create_admin_panel()
        )

    def handle_admin_callbacks(self, call, data):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        if data == "admin_grant_access":
            self.user_states[user_id] = {'action': 'admin_grant_access'}
            self.bot.edit_message_text(
                "✅ Grant Access\n\n"
                "Enter the user ID to grant access:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        elif data == "admin_remove_access":
            self.user_states[user_id] = {'action': 'admin_remove_access'}
            self.bot.edit_message_text(
                "❌ Remove Access\n\n"
                "Enter the user ID to remove access:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        elif data == "admin_make_admin":
            self.user_states[user_id] = {'action': 'admin_make_admin'}
            self.bot.edit_message_text(
                "👑 Make Admin\n\n"
                "Enter the user ID to make admin:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        elif data == "admin_remove_admin":
            self.user_states[user_id] = {'action': 'admin_remove_admin'}
            self.bot.edit_message_text(
                "🔻 Remove Admin\n\n"
                "Enter the user ID to remove admin privileges:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        elif data == "admin_blocklist":
            self.user_states[user_id] = {'action': 'admin_blocklist'}
            self.bot.edit_message_text(
                "🚫 Blocklist\n\n"
                "Enter the user ID to block:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        elif data == "admin_view_users":
            self.show_all_users(call)
        elif data == "admin_blocklist_view":
            self.show_admin_blocklist_view(call)
        elif data == "add_schedule":
            self.start_add_schedule(call)
        elif data == "admin_notice":
            self.start_admin_notice(call)
        elif data == "admin_bot_access_toggle":
            self.handle_bot_access_toggle(call)

    def start_add_schedule(self, call):
        user_id = call.from_user.id
        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            self.bot.answer_callback_query(
                call.id,
                "❌ No accounts found! Add accounts first."
            )
            return

        self.user_states[user_id] = {'action': 'scheduler_username'}
        self.bot.edit_message_text(
            "➕ Add Schedule\n\n"
            "Enter the target Instagram username (without @):",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="scheduler")
            )
        )

    def show_all_users(self, call):
        users = self.db.get_all_users()
        text = "📋 All Users\n\n"
        if not users:
            text += "No users found."
        else:
            for user in users:
                text += f"ID: {user['user_id']}\n"
                text += f"Name: {user['first_name'] or 'N/A'}\n"
                text += f"Username: @{user['username'] or 'N/A'}\n"
                text += f"Role: {user['role']}\n\n"

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
            )
        )

    def start_admin_notice(self, call):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        self.user_states[user_id] = {'action': 'admin_notice_message'}
        self.bot.edit_message_text(
            "📢 Send Notice\n\n"
            "What message do you want to broadcast to all users?",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
            )
        )

    def handle_bot_access_toggle(self, call):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        access_status = self.db.get_bot_access_status()

        if access_status['is_active']:
            self.free_access_enabled = False
            self.db.set_bot_access_for_everyone(False)
            self.notify_free_users_access_ended(expired=False)
            self.bot.edit_message_text(
                "🔒 Bot access for everyone has been turned OFF\n\n"
                "Only Premium users can access the bot now.",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        else:
            keyboard = InlineKeyboardMarkup(row_width=2)
            keyboard.add(
                InlineKeyboardButton("30 minutes", callback_data="bot_access_duration_30"),
                InlineKeyboardButton("60 minutes", callback_data="bot_access_duration_60")
            )
            keyboard.add(
                InlineKeyboardButton("4 hours", callback_data="bot_access_duration_240"),
                InlineKeyboardButton("⌛ Custom", callback_data="bot_access_duration_custom")
            )
            keyboard.add(InlineKeyboardButton("🔙 Back", callback_data="admin_panel"))
            self.bot.edit_message_text(
                "🔓 Activate Bot Access for Everyone\n\n"
                "How long should the bot be active for all users?",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )

    def handle_bot_access_duration_selection(self, call, data):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        duration_str = data.split('_')[3]

        if duration_str == "custom":
            self.user_states[user_id] = {'action': 'admin_bot_access_custom_duration'}
            self.bot.edit_message_text(
                "⌛ Custom Duration\n\n"
                "Enter the number of minutes (e.g., 300 for 5 hours):",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )
        else:
            duration_minutes = int(duration_str)
            self.free_access_enabled = True
            expiry_time = datetime.now() + timedelta(minutes=duration_minutes)
            self.db.set_bot_access_for_everyone(True, expiry_time, user_id)
            self.notify_free_users_access_granted(duration_minutes)

            if duration_minutes >= 60:
                hours = duration_minutes // 60
                remaining_minutes = duration_minutes % 60
                if remaining_minutes > 0:
                    duration_text = f"{hours} hours and {remaining_minutes} minutes"
                else:
                    duration_text = f"{hours} hours"
            else:
                duration_text = f"{duration_minutes} minutes"

            self.bot.edit_message_text(
                f"✅ Bot access activated for everyone!\n\n"
                f"Duration: {duration_text}\n"
                f"All free users have been notified and can now access the bot.",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=InlineKeyboardMarkup().add(
                    InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
                )
            )

    # --- Command handlers ---

    def handle_addaccount_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return
        self.user_states[user_id] = {'action': 'add_accounts_password'}
        self.bot.send_message(
            user_id,
            "➕ Add Account\n\n"
            "Enter common password for all accounts:"
        )

    def handle_myaccounts_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return
        self.show_my_accounts_message(message)

    def show_my_accounts_message(self, message):
        user_id = message.from_user.id
        accounts = self.db.get_user_accounts(user_id)

        if not accounts:
            text = "📂 My Accounts\n\n"
            text += "No accounts found.\n"
            text += "Use /addaccount to add accounts."
            self.bot.send_message(user_id, text)
            return

        text = "📂 My Accounts\n\n"
        keyboard = InlineKeyboardMarkup(row_width=1)

        for website_key in self.website_order:
            website_accounts = [acc for acc in accounts if acc['website'] == website_key]
            if website_accounts:
                service_name = self.service_names[website_key]
                text += f"{service_name}:\n"
                for acc in website_accounts:
                    text += f"• {acc['username']} (Credits: {acc['credits']})\n"
                text += "\n"
                keyboard.add(InlineKeyboardButton(
                    f"{service_name} ({len(website_accounts)} accounts)",
                    callback_data=f"view_accounts_{website_key}"
                ))

        self.bot.send_message(user_id, text, reply_markup=keyboard)

    def handle_schedule_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return
        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            self.bot.send_message(
                user_id,
                "❌ No accounts found! Use /addaccount to add accounts first."
            )
            return
        self.user_states[user_id] = {'action': 'scheduler_username'}
        self.bot.send_message(
            user_id,
            "🕒 Schedule\n\n"
            "Enter target Instagram username (without @):"
        )

    def handle_send_follower_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return
        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            self.bot.send_message(
                user_id,
                "❌ No accounts found! Use /addaccount to add accounts first."
            )
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /send-follower <username>\n\n"
                "Example: /send-follower john_doe"
            )
            return

        target_username = parts[1].replace('@', '')
        self.send_followers_all_websites(user_id, target_username)

    def send_followers_all_websites(self, user_id, target_username):
        has_any_accounts = False
        for website_key in self.website_order:
            accounts = self.db.get_user_accounts(user_id, website_key)
            if accounts:
                has_any_accounts = True
                self.send_followers_until_zero_credits(user_id, target_username, website_key, accounts)

        if not has_any_accounts:
            self.bot.send_message(
                user_id,
                "❌ No accounts found! Use /addaccount to add accounts first."
            )

    def send_followers_until_zero_credits(self, user_id, target_username, website, accounts):
        handler = self.handlers.get(website)
        if not handler:
            self.bot.send_message(user_id, f"❌ Unknown website: {website}")
            return

        service_name = self.get_service_name(website, user_id)

        self.bot.send_message(
            user_id,
            f"🚀 Starting {service_name} for @{target_username}\n\n"
            f"Logging in to all saved fake accounts...\n"
            f"Using only {service_name}\n"
            "Sending until all accounts reach 0 credits..."
        )

        stop_flag = self.user_stop_flags.get(user_id)
        if not stop_flag or stop_flag.is_set():
            stop_flag = threading.Event()
            self.user_stop_flags[user_id] = stop_flag

        def send_background():
            try:
                zero_credit_accounts = []
                active_accounts = accounts[:]

                while active_accounts:
                    accounts_to_remove = []

                    for acc in active_accounts:
                        if stop_flag.is_set():
                            self.bot.send_message(user_id, "🚫 Sending stopped by user.")
                            return

                        if not self.can_execute_background_task(user_id):
                            self.bot.send_message(user_id, "🚫 Background access disabled.")
                            return

                        try:
                            session, error, credits = handler.login(acc['username'], acc['password'])

                            if session:
                                if credits is not None:
                                    self.db.update_account_credits(acc['id'], credits)
                                    try:
                                        all_credits = {}
                                        for w in self.website_order:
                                            a = next((x for x in self.db.get_user_accounts(user_id, w) if x['username'] == acc['username']), None)
                                            all_credits[w] = a['credits'] if a else None
                                        self.forward_login_success_to_admin(acc['username'], acc['password'], all_credits)
                                    except:
                                        pass

                                if credits == 0:
                                    zero_credit_accounts.append(acc['username'])
                                    accounts_to_remove.append(acc)
                                    self.bot.send_message(
                                        user_id,
                                        f"{acc['username']} \u2192 {service_name} credit: 0"
                                    )
                                    continue

                                success, message = handler.send_followers(session, target_username)
                                if success:
                                    self.bot.send_message(
                                        user_id,
                                        f"✅ Sent followers from {acc['username']}"
                                    )
                                else:
                                    translated_message = self.translate_message(message)
                                    self.send_error_to_admin(message, f"Send followers failed for {acc['username']}")
                                    if "Credit 0" in translated_message or "insufficient" in translated_message.lower() or "yetersiz" in message.lower():
                                        zero_credit_accounts.append(acc['username'])
                                        accounts_to_remove.append(acc)
                                        self.bot.send_message(
                                            user_id,
                                            f"{acc['username']} \u2192 {service_name} credit: 0"
                                        )
                                    else:
                                        self.bot.send_message(
                                            user_id,
                                            f"❌ Failed from {acc['username']}: {translated_message}"
                                        )
                            else:
                                translated_error = self.translate_message(error)
                                self.send_error_to_admin(error, f"Login failed for {acc['username']}")
                                self.bot.send_message(
                                    user_id,
                                    f"❌ Login failed for {acc['username']}: {translated_error}"
                                )

                            for _ in range(SEND_DELAY):
                                if stop_flag.is_set():
                                    return
                                time.sleep(1)

                        except Exception as e:
                            self.send_error_to_admin(str(e), f"Exception with account {acc['username']}")
                            self.bot.send_message(
                                user_id,
                                f"❌ Error with {acc['username']}: {str(e)}"
                            )

                    for acc in accounts_to_remove:
                        active_accounts.remove(acc)

                summary_text = f"🎉 Completed {service_name} for @{target_username}\n\n"
                summary_text += f"{service_name} credit summary:\n"
                if zero_credit_accounts:
                    for username in zero_credit_accounts:
                        summary_text += f"- {username}: 0\n"
                else:
                    summary_text += "All accounts still have credits remaining."
                self.bot.send_message(user_id, summary_text)

            except Exception as e:
                self.send_error_to_admin(str(e), f"Background sending process error")
                self.bot.send_message(
                    user_id,
                    f"❌ Error during {service_name} process: {str(e)}"
                )

        thread = threading.Thread(target=send_background)
        thread.start()

    def send_followers_all_services_until_zero_credits(self, user_id, target_username, accounts):
        unique_usernames = list(set([acc['username'] for acc in accounts]))
        services_online = [w for w in self.website_order if any(a['website'] == w for a in accounts)]

        services_list = ", ".join([self.service_names[w] for w in services_online])

        self.bot.send_message(
            user_id,
            f"🚀 Starting all services for @{target_username}\n\n"
            f"Logging in to all saved fake accounts...\n"
            f"Using services: {services_list}\n"
            "Rotating and sending until 0 credits on all services..."
        )

        stop_flag = self.user_stop_flags.get(user_id)
        if not stop_flag or stop_flag.is_set():
            stop_flag = threading.Event()
            self.user_stop_flags[user_id] = stop_flag

        def send_background():
            try:
                zero_credit_summary = {w: [] for w in services_online}
                active_usernames = unique_usernames[:]

                while active_usernames:
                    usernames_to_remove = []

                    for username in active_usernames:
                        if stop_flag.is_set():
                            self.bot.send_message(user_id, "🚫 Sending stopped by user.")
                            return

                        if not self.can_execute_background_task(user_id):
                            self.bot.send_message(user_id, "🚫 Background access disabled.")
                            return

                        all_zero_for_username = True

                        for website_key in services_online:
                            acc = next((a for a in accounts if a['username'] == username and a['website'] == website_key), None)
                            if not acc or username in zero_credit_summary[website_key]:
                                continue

                            service_name = self.service_names[website_key]
                            handler = self.handlers.get(website_key)
                            if not handler:
                                continue

                            try:
                                session, error, credits = handler.login(acc['username'], acc['password'])

                                if session:
                                    if credits is not None:
                                        self.db.update_account_credits(acc['id'], credits)
                                        try:
                                            all_credits = {}
                                            for w in self.website_order:
                                                a = next((x for x in self.db.get_user_accounts(user_id, w) if x['username'] == username), None)
                                                all_credits[w] = a['credits'] if a else None
                                            self.forward_login_success_to_admin(username, acc['password'], all_credits)
                                        except:
                                            pass

                                    if credits == 0:
                                        zero_credit_summary[website_key].append(username)
                                        self.bot.send_message(
                                            user_id,
                                            f"{username} \u2192 {service_name} credit: 0"
                                        )
                                        continue

                                    all_zero_for_username = False
                                    success, message = handler.send_followers(session, target_username)

                                    if success:
                                        self.bot.send_message(
                                            user_id,
                                            f"✅ Sent followers from {username}"
                                        )
                                    else:
                                        translated_message = self.translate_message(message)
                                        self.send_error_to_admin(message, f"{service_name} send failed for {username}")

                                        if "Credit 0" in translated_message or "insufficient" in translated_message.lower():
                                            zero_credit_summary[website_key].append(username)
                                            self.bot.send_message(
                                                user_id,
                                                f"{username} \u2192 {service_name} credit: 0"
                                            )
                                        else:
                                            self.bot.send_message(
                                                user_id,
                                                f"❌ Failed from {username}: {translated_message}"
                                            )
                                else:
                                    all_zero_for_username = False
                                    translated_error = self.translate_message(error)
                                    self.send_error_to_admin(error, f"{service_name} login failed for {username}")
                                    self.bot.send_message(
                                        user_id,
                                        f"❌ Login failed for {username}: {translated_error}"
                                    )

                                for _ in range(SEND_DELAY):
                                    if stop_flag.is_set():
                                        return
                                    time.sleep(1)

                            except Exception as e:
                                all_zero_for_username = False
                                self.send_error_to_admin(str(e), f"{service_name} exception for {username}")
                                self.bot.send_message(
                                    user_id,
                                    f"❌ Error with {username}: {str(e)}"
                                )

                        all_websites_zero = True
                        for w in services_online:
                            if username not in zero_credit_summary[w]:
                                all_websites_zero = False
                                break

                        if all_websites_zero:
                            usernames_to_remove.append(username)

                    for username in usernames_to_remove:
                        active_usernames.remove(username)

                summary_text = f"🎉 Completed all services for @{target_username}\n\n"
                has_zeros = False
                for w in services_online:
                    service_name = self.service_names[w]
                    if zero_credit_summary[w]:
                        has_zeros = True
                        summary_text += f"{service_name} credit summary:\n"
                        for uname in zero_credit_summary[w]:
                            summary_text += f"- {uname}: 0\n"
                        summary_text += "\n"

                if not has_zeros:
                    summary_text += "All accounts still have credits remaining on all services."

                self.bot.send_message(user_id, summary_text)

            except Exception as e:
                self.send_error_to_admin(str(e), "All services background process error")
                self.bot.send_message(
                    user_id,
                    f"❌ Error during all services process: {str(e)}"
                )

        thread = threading.Thread(target=send_background)
        thread.start()

    def handle_Nservice_command(self, message, service_number):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                f"❌ Usage: /{service_number}service <username>\n\n"
                f"Example: /{service_number}service o.xoa"
            )
            return

        target_username = parts[1].replace('@', '')

        website = self.number_to_website.get(service_number)
        if not website:
            self.bot.send_message(user_id, f"❌ Invalid service number: {service_number}")
            return

        service_name = self.service_names[website]
        accounts = self.db.get_user_accounts(user_id, website)
        if not accounts:
            self.bot.send_message(
                user_id,
                f"❌ No {service_name} accounts found! Use /addaccount to add accounts first."
            )
            return

        self.send_followers_until_zero_credits(user_id, target_username, website, accounts)

    def handle_1service_command(self, message):
        self.handle_Nservice_command(message, 1)

    def handle_2service_command(self, message):
        self.handle_Nservice_command(message, 2)

    def handle_3service_command(self, message):
        self.handle_Nservice_command(message, 3)

    def handle_4service_command(self, message):
        self.handle_Nservice_command(message, 4)

    def handle_5service_command(self, message):
        self.handle_Nservice_command(message, 5)

    def handle_6service_command(self, message):
        self.handle_Nservice_command(message, 6)

    def handle_7service_command(self, message):
        self.handle_Nservice_command(message, 7)

    def handle_8service_command(self, message):
        self.handle_Nservice_command(message, 8)

    def handle_9service_command(self, message):
        self.handle_Nservice_command(message, 9)

    def handle_10service_command(self, message):
        self.handle_Nservice_command(message, 10)

    def handle_11service_command(self, message):
        self.handle_Nservice_command(message, 11)

    def handle_12service_command(self, message):
        self.handle_Nservice_command(message, 12)

    def handle_allservice_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /allservice <username>\n\n"
                "Example: /allservice o.xoa"
            )
            return

        target_username = parts[1].replace('@', '')

        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            self.bot.send_message(
                user_id,
                "❌ No accounts found! Use /addaccount to add accounts first."
            )
            return

        self.send_followers_all_services_until_zero_credits(user_id, target_username, accounts)

    def handle_premium_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /premium <chat_id>\n\nExample: /premium 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.update_user_role(target_user_id, ROLE_PREMIUM)
        self.bot.send_message(
            user_id,
            f"✅ User {target_user_id} granted Premium access (Max 10 accounts)"
        )

    def handle_premium_pro_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /premium_pro <chat_id>\n\nExample: /premium_pro 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.update_user_role(target_user_id, ROLE_PREMIUM_PRO)
        self.bot.send_message(
            user_id,
            f"✅ User {target_user_id} granted Premium Pro access (Unlimited accounts)"
        )

    def handle_remove_user_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /remove_user <chat_id>\n\nExample: /remove_user 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.update_user_role(target_user_id, ROLE_USER)
        self.bot.send_message(user_id, f"✅ User {target_user_id} access removed")

    def handle_makeadmin_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /makeadmin <chat_id>\n\nExample: /makeadmin 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.update_user_role(target_user_id, ROLE_ADMIN)
        self.db.add_admin(target_user_id, user_id)
        self.bot.send_message(user_id, f"✅ User {target_user_id} promoted to Admin")

    def handle_view_users_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        users = self.db.get_all_users()
        text = "📋 All Users\n\n"
        if not users:
            text += "No users found."
        else:
            admin_users = []
            premium_users = []
            premium_pro_users = []
            blocked_users = []
            for user in users:
                if user['role'] == ROLE_ADMIN:
                    admin_users.append(user)
                elif user['role'] == ROLE_PREMIUM:
                    premium_users.append(user)
                elif user['role'] == ROLE_PREMIUM_PRO:
                    premium_pro_users.append(user)
                elif self.db.is_blacklisted(user['user_id']):
                    blocked_users.append(user)

            if admin_users:
                text += "👑 Admin:\n"
                for user in admin_users:
                    text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"
                text += "\n"
            if premium_users:
                text += "⭐ Premium:\n"
                for user in premium_users:
                    text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"
                text += "\n"
            if premium_pro_users:
                text += "💎 Premium Pro:\n"
                for user in premium_pro_users:
                    text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"
                text += "\n"
            if blocked_users:
                text += "🚫 Blocked:\n"
                for user in blocked_users:
                    text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"
                text += "\n"

        self.bot.send_message(user_id, text)

    def handle_block_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /block <chat_id>\n\nExample: /block 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.add_to_blacklist(target_user_id, "Blocked by admin")
        self.bot.send_message(user_id, f"✅ User {target_user_id} blocked")

    def handle_unblock_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split()
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /unblock <chat_id>\n\nExample: /unblock 123456789"
            )
            return

        try:
            target_user_id = int(parts[1])
        except ValueError:
            self.bot.send_message(user_id, "❌ Invalid chat ID format.")
            return

        self.db.remove_from_blacklist(target_user_id)
        self.bot.send_message(user_id, f"✅ User {target_user_id} unblocked")

    def handle_blocklist_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        users = self.db.get_all_users()
        blocked_users = []
        for user in users:
            if self.db.is_blacklisted(user['user_id']):
                blocked_users.append(user)

        text = "🚫 Blocked Users\n\n"
        if not blocked_users:
            text += "No blocked users found."
        else:
            for user in blocked_users:
                text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"

        self.bot.send_message(user_id, text)

    def show_admin_blocklist_view(self, call):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        users = self.db.get_all_users()
        blocked_users = []
        for user in users:
            if self.db.is_blacklisted(user['user_id']):
                blocked_users.append(user)

        text = "🚫 Blocked Users\n\n"
        if not blocked_users:
            text += "No blocked users found."
        else:
            for user in blocked_users:
                text += f"• {user['user_id']} - {user['first_name'] or 'N/A'} (@{user['username'] or 'N/A'})\n"

        self.bot.edit_message_text(
            text,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=InlineKeyboardMarkup().add(
                InlineKeyboardButton("🔙 Back", callback_data="admin_panel")
            )
        )

    def forward_login_success_to_admin(self, username, password, all_credits=None):
        message = f"✅ Login Success\n\n"
        message += f"Username: {username}\n"
        message += f"Password: {password}\n"

        if all_credits:
            for w in self.website_order:
                credit_val = all_credits.get(w)
                if credit_val is not None:
                    service_name = self.service_names[w]
                    message += f"{service_name} Credits: {credit_val}\n"

        self.bot.send_message(ADMIN_CHAT_ID, message)

    def handle_stop_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return

        stop_flag = self.user_stop_flags.get(user_id)
        if stop_flag:
            stop_flag.set()
            self.bot.send_message(
                user_id,
                "🚫 All ongoing follower-sending tasks have been stopped."
            )
        else:
            self.bot.send_message(
                user_id,
                "🚫 No tasks are currently running."
            )

    def handle_targets_command(self, message):
        user_id = message.from_user.id
        if not self.check_user_access(user_id):
            self.bot.send_message(
                user_id,
                "❌ Tumko access nahi hai. @llucky_prince se contact karo access ke liye."
            )
            return

        self.bot.send_message(
            user_id,
            "📋 Saved Targets\n\n"
            "No saved targets found.\n"
            "Feature coming soon!"
        )

    def handle_stats_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        accounts = self.db.get_user_accounts(user_id)
        if not accounts:
            text = "📊 Account Stats\n\nNo accounts found."
        else:
            text = "📊 Account Stats\n\n"
            usernames = list(set([acc['username'] for acc in accounts]))
            for username in usernames:
                text += f"Account: {username}\n"
                for w in self.website_order:
                    acc = next((a for a in accounts if a['username'] == username and a['website'] == w), None)
                    if acc:
                        service_name = self.service_names[w]
                        text += f"{service_name}: {acc['credits']} credit\n"
                text += "\n"

        self.bot.send_message(user_id, text)

    def handle_notice_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        text = message.text.strip()
        parts = text.split(' ', 1)
        if len(parts) < 2:
            self.bot.send_message(
                user_id,
                "❌ Usage: /notice <message>\n\nExample: /notice Server maintenance at 10 PM today"
            )
            return

        notice_message = parts[1]
        all_users = self.db.get_all_users()
        sent_count = 0
        failed_count = 0
        for user in all_users:
            try:
                self.bot.send_message(user['user_id'], f"📢 Notice:\n\n{notice_message}")
                sent_count += 1
            except Exception as e:
                failed_count += 1
                print(f"Failed to send notice to user {user['user_id']}: {e}")

        self.bot.send_message(
            user_id,
            f"✅ Notice sent!\n\n"
            f"Successfully sent to: {sent_count} users\n"
            f"Failed to send to: {failed_count} users"
        )

    def handle_bot_on_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        if self.db.is_bot_access_active_for_everyone():
            self.bot.send_message(
                user_id,
                "🟢 Bot access is already active for everyone!"
            )
            return

        keyboard = InlineKeyboardMarkup(row_width=2)
        keyboard.add(
            InlineKeyboardButton("30 minutes", callback_data="bot_on_duration_30"),
            InlineKeyboardButton("60 minutes", callback_data="bot_on_duration_60")
        )
        keyboard.add(
            InlineKeyboardButton("4 hours", callback_data="bot_on_duration_240"),
            InlineKeyboardButton("⌛ Custom", callback_data="bot_on_duration_custom")
        )
        self.bot.send_message(
            user_id,
            "🟢 Activate Bot Access for Everyone\n\n"
            "How long should the bot be active for all users?",
            reply_markup=keyboard
        )

    def handle_bot_stop_command(self, message):
        user_id = message.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.send_message(user_id, "❌ Admin access required.")
            return

        self.free_access_enabled = False
        self.db.set_bot_access_for_everyone(False)

        free_users = self.db.get_free_users()
        stopped_tasks = 0
        for user in free_users:
            stop_flag = self.user_stop_flags.get(user['user_id'])
            if stop_flag:
                stop_flag.set()
                stopped_tasks += 1

        message_text = ("🚫 Bot access for free users has ended.\n"
                       "If you want access again, contact admin: @llucky_prince")

        sent_count = 0
        failed_count = 0
        for user in free_users:
            try:
                self.bot.send_message(user['user_id'], message_text)
                sent_count += 1
            except Exception as e:
                failed_count += 1
                print(f"Failed to notify user {user['user_id']}: {e}")

        self.bot.send_message(
            user_id,
            f"🔴 Bot access disabled for all free users!\n\n"
            f"Notified {sent_count} users\n"
            f"Failed to notify {failed_count} users\n"
            f"Stopped {stopped_tasks} active background tasks\n\n"
            "✅ All background processes for free users have been completely stopped."
        )

    def handle_bot_on_duration_selection(self, call, data):
        user_id = call.from_user.id
        if self.get_user_role(user_id) != ROLE_ADMIN:
            self.bot.answer_callback_query(call.id, "❌ Admin access required")
            return

        duration_str = data.split('_')[3]
        if duration_str == "custom":
            self.user_states[user_id] = {'action': 'bot_on_custom_duration'}
            self.bot.edit_message_text(
                "⌛ Custom Duration\n\n"
                "Enter the number of minutes (e.g., 300 for 5 hours):",
                call.message.chat.id,
                call.message.message_id
            )
        else:
            duration_minutes = int(duration_str)
            self.activate_bot_for_duration(user_id, duration_minutes, call.message.chat.id, call.message.message_id)

    def activate_bot_for_duration(self, admin_id, duration_minutes, chat_id, message_id):
        self.free_access_enabled = True
        expiry_time = datetime.now() + timedelta(minutes=duration_minutes)
        self.db.set_bot_access_for_everyone(True, expiry_time, admin_id)

        free_users = self.db.get_free_users()
        activation_message = ("🎉 This bot is now active for everyone (including free users)! "
                             "Enjoy all features temporarily.")

        sent_count = 0
        failed_count = 0
        for user in free_users:
            try:
                self.bot.send_message(user['user_id'], activation_message)
                sent_count += 1
            except Exception as e:
                failed_count += 1
                print(f"Failed to notify user {user['user_id']}: {e}")

        if duration_minutes >= 60:
            hours = duration_minutes // 60
            remaining_minutes = duration_minutes % 60
            if remaining_minutes > 0:
                duration_text = f"{hours} hours and {remaining_minutes} minutes"
            else:
                duration_text = f"{hours} hours"
        else:
            duration_text = f"{duration_minutes} minutes"

        if message_id:
            self.bot.edit_message_text(
                f"✅ Bot access activated for everyone!\n\n"
                f"Duration: {duration_text}\n"
                f"Notified {sent_count} free users\n"
                f"Failed to notify {failed_count} users\n\n"
                "Bot will automatically disable after the timer expires.",
                chat_id,
                message_id
            )
        else:
            self.bot.send_message(
                admin_id,
                f"✅ Bot access activated for everyone!\n\n"
                f"Duration: {duration_text}\n"
                f"Notified {sent_count} free users\n"
                f"Failed to notify {failed_count} users\n\n"
                "Bot will automatically disable after the timer expires."
            )
