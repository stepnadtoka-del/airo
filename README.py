from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, ContextTypes,
    ConversationHandler, MessageHandler, filters
)
import logging
import time
import hashlib
import sqlite3
import os
import asyncio
import random
import requests
from datetime import datetime
import traceback

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', 
    level=logging.DEBUG,
    filename='bot_debug.log'
)
logger = logging.getLogger(__name__)

# 🔐 Токены и админ
BOT_TOKEN = "8256279469:AAFAUllEiuL_YRFkS2qbAx24HBi3lLfK4GM"
SUPPORT_USERNAME = "@BAYRA5436"
RECRUIT_MANAGER_USERNAME = "@BAYRA5436"
ADMIN_ID = 8174519361

# 📍 Стадии
START, CITY, PRODUCT, DISTRICT, AREA, WEIGHT, PAYMENT, CONFIRM, SUPPORT, RECRUIT, PROFILE, RULES, CAPTCHA = range(13)

# Настройки скидок
DISCOUNT_THRESHOLD = 5
PERMANENT_DISCOUNT = 0.1
CALLBACK_TIMEOUT = 300

# Кошельки для оплата
WALLETS = {
    "bitcoin": {
        "name": "Bitcoin (BTC)",
        "wallet": "bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh",
        "network": "BTC Network"
    },
    "ethereum": {
        "name": "Ethereum (ETH)",
        "wallet": "0x742d35Cc6634C0532925a3b844Bc454e4438f44e",
        "network": "ERC20"
    },
    "ton": {
        "name": "TON",
        "wallet": "UQCD39VS5jcptHL8vMjEXrzGaRcCVYto7HUn4bpAOg8xqEBI",
        "network": "TON Network"
    },
    "solana": {
        "name": "Solana (SOL)",
        "wallet": "4z8L2Zv7Sdyqj3kf6V5h2nXg9rT1wP8yB7cR6mN3pQxW4jK5",
        "network": "SOL Network"
    }
}

# ==================== БАЗА ДАННЫХ ====================

class Database:
    def __init__(self):
        self.db_name = 'bot_database.db'
        self.init_db()
    
    def get_connection(self):
        return sqlite3.connect(self.db_name)
    
    def init_db(self):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                purchases_count INTEGER DEFAULT 0,
                referral_code TEXT UNIQUE,
                referrer_id INTEGER,
                total_spent REAL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                product TEXT,
                weight TEXT,
                original_price REAL,
                final_price REAL,
                crypto_amount REAL,
                crypto_currency TEXT,
                discount_applied REAL DEFAULT 0,
                city TEXT,
                district TEXT,
                area TEXT,
                payment_method TEXT,
                wallet_address TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )''')
            
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER,
                referred_id INTEGER UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (referrer_id) REFERENCES users (user_id),
                FOREIGN KEY (referred_id) REFERENCES users (user_id)
            )''')
            
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS captcha (
                user_id INTEGER PRIMARY KEY,
                captcha_answer TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )''')
            
            conn.commit()
            logger.info("✅ База данных инициализирована")
            
        except Exception as e:
            logger.error(f"❌ Ошибка инициализации БД: {e}")
            if os.path.exists(self.db_name):
                os.remove(self.db_name)
            self.init_db()
        finally:
            conn.close()

    def create_user(self, user_id, username, first_name, last_name, referrer_id=None):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            referral_code = hashlib.md5(f"{user_id}{username}{time.time()}".encode()).hexdigest()[:8]
            
            cursor.execute('''
            INSERT OR IGNORE INTO users (user_id, username, first_name, last_name, referral_code, referrer_id)
            VALUES (?, ?, ?, ?, ?, ?)''', (user_id, username, first_name, last_name, referral_code, referrer_id))
            
            if referrer_id and referrer_id != user_id:
                try:
                    cursor.execute('INSERT OR IGNORE INTO referrals (referrer_id, referred_id) VALUES (?, ?)', (referrer_id, user_id))
                except:
                    pass
            
            conn.commit()
            return referral_code
        except Exception as e:
            logger.error(f"❌ Ошибка создания пользователя: {e}")
            return None
        finally:
            conn.close()

    def get_purchase_count(self, user_id):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT purchases_count FROM users WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"Ошибка получения количества покупок: {e}")
            return 0
        finally:
            conn.close()

    def get_referral_count(self, user_id):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM referrals WHERE referrer_id = ?', (user_id,))
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"Ошибка получения количества рефералов: {e}")
            return 0
        finally:
            conn.close()

    def get_referral_code(self, user_id):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT referral_code FROM users WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result[0] if result else None
        except Exception as e:
            logger.error(f"Ошибка получения реферального кода: {e}")
            return None
        finally:
            conn.close()

    def get_total_spent(self, user_id):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT total_spent FROM users WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"Ошибка получения общей суммы: {e}")
            return 0
        finally:
            conn.close()

    def update_purchase_count(self, user_id, amount_spent):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
            UPDATE users SET purchases_count = purchases_count + 1, total_spent = total_spent + ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?''', (amount_spent, user_id))
            conn.commit()
        except Exception as e:
            logger.error(f"❌ Ошибка обновления покупок: {e}")
        finally:
            conn.close()

    def add_purchase(self, user_id, product, weight, original_price, final_price, crypto_amount, crypto_currency, discount_applied, city, district, area, payment_method, wallet_address, status='pending'):
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
            INSERT INTO purchases (user_id, product, weight, original_price, final_price, crypto_amount, crypto_currency, discount_applied, city, district, area, payment_method, wallet_address, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', 
            (user_id, product, weight, original_price, final_price, crypto_amount, crypto_currency, discount_applied, city, district, area, payment_method, wallet_address, status))
            conn.commit()
            return cursor.lastrowid
        except Exception as e:
            logger.error(f"❌ Ошибка добавления покупки: {e}")
            return None
        finally:
            conn.close()

    def get_all_users(self):
        """Получить всех пользователей для рассылки"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT user_id, first_name, username FROM users')
            users = cursor.fetchall()
            return [{'user_id': row[0], 'first_name': row[1], 'username': row[2]} for row in users]
        except Exception as e:
            logger.error(f"❌ Ошибка получения пользователей: {e}")
            return []
        finally:
            conn.close()

    def get_user_count(self):
        """Получить количество пользователей"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM users')
            result = cursor.fetchone()
            return result[0] if result else 0
        except Exception as e:
            logger.error(f"Ошибка получения количества пользователей: {e}")
            return 0
        finally:
            conn.close()

    def save_captcha(self, user_id, answer):
        """Сохранить капчу для пользователя"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('''
            INSERT OR REPLACE INTO captcha (user_id, captcha_answer)
            VALUES (?, ?)''', (user_id, answer))
            conn.commit()
        except Exception as e:
            logger.error(f"❌ Ошибка сохранения капчи: {e}")
        finally:
            conn.close()

    def get_captcha(self, user_id):
        """Получить капчу пользователя"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT captcha_answer FROM captcha WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result[0] if result else None
        except Exception as e:
            logger.error(f"Ошибка получения капчи: {e}")
            return None
        finally:
            conn.close()

    def get_purchase_by_id(self, purchase_id):
        """Получить информацию о покупке по ID"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM purchases WHERE id = ?', (purchase_id,))
            result = cursor.fetchone()
            if result:
                return {
                    'id': result[0],
                    'user_id': result[1],
                    'product': result[2],
                    'weight': result[3],
                    'original_price': result[4],
                    'final_price': result[5],
                    'crypto_amount': result[6],
                    'crypto_currency': result[7],
                    'discount_applied': result[8],
                    'city': result[9],
                    'district': result[10],
                    'area': result[11],
                    'payment_method': result[12],
                    'wallet_address': result[13],
                    'status': result[14],
                    'created_at': result[15]
                }
            return None
        except Exception as e:
            logger.error(f"❌ Ошибка получения покупки: {e}")
            return None
        finally:
            conn.close()

    def update_purchase_status(self, purchase_id, status):
        """Обновить статус покупки"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute('UPDATE purchases SET status = ? WHERE id = ?', (status, purchase_id))
            conn.commit()
        except Exception as e:
            logger.error(f"❌ Ошибка обновления статуса покупки: {e}")
        finally:
            conn.close()

db = Database()

# ==================== КОНВЕРТЕР КРИПТОВАЛЮТ ====================

class CryptoConverter:
    @staticmethod
    async def get_crypto_price(crypto_currency):
        """Получить текущую цену криптовалюты в USDT"""
        try:
            # Используем Binance API для получения цен
            symbol = f"{crypto_currency}USDT"
            url = f"https://api.binance.com/api/v3/ticker/price?symbol={symbol}"
            
            response = requests.get(url, timeout=10)
            data = response.json()
            
            if 'price' in data:
                return float(data['price'])
            else:
                # Резервные значения на случай ошибки API
                backup_prices = {
                    'BTC': 50000.0,
                    'ETH': 3000.0,
                    'TON': 2.0,
                    'SOL': 100.0
                }
                return backup_prices.get(crypto_currency, 1.0)
                
        except Exception as e:
            logger.error(f"❌ Ошибка получения цены {crypto_currency}: {e}")
            # Резервные значения
            backup_prices = {
                'BTC': 50000.0,
                'ETH': 3000.0,
                'TON': 2.0,
                'SOL': 100.0
            }
            return backup_prices.get(crypto_currency, 1.0)

    @staticmethod
    async def convert_to_crypto(amount_usdt, crypto_currency):
        """Конвертировать USDT в криптовалюту"""
        price = await CryptoConverter.get_crypto_price(crypto_currency)
        if price:
            return amount_usdt / price
        return amount_usdt

# ==================== ГЕНЕРАТОР КАПЧИ ====================

class CaptchaGenerator:
    @staticmethod
    def generate_captcha():
        """Генерация простой математической капчи"""
        operations = ['+', '-', '*']
        operation = random.choice(operations)
        
        if operation == '+':
            a = random.randint(1, 10)
            b = random.randint(1, 10)
            answer = a + b
        elif operation == '-':
            a = random.randint(5, 15)
            b = random.randint(1, 5)
            answer = a - b
        else:  # *
            a = random.randint(1, 5)
            b = random.randint(1, 5)
            answer = a * b
        
        question = f"{a} {operation} {b}"
        return question, str(answer)

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================

async def safe_send_message(bot, chat_id, text, parse_mode="Markdown", **kwargs):
    """Безопасная отправка сообщений с обработкой ошибок Markdown"""
    try:
        logger.info(f"Попытка отправки сообщения: {text}")
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=parse_mode,
            **kwargs
        )
    except Exception as e:
        logger.error(f"Ошибка отправки сообщения: {e}")
        # Пытаемся отправить без форматирования
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=None,
            **kwargs
        )

async def notify_admin(bot, message, reply_markup=None):
    try:
        await safe_send_message(bot, chat_id=ADMIN_ID, text=message, reply_markup=reply_markup)
    except Exception as e:
        logger.error(f"❌ Ошибка отправки уведомления админу: {e}")

def is_callback_valid(context, callback_type):
    current_time = time.time()
    last_interaction = context.user_data.get('last_interaction', 0)
    return current_time - last_interaction <= CALLBACK_TIMEOUT

def update_interaction_time(context):
    context.user_data['last_interaction'] = time.time()

async def reset_state(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="🔄 *Сессия устарела*\n\nДля перезапуска бота нажмите /start",
            parse_mode="Markdown"
        )
    return ConversationHandler.END

# ==================== ДАННЫЕ ====================

cities = ["Москва", "Санкт-Петербург", "Казань", "Екатеринбург", "Новосибирск", "Нижний Новгород", "Краснодар", "Сочи", "Челябинск", "Уфа",  "Ростов-на-Дону", "Самара", "Воронеж", "Пермь", "Курск", "Тольятти", "Ульяновск", "Ижевск"]

districts = {
    "Москва": ["ЦАО", "САО", "ЮАО", "ЗАО", "ВАО", "ЮЗАО"],
    "Санкт-Петербург": ["Адмиралтейский (СПБ)", "Василеостровский (СПБ)", "Выборгский (СПБ)", "Калининский (СПБ)", "Кировский (СПБ)", "Колпинский (СПБ)", "Красносельский (СПБ)", "Кронштадтский (СПБ)", "Курортный (СПБ)", "Московский (СПБ)", "Петродворцовый (СПБ)", "Приморский (СПБ)", "Пушкинский (СПБ)", "Фрунзенский (СПБ)"],
    "Казань": ["Авиастроительный (КЗ)", "Вахитовский (КЗ)", "Кировский (КЗ)", "Московский (КЗ)", "Ново-Савиновский (КЗ)", "Приволжский (КЗ)"],
    "Екатеринбург": ["Верх-Исетский (ЕКБ)", "Железнодорожный (ЕКБ)", "Кировский (ЕКБ)"],
    "Новосибирск": ["Октябрьский (НСБ)", "Советский (НСБ)", "Дзержинский (НСБ)"],
    "Нижний Новгород": ["Нижегородский (НВ)", "Сормовский (НВ)", "Автозаводский (НВ)", "Канавинский (НV)", "Приокский (НV)" ],
    "Краснодар": ["Западный (КСД)", "Восточный (КСД)", "Южный (КСД)", "Северный (КСД)", "Фестивальный (КSД)"],
    "Сочи": ["Центр (СЧ)", "Хостинский (СЧ)", "Лазаревский (СЧ)", "Адлерский (СЧ)", "Курортный (СЧ)", "Бытха (СЧ)"],
    "Челябинск": ["Центральный (ЧБК)", "Тракторозаводский (ЧБК)", "Ленинский (ЧБК)", "Металлургический (ЧБК)", "Курчатовский (ЧБК)"],
    "Уфа": ["Дёмский (УФА)", "Калининский (УФА)", "Орджоникидзевский (УФА)"],
    "Ростов-на-Дону": ["Первомайский (РНД)", "Пролетарский (РНД)", "Ворошиловский (РНД)"],
    "Самара": ["Волжский (СР)", "Куйбышевский (СР)", "Промышленный (СР)", "Самарский (СР)"],
    "Воронеж": ["Железнодорожный (ВРЖ)", "Коминтерновский (ВРЖ)", "Левобережный (ВРЖ)", "Ленинский (ВРЖ)", "Советский (ВРЖ)", "Центральный (ВРЖ)"],
    "Пермь": ["Дзержинский (ПРМ)", "Индустриальный (ПРМ)", "Кировский (ПРМ)", "Ленинский (ПРМ)", "Мотовилихинский (ПРМ)", "Орджоникидзевский (ПРМ)", "Свердловский (ПРМ)", "Новые Ляды (ПРМ)"],
    "Курск": ["Беловский (КСК)", "Больше-Солдатский (КСК)", "Глушковский (КСК)", "Горшеченский (КСК)", "Дмитриевский (КСК)", "Золотухинский (КСК)", "Иванинский (КСК)", "Касторенский (КСК)", "Конышевский (КСК)", "Кореневский (КСК)", "Кривцовский (КСК)", "Крупецкий (КСК)", "Ленинский (КСК)", "Льговский (КСК)", "Мантуровский (КСК)", "Медвенский (КСК)", "Михайловский (КСК)", "Обоянский (極SK)", "Октябрьский (КСК)", "Поныровский (КСК)", "Рыльский (КСК)", "Солнцевский (КСК)", "Суджанский (КСК)", "Тарасовский (КСК)", "Тимский (КСК)", "Хомутовский (КСК)", "Черемисиновский (КСК)", "Щигровский (КСК)"],
    "Тольятти": ["Автозаводский (ТЛТ)", "Комсомольский (ТЛТ)", "Центральный (ТЛТ)"],
    "Ульяновск": ["Железнодорожный (УНК)", "Заволжский (УНК)", "Засвияжский (УНК)", "Ленинский (УНК)"],
    "Ижевск": ["Индустриальный (ИЖ)", "Ленинский (ИЖ)", "Октябрьский (ИЖ)", "Первомайский (ИЖ)", "Устиновский (ИЖ)"],
}

areas = {
    "ЦАО": ["Арбат", "Басманный", "Замоскворечье", "Красносельский", "Мещанский", "Пресненский", "Таганский", "Тверской", "Хамовники", "Якиманка"],
    "САО": ["Аэропорт", "Беговой", "Бескудниковский", "Войковский", "Восточное Дегунино", "Головинский", "Дмитровский", "Западное Дегунино", "Коптево", "Левобережный", "Молжаниновский", "Савеловский", "Сокол", "Тимирязевский", "Ховрино", "Хорошевский"],
    "ЮАО": ["Бирюлево Восточное", "Бирюлево Западное", "Братеево", "Даниловский", "Донской", "Зябликово", "Москворечье-Сабурово", "Нагатино-Садовники", "Нагатинский Затон", "Орехово-Борисово Северное", "Орехово-Борисово Южное", "Царицыно", "Чертаново Северное", "Чертаново Центральное", "Чертаново Южное"],
    "ЗАО": ["Внуково", "Дорогомилово", "Крылатское", "Кунцево", "Можайский", "Ново-Переделкино", "Очаково-Матвеевское", "Проспект Вернадского", "Раменки", "Солнцево", "Тропарево-Никулино", "Фили-Давыдково"],
    "ВАО": ["Богородское", "Вешняки", "Восточное Измайлово", "Восточный", "Гольяново", "Ивановское", "Измайлово", "Косино-Ухтомский", "Метрогородок", "Новогиреево", "Новокосино", "Перово", "Преображенское", "Северное Измайлово", "Соколиная Гора", "Сокольники"],
    "ЮЗАО": ["Академический", "Гагаринский", "Зюзино", "Коньково", "Котловка", "Ломоносовский", "Обручевский", "Северное Бутово", "Теплый Стан", "Черемушки", "Южное Бутово", "Ясенево"],
}

products = ["Метамфетамин", "Амфетамин", "ГАШИШ", "A PVP ИЗУМРУД", "A PVP ЯНТАРЬ", "A PVP СНЕГ", "ШИШКИ"]

product_weights = {
    "Метамфетамин": {"0.3г": 10.0, "0.5г": 18.0, "1г": 25.0, "1.5г": 40.0},
    "Амфетамин": {"0.5г": 15.0, "1г": 28.0, "2г": 50.0, "3г": 70.0},
    "ГАШИШ": {"1г": 30.0, "2г": 55.0, "3г": 80.0, "5г": 120.0},
    "A PVP ИЗУМРУД": {"0.3г": 12.0, "0.7г": 22.0, "1.2г": 35.0, "2г": 60.0},
    "A PVP ЯНТАРЬ": {"0.5г": 20.0, "1г": 35.0, "1.5г": 45.0, "2.5г": 65.0},
    "A PVP СНЕГ": {"1г": 32.0, "2г": 58.0, "3г": 85.0, "4г": 110.0},
    "ШИШКИ": {"0.5г": 14.0, "1г": 24.0, "2г": 42.0, "5г": 55.0}
}

# Описание товара
product_descriptions = {
    "Метамфетамин": "🆔 *О П И С А Н И Е / Э Ф Ф Е К Т*\n"
        "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
        "Высоко очищенный лабораторный метамфетамин рацемат,\n"
        "гидрохлорид. НЕ ПОДХОДИТ для курения. Гигроскопичен,\n"
        "рекомендуется хранить герметично. Эффекты: эйфория,\n"
        "эмпатия, повышение концентрации,снижение аппетита\n"
        "и сонливости. По окончанию эффекта — минимальный\n"
        "дискомфорт.\n\n"
        
        "✅ *Д О З И Р О В К А*\n"
        "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
        "Новичкам по 20 - 30 мг (легкая стимуляция),\n"
        "Опытным: 30 - 50 мг (средняя стимуляция).\n"
        "Свыше 100 мг ( близкио к передозировке!)\n\n"
        
        "✅ *Р Е К О М Е Н Д А Ц И И*\n"
        "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
        "⚠️ НЕ УПОТРЕБЛЯТЬ ПРИ НАРУШЕНИЯХ РАБОТЫ\n"
        "СЕРДЕЧНО-СОСУДИСТОЙ СИСТЕМЫ !\n"
        "⚠️ НЕ УПОТРЕБЛЯТЬ СОВМЕСТНО С ПРЕПАРАТАМИ,\n"
        "ПОВЫШАЮЩИМИ АРТЕРИАЛЬНОЕ ДАВЛЕНИЕ !",
    "Амфетамин": "💊 *Э Ф Ф Е К Т Ы   О Т   У П О Т Р Е Б Л Е Н И Я*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "• Стимуляция\n"
    "• Улучшение памяти, усиливается концентрация\n"
    "• Всплеск энергии\n"
    "• Отсутствие усталости, голода\n"
    "• Отличное настроения, эйфория\n"
    "• Повышение двигательной и речевой активности, работоспособности\n\n"
    
    "🔬 *Х А Р А К Т Е Р И С Т И К И*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "• Цвет – От белоснежного до кремового\n"
    "• Структура – Порошкообразный\n"
    "• Эффект удерживается в среднем 2-3 часа\n\n"
    
    "💉 *С П О С О Б Ы   У П О Т Р Е Б Л Е Н И Я   И   Д О З И Р О В К И*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n\n"
    
    "👃 *Интраназально*\n"
    "Ожидание эффекта: 10-30 мин.\n"
    "Длительность: 5-8 часов.\n"
    "Эффект: Есть приход - сильная эйфория. Резкий вход, быстрый выход.\n"
    "*Дозировка:*\n"
    "Для работы: 5-25 мг.\n"
    "Для удовольствия: 50-100 мг.\n\n"
    
    "🥤 *Перорально*\n"
    "Ожидание эффекта: 30-60 мин.\n"
    "Длительность: 8-10 часов.\n"
    "Эффект: Нет выраженного прихода. Мягкий вход и плавный выход.\n"
    "*Дозировка:*\n"
    "Для работы: 5-25 мг.\n"
    "Для удовольствия: 25-100 мг.\n\n"
    
    "💊 *Инъекционно*\n"
    "Ожидание эффекта: нет.\n"
    "Длительность: 20-30 минут на пике, затем 4-5 часов плато и спад.\n"
    "Эффект: Резкий и яркий приход с теплой волной, с \"выхлопом\" при вв.\n"
    "*Дозировка:*\n"
    "Для работы: 2-25 мг.\n"
    "Для удовольствия: 25-50 мг.\n\n"
    
    "⚠️ *Б У Д Ь Т Е   О С Т О Р О Ж Н Ы !   Н Е   П Р Е В Ы Ш А Й Т Е   Д О З У !*",
    "ГАШИШ": "➽ *Эффекты*\n\n"
    "✓ Повышение настроения и приступы откровенности. Неконтролируемый смех. Позволит окунуться в состояние блаженства.\n\n"
    "✓ Изменение восприятия окружающей среды и беззаботность.\n\n"
    "✓ Может появиться тяга к работе.\n\n"
    "✓ Часто возникает желание перекусить. Вкус еды будет непередаваем.\n\n"
    "✓ Нередко «прибивает» к дивану и пропадает чувство времени.",
    "A PVP ИЗУМРУД": "🆔 *О П И С А Н И Е / Э Ф Ф Е К Т*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Сильная физическая стимуляция, увеличение выносточивости,\n"
    "повышение активности; Выраженная когнитивная стимуляция,\n"
    "сосредоточенность, увеличение скорости реакции; Эйфория,\n"
    "болтливость, эмпатия, повышение либидо; Снижение потребности\n"
    "во сне, устранение чувства голода.\n\n"
    
    "✅ *Д О З И Р О В К А*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Дозировка при курении:\n"
    "Легкая: 2 - 5 мг\n"
    "Обычная: 5 - 15 мг\n"
    "Большая: 15 - 25 мг\n\n"
    
    "⚠️ *П Р Е Д У П Р Е Ж Д Е Н И Е*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "НЕ ПРЕВЫШАЙТЕ ДОЗИРОВКИ, ОЧЕНЬ СИЛЬНЫЙ ПРОДУКТ!\n"
    "ПОЛУЧАЙТЕ КАЙФ БЕЗ ПЕРЕДОЗА!",
    "A PVP ЯНТАРЬ": "🆔 *О П И С А Н И Е / Э Ф Ф Е К Т*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Сильная физическая стимуляция, увеличение выносточивости,\n"
    "повышение активности; Выраженная когнитивная стимуляция,\n"
    "сосредоточенность, увеличение скорости реакции; Эйфория,\n"
    "болтливость, эмпатия, повышение либидо; Снижение потребности\n"
    "во сне, устранение чувства голода.\n\n"
    
    "✅ *Д О З И Р О В К А*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Дозировка при курении:\n"
    "Легкая: 2 - 5 мг\n"
    "Обычная: 5 - 15 мг\n"
    "Большая: 15 - 25 мг\n\n"
    
    "⚠️ *П Р Е Д У П Р Е Ж Д Е Н И Е*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "НЕ ПРЕВЫШАЙТЕ ДОЗИРОВКИ, ОЧЕНЬ СИЛЬНЫЙ ПРОДУКТ!\n"
    "ПОЛУЧАЙТЕ КАЙФ БЕЗ ПЕРЕДОЗА!",
    "A PVP СНЕГ": "🆔 *О П И С А Н И Е / Э Ф Ф Е К Т*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Сильная физическая стимуляция, увеличение выносточивости,\n"
    "повышение активности; Выраженная когнитивная стимуляция,\n"
    "сосредоточенность, увеличение скорости реакции; Эйфория,\n"
    "болтливость, эмпатия, повышение либидо; Снижение потребности\n"
    "во сне, устранение чувства голода.\n\n"
    
    "✅ *Д О З И Р О В К А*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "Дозировка при курении:\n"
    "Легкая: 2 - 5 мг\n"
    "Обычная: 5 - 15 мг\n"
    "Большая: 15 - 25 мг\n\n"
    
    "⚠️ *П Р Е Д У П Р Е Ж Д Е Н И Е*\n"
    "￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣￣\n"
    "НЕ ПРЕВЫШАЙТЕ ДОЗИРОВКИ, ОЧЕНЬ СИЛЬНЫЙ ПРОДУКТ!\n"
    "ПОЛУЧАЙТЕ КАЙФ БЕЗ ПЕРЕДОЗА!",
    "ШИШКИ": "💫 *Эффекты:*\n\n"
    "• Расслабление всего тела и разума\n"
    "• Неконтролируемый смех\n"
    "• Повышение аппетита\n"
    "• Общительность\n"
    "• Легкая эйфория\n"
    "• Обострение восприятия цвета и звука\n"
    "• Желание быть добрым и миролюбивым\n\n"
    "🔬 *Характеристики:*\n\n"
    "• Высокое содержание ТГК\n"
    "• Один из мощнейших сортов\n"
    "• Мощный и приятный еловый запах"
}

# ==================== ФУНКЦИИ ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        logger.debug("🟢 Функция start вызвана")
        
        # Логируем информацию о пользователе
        user = update.effective_user
        logger.info(f"👤 Пользователь: {user.id}, {user.username}, {user.first_name}")
        
        # Проверяем базу данных
        logger.debug("🔍 Проверяем базу данных...")
        try:
            db.get_purchase_count(user.id)
            logger.debug("✅ База данных доступна")
        except Exception as db_error:
            logger.error(f"❌ Ошибка базы данных: {db_error}")
            logger.debug("🔄 Пытаемся пересоздать базу...")
            if os.path.exists('bot_database.db'):
                os.remove('bot_database.db')
            db.init_db()
        
        # Очищаем данные пользователя
        context.user_data.clear()
        update_interaction_time(context)
        
        # Создаем/обновляем пользователя в базе
        logger.debug("👥 Создаем пользователя в базе...")
        referrer_id = None
        if context.args:
            try:
                referrer_id = int(context.args[0])
                logger.debug(f"📎 Реферер: {referrer_id}")
            except:
                logger.debug("❌ Неверный формат реферера")
                pass
        
        referral_code = db.create_user(user.id, user.username, user.first_name, user.last_name, referrer_id)
        logger.debug(f"🔑 Реферальный код: {referral_code}")
        
        # Генерируем капчу
        logger.debug("🔐 Генерируем капчу...")
        captcha_question, captcha_answer = CaptchaGenerator.generate_captcha()
        db.save_captcha(user.id, captcha_answer)
        
        text = f"🔐 Проверка безопасности\n\nРешите пример: {captcha_question}"
        logger.info(f"📤 Отправляем капчу: {text}")
        
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text=text,
            parse_mode=None
        )
        
        logger.debug("✅ Функция start завершена успешно")
        return CAPTCHA
        
    except Exception as e:
        logger.error(f"🔥 КРИТИЧЕСКАЯ ОШИБКА в функции start: {e}")
        logger.error(f"📋 Traceback: {traceback.format_exc()}")
        
        # Отправляем сообщение пользователю об ошибке
        try:
            await safe_send_message(
                context.bot,
                chat_id=update.effective_chat.id,
                text="❌ Произошла техническая ошибка. Попробуйте позже или обратитесь в поддержку.",
                parse_mode=None
            )
        except Exception as send_error:
            logger.error(f"❌ Не удалось отправить сообщение об ошибке: {send_error}")
        
        return ConversationHandler.END

async def start_simple(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Упрощенная версия для тестирования"""
    try:
        print("✅ Команда /start получена!")
        
        user = update.effective_user
        print(f"👤 Пользователь: ID={user.id}, Name={user.first_name}")
        
        # Простое приветствие без капчи и базы данных
        await update.message.reply_text(
            "🎉 Бот работает! Это тестовое сообщение.",
            parse_mode="Markdown"
        )
        
        return ConversationHandler.END
        
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()
        return ConversationHandler.END

async def check_database(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Проверка состояния базы данных"""
    try:
        # Проверяем соединение с базой
        conn = db.get_connection()
        cursor = conn.cursor()
        
        # Проверяем существование таблиц
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = cursor.fetchall()
        
        table_list = "\n".join([f"• {table[0]}" for table in tables])
        
        await update.message.reply_text(
            f"📊 Состояние базы данных:\n"
            f"Таблицы:\n{table_list}\n\n"
            f"✅ База данных работает нормально",
            parse_mode="Markdown"
        )
        
        conn.close()
        
    except Exception as e:
        await update.message.reply_text(
            f"❌ Ошибка базы данных:\n{str(e)}",
            parse_mode="Markdown"
        )

async def debug_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда для получения отладочной информации"""
    user = update.effective_user
    
    info_text = (
        f"🐛 Отладочная информация:\n\n"
        f"👤 User ID: `{user.id}`\n"
        f"📛 Имя: {user.first_name}\n"
        f"📧 Username: @{user.username}\n"
        f"🕒 Время: {datetime.now()}\n"
        f"📁 Рабочая директория: `{os.getcwd()}`\n"
        f"🗄️ Файл базы: `{'существует' if os.path.exists('bot_database.db') else 'отсутствует'}`"
    )
    
    await update.message.reply_text(info_text, parse_mode="Markdown")

async def check_captcha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id
    user_answer = update.message.text.strip()
    
    correct_answer = db.get_captcha(user_id)
    
    if user_answer == correct_answer:
        # Капча пройдена
        user_mention = f"@{user.username}" if user.username else user.first_name or "друг"
        
        keyboard = [
            [InlineKeyboardButton("🛒 Заказать", callback_data="order"), InlineKeyboardButton("👤 Личный кабинет", callback_data="profile")],
            [InlineKeyboardButton("📞 Поддержка", callback_data="support"), InlineKeyboardButton("💼 Хочу работать", callback_data="recruit")],
            [InlineKeyboardButton("📋 Правила", callback_data="rules")]
        ]

        welcome_text = f"🎉 *Приветствую, {user_mention}!* 🎉\n\n✨ *Рады видеть тебя в нашем магазине!* ✨"
        
        logger.info(f"Отправка приветственного сообщения: {welcome_text}")
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text=welcome_text,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
        return START
    else:
        # Неверная капча
        captcha_question, captcha_answer = CaptchaGenerator.generate_captcha()
        db.save_captcha(user_id, captcha_answer)
        
        text = f"❌ *Неверный ответ!*\n\nПопробуйте еще раз: *{captcha_question}*"
        logger.info(f"Отправка сообщения о неверной капче: {text}")
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text=text
        )
        
        return CAPTCHA

async def handle_support_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message_text = update.message.text
    
    admin_message = (
        f"📞 *Новое обращение в поддержку:*\n\n"
        f"👤 *Пользователь:* {user.first_name} {user.last_name or ''} (@{user.username or 'нет'})\n"
        f"🆔 *ID:* {user.id}\n"
        f"📝 *Сообщение:* {message_text}"
    )
    
    await notify_admin(context.bot, admin_message)
    
    context.user_data['last_support_message'] = message_text
    update_interaction_time(context)
    
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text="✅ *Ваше сообщение отправлено!*\n\nМы ответим вам в ближайшее время.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]])
    )
    
    return SUPPORT

async def handle_recruit_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message_text = update.message.text
    
    admin_message = (
        f"💼 *Новая заявка на работу:*\n\n"
        f"👤 *Пользователь:* {user.first_name} {user.last_name or ''} (@{user.username or 'нет'})\n"
        f"🆔 *ID:* {user.id}\n"
        f"📝 *Сообщение:* {message_text}"
    )
    
    await notify_admin(context.bot, admin_message)
    
    context.user_data['last_recruit_message'] = message_text
    update_interaction_time(context)
    
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text="✅ *Ваша заявка отправлена!*\n\nМы рассмотрим её и свяжемся с вами в ближайшее время.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]])
    )
    
    return RECRUIT

async def start_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "start_buttons"):
        return await reset_state(update, context)
    
    update_interaction_time(context)

    if query.data == "order":
        keyboard = []
        half = (len(cities) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(cities):
                row.append(InlineKeyboardButton(cities[i], callback_data=f"city_{cities[i]}"))
            if i + half < len(cities):
                row.append(InlineKeyboardButton(cities[i + half], callback_data=f"city_{cities[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="🏙 *Выберите город:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CITY

    elif query.data == "support":
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="📞 *Напишите вашу проблему или вопрос:*\n\nМы ответим вам в ближайшее время!",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]])
        )
        return SUPPORT

    elif query.data == "recruit":
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="💼 *Напишите, по какой вакансии вы хотели бы работать:*\n\nМы рассмотрим вашу заявку и свяжемся с вами!",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]])
        )
        return RECRUIT

    elif query.data == "profile":
        return await profile(update, context)
        
    elif query.data == "rules":
        return await show_rules(update, context)

    return START

async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "profile"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    user = update.effective_user
    user_id = user.id
    
    purchase_count = db.get_purchase_count(user_id)
    referral_count = db.get_referral_count(user_id)
    total_spent = db.get_total_spent(user_id)
    
    remaining_purchases = max(0, DISCOUNT_THRESHOLD - purchase_count)
    bot_username = (await context.bot.get_me()).username
    referral_link = f"https://t.me/{bot_username}?start={user_id}"
    
    profile_text = (
        f"👤 *Личный кабинет*\n\n"
        f"💁 *Имя:* {user.first_name or 'Не указано'} {user.last_name or ''}\n"
        f"📊 *Количество покупок:* {purchase_count}\n"
        f"💰 *Всего потрачено:* {total_spent:.2f} USDT\n"
        f"🎯 *До постоянной скидки осталось:* {remaining_purchases} покупок\n\n"
        f"📣 *Реферальная программа:*\n"
        f"🔗 *Ваша ссылка:* `{referral_link}`\n"
        f"👥 *Приведено друзей:* {referral_count}\n\n"
        f"💎 *Ваша скидка:* {PERMANENT_DISCOUNT * 100 if purchase_count >= DISCOUNT_THRESHOLD else 0}%"
    )
    
    keyboard = [
        [InlineKeyboardButton("🛒 Хочу купить", callback_data="order_from_profile"), InlineKeyboardButton("📞 Поддержка", callback_data="support_from_profile")],
        [InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
    ]
    
    await query.message.delete()
    logger.info(f"Отправка профиля: {profile_text}")
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=profile_text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return PROFILE

async def profile_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "profile_buttons"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    if query.data == "order_from_profile":
        # Переход к выбору города
        keyboard = []
        half = (len(cities) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(cities):
                row.append(InlineKeyboardButton(cities[i], callback_data=f"city_{cities[i]}"))
            if i + half < len(cities):
                row.append(InlineKeyboardButton(cities[i + half], callback_data=f"city_{cities[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="🏙 *Выберите город:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CITY
    
    elif query.data == "support_from_profile":
        # Переход в поддержку
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="📞 *Напишите вашу проблема или вопрос:*\n\nМы ответим вам в ближайшее время!",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]])
        )
        return SUPPORT
    
    return PROFILE

async def show_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "rules"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    rules_text = (
        "📋 *ПРАВИЛА ПОДАЧИ ЖАЛОБЫ ПРИ НЕНАХОДЕ*\n\n"
        "✅ *ОБЯЗАТЕЛЬНЫЕ МАТЕРИАЛЫ ДЛА ЖАЛОБЫ:*\n"
        "✅ Фото клада что выдал бот\n"
        "✅ Фото с места с ракурса курьера и теми же ориентирами\n"
        "✅ Фото с места ДО поисков если оно было тронуто до вас\n\n"
        "✅ Скрин оплаты, он же чек\n"
        "✅ История ваших покупок скрином с главной или со страницы -\"Мои покупки\"\n"
        "✅ Детали заказа - город, район, товар, вес\n"
        "✅ Подробное описание ваших действий во время поисков\n"
        "✅ Номер вашего заказа\n\n"
        "❗️ *ПРИЧИНЫ ОТКАЗА В ПЕРЕЗАКЛАДЕ:*\n"
        "❗️ Неадекватное поведение - угрозы, мат, оскорбления\n"
        "❗️ Негативный отзыв до разрешения ситуации\n"
        "❗️ Попытка обмана магазина\n"
        "❗️ С момента покупки прошло больше 12 часов или же прекращение общения с оператором по ПЗ на вдвое больший срок (вы не отвечаете 24 часа ему)\n"
        "❗️ Передача клада третьим лица\n"
        "❗️ Отсутствие фото с места\n"
        "❗️ Вы просите перезаклад на перезаклад\n\n"
        "💎 *ЗАКЛЮЧЕНИЕ:*\n"
        "Благодарим за выбор нашего магазина!"
    )
    
    keyboard = [[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]]
    
    await query.message.delete()
    logger.info("Отправка правил")
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=rules_text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return RULES

async def city_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "city"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    city = query.data.split("_", 1)[1]
    context.user_data['city'] = city
    
    keyboard = []
    half = (len(products) + 1) // 2
    
    for i in range(half):
        row = []
        if i < len(products):
            row.append(InlineKeyboardButton(products[i], callback_data=f"product_{products[i]}"))
            if i + half < len(products):
                row.append(InlineKeyboardButton(products[i + half], callback_data=f"product_{products[i + half]}"))
            keyboard.append(row)
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_cities"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=f"🏙 *Город:* {city}\n\n💎 *Выберите товар:*",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return PRODUCT

async def product_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "product"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    product = query.data.split("_", 1)[1]
    context.user_data['product'] = product
    
    city = context.user_data.get('city')
    product_description = product_descriptions.get(product, "💎 *Качественный товар*")
    
    # Сначала показываем описание
    await query.message.delete()
    logger.info(f"Отправка описания товара: {product}")
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=f"💎 *Вы выбрали:* {product}\n\n{product_description}"
    )
    
    # Затем показываем выбор округа
    city_districts = districts.get(city, [])
    keyboard = []
    half = (len(city_districts) + 1) // 2
    
    for i in range(half):
        row = []
        if i < len(city_districts):
            row.append(InlineKeyboardButton(city_districts[i], callback_data=f"district_{city_districts[i]}"))
        if i + half < len(city_districts):
            row.append(InlineKeyboardButton(city_districts[i + half], callback_data=f"district_{city_districts[i + half]}"))
        keyboard.append(row)
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_products"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
    
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=f"🏙 *Город:* {city}\n💎 *Товар:* {product}\n\n📍 *Выберите округ:*",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return DISTRICT

async def district_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "district"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    district = query.data.split("_", 1)[1]
    context.user_data['district'] = district
    
    district_areas = areas.get(district, [])
    
    keyboard = []
    half = (len(district_areas) + 1) // 2
    
    for i in range(half):
        row = []
        if i < len(district_areas):
            row.append(InlineKeyboardButton(district_areas[i], callback_data=f"area_{district_areas[i]}"))
        if i + half < len(district_areas):
            row.append(InlineKeyboardButton(district_areas[i + half], callback_data=f"area_{district_areas[i + half]}"))
        keyboard.append(row)
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_districts"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=f"🏙 *Город:* {context.user_data['city']}\n💎 *Товар:* {context.user_data['product']}\n📍 *Округ:* {district}\n\n🗺 *Выберите район:*",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return AREA

async def area_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "area"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    area = query.data.split("_", 1)[1]
    context.user_data['area'] = area
    
    product = context.user_data['product']
    weights = product_weights.get(product, {})
    
    keyboard = []
    row = []
    for i, weight in enumerate(weights.keys()):
        row.append(InlineKeyboardButton(f"{weight} - {weights[weight]} USDT", callback_data=f"weight_{weight}"))
        if (i + 1) % 2 == 0:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    
    keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_areas"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=f"🏙 *Город:* {context.user_data['city']}\n💎 *Товар:* {product}\n📍 *Округ:* {context.user_data['district']}\n🗺 *Район:* {area}\n\n⚖️ *Выберите вес:*",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return WEIGHT

async def weight_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "weight"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    weight = query.data.split("_", 1)[1]
    context.user_data['weight'] = weight
    
    product = context.user_data['product']
    original_price = product_weights[product][weight]
    
    user_id = update.effective_user.id
    purchase_count = db.get_purchase_count(user_id)
    
    if purchase_count >= DISCOUNT_THRESHOLD:
        discount = PERMANENT_DISCOUNT
        discount_amount = original_price * discount
        final_price = original_price - discount_amount
        discount_text = f"🎯 *Постоянная скидка {discount * 100}%*: -{discount_amount:.2f} USDT"
    else:
        discount = 0
        final_price = original_price
        remaining = DISCOUNT_THRESHOLD - purchase_count
        discount_text = f"🔜 *До постоянной скидки осталось {remaining} покупок*"
    
    context.user_data['original_price'] = original_price
    context.user_data['final_price'] = final_price
    context.user_data['discount'] = discount
    
    order_summary = (
        f"📋 *Сводка заказа:*\n\n"
        f"🏙 *Город:* {context.user_data['city']}\n"
        f"📍 *Округ:* {context.user_data['district']}\n"
        f"🗺 *Район:* {context.user_data['area']}\n"
        f"💎 *Товар:* {product}\n"
        f"⚖️ *Вес:* {weight}\n\n"
        f"💰 *Цена:* {original_price:.2f} USDT\n"
        f"{discount_text}\n"
        f"💵 *Итого к оплате:* {final_price:.2f} USDT"
    )
    
    keyboard = [
        [InlineKeyboardButton("✅ Подтвердить заказ", callback_data="confirm_order")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_weights"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
    ]
    
    await query.message.delete()
    logger.info(f"Отправка сводки заказа: {order_summary}")
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=order_summary,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return CONFIRM

async def confirm_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "confirm"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    keyboard = [
        [InlineKeyboardButton("₿ Bitcoin", callback_data="payment_bitcoin")],
        [InlineKeyboardButton("Ξ Ethereum", callback_data="payment_ethereum")],
        [InlineKeyboardButton("💎 TON", callback_data="payment_ton")],
        [InlineKeyboardButton("🔷 Solana", callback_data="payment_solana")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_order_summary"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
    ]
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text="💳 *Выберите способ оплаты:*",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    return PAYMENT

async def payment_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "payment"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    payment_method = query.data.split("_", 1)[1]
    wallet_info = WALLETS[payment_method]
    
    context.user_data['payment_method'] = wallet_info['name']
    context.user_data['wallet_address'] = wallet_info['wallet']
    
    user = update.effective_user
    user_id = user.id
    
    city = context.user_data['city']
    district = context.user_data['district']
    area = context.user_data['area']
    product = context.user_data['product']
    weight = context.user_data['weight']
    final_price = context.user_data['final_price']
    original_price = context.user_data['original_price']
    discount = context.user_data['discount']
    
    # Конвертируем в криптовалюту
    crypto_currency = payment_method.upper()
    if crypto_currency == 'BITCOIN':
        crypto_currency = 'BTC'
    elif crypto_currency == 'ETHEREUM':
        crypto_currency = 'ETH'
    elif crypto_currency == 'TON':
        crypto_currency = 'TON'
    elif crypto_currency == 'SOLANA':
        crypto_currency = 'SOL'
    
    crypto_amount = await CryptoConverter.convert_to_crypto(final_price, crypto_currency)
    context.user_data['crypto_amount'] = crypto_amount
    context.user_data['crypto_currency'] = crypto_currency
    
    # Сохраняем заказ в базу
    purchase_id = db.add_purchase(
        user_id, product, weight, original_price, final_price, 
        crypto_amount, crypto_currency, discount, city, district, area, 
        wallet_info['name'], wallet_info['wallet'], 'pending'
    )
    
    context.user_data['purchase_id'] = purchase_id
    
    invoice_text = (
        f"🧾 *СЧЕТ НА ОПЛАТУ*\n\n"
        f"👤 *Клиент:* {user.first_name} (@{user.username or 'нет'})\n"
        f"🏙 *Город:* {city}\n"
        f"📍 *Округ:* {district}\n"
        f"🗺 *Район:* {area}\n"
        f"💎 *Товар:* {product}\n"
        f"⚖️ *Вес:* {weight}\n"
        f"💵 *Сумма:* {final_price:.2f} USDT\n"
        f"💰 *В криптовалюте:* {crypto_amount:.8f} {crypto_currency}\n\n"
        f"💳 *Способ оплаты:* {wallet_info['name']}\n"
        f"🌐 *Сеть:* {wallet_info['network']}\n"
        f"📧 *Кошелек:* `{wallet_info['wallet']}`\n\n"
        f"⚠️ *ВНИМАНИЕ:*\n"
        f"• Отправляйте точную сумму: *{crypto_amount:.8f} {crypto_currency}*\n"
        f"• Проверяйте адрес кошелька перед отправкой\n"
        f"• После оплата ожидайте подтверждения\n"
        f"• При проблемах обращайтесь в поддержку\n\n"
        f"✅ *После оплаты координаты клада будут отправлены автоматически*"
    )
    
    keyboard = [
        [InlineKeyboardButton("✅ Я оплатил", callback_data="paid")],
        [InlineKeyboardButton("📞 Поддержка", callback_data="support_from_payment")],
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_payment"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
    ]
    
    await query.message.delete()
    logger.info(f"Отправка счета на оплату для заказа #{purchase_id}")
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text=invoice_text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    # Уведомление админу
    admin_message = (
        f"🛒 *НОВЫЙ ЗАКАЗ*\n\n"
        f"👤 *Клиент:* {user.first_name} (@{user.username or 'нет'})\n"
        f"🆔 *ID:* {user_id}\n"
        f"🏙 *Город:* {city}\n"
        f"📍 *Округ:* {district}\n"
        f"🗺 *Район:* {area}\n"
        f"💎 *Товар:* {product}\n"
        f"⚖️ *Вес:* {weight}\n"
        f"💵 *Сумма:* {final_price:.2f} USDT\n"
        f"💰 *В криптовалюте:* {crypto_amount:.8f} {crypto_currency}\n"
        f"💳 *Оплата:* {wallet_info['name']}\n"
        f"📧 *Кошелек:* {wallet_info['wallet']}\n"
        f"📋 *ID заказа:* {purchase_id}"
    )
    
    await notify_admin(context.bot, admin_message)
    
    return CONFIRM

async def paid_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "paid"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    purchase_id = context.user_data.get('purchase_id')
    user = update.effective_user
    
    # Создаем клавиатуру для админа
    admin_keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Оплачено", callback_data=f"admin_confirm_{purchase_id}")],
        [InlineKeyboardButton("❌ Не оплачено", callback_data=f"admin_reject_{purchase_id}")]
    ])
    
    admin_message = (
        f"💰 *КЛИЕНТ УТВЕРЖДАЕТ ЧТО ОПЛАТИЛ*\n\n"
        f"👤 *Клиент:* {user.first_name} (@{user.username or 'нет'})\n"
        f"🆔 *ID:* {user.id}\n"
        f"📋 *ID заказа:* {purchase_id}\n"
        f"💳 *Метод:* {context.user_data.get('payment_method', 'Неизвестно')}\n"
        f"💵 *Сумма USDT:* {context.user_data.get('final_price', 0):.2f}\n"
        f"💰 *Сумма крипто:* {context.user_data.get('crypto_amount', 0):.8f} {context.user_data.get('crypto_currency', '')}\n\n"
        f"⚠️ *Проверьте поступление средств!*"
    )
    
    await notify_admin(context.bot, admin_message, admin_keyboard)
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text="✅ *Ваша оплата принята в обработку!*\n\n"
             "⏳ *Ожидайте подтверждения платежа администратором...*\n\n"
             "📦 *Как только платеж будет подтвержден, вы получите координаты клада.*\n\n"
             "⏰ *Обычно это занимает 10-30 минут.*",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📞 Поддержка", callback_data="support_from_paid")],
            [InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
        ])
    )
    
    return ConversationHandler.END

async def handle_admin_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка подтверждения оплаты администратором"""
    query = update.callback_query
    await query.answer()
    
    if update.effective_user.id != ADMIN_ID:
        return
    
    data = query.data
    if data.startswith("admin_confirm_"):
        purchase_id = int(data.split("_")[2])
        purchase = db.get_purchase_by_id(purchase_id)
        
        if purchase:
            # Обновляем статус заказа
            db.update_purchase_status(purchase_id, "paid")
            db.update_purchase_count(purchase['user_id'], purchase['final_price'])
            
            # Уведомляем клиента
            try:
                text = "✅ *Ваш платеж подтвержден!*\n\n" \
                       "📦 *Заказ оплачен, ожидайте ответа от оператора с координатами.*\n\n" \
                       "⏰ *Обычно это занимает 10-30 минут.*\n\n" \
                       "📞 *Если прошло более 30 минут, обратитесь в поддержку.*"
                
                logger.info(f"Отправка подтверждения оплаты клиенту {purchase['user_id']}")
                await safe_send_message(
                    context.bot,
                    chat_id=purchase['user_id'],
                    text=text,
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("📞 Поддержка", callback_data="support_from_paid")],
                        [InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
                    ])
                )
            except Exception as e:
                logger.error(f"❌ Ошибка отправки уведомления клиенту: {e}")
                # Сообщаем админу об ошибке
                await query.message.reply_text(
                    f"❌ Не удалось уведомить клиента {purchase['user_id']}: {e}"
                )
            
            await query.message.edit_text(
                text=f"✅ *Платеж подтвержден для заказа #{purchase_id}*\n\n"
                     f"👤 Клиент уведомлен о подтверждении оплаты.",
                parse_mode="Markdown"
            )
    
    elif data.startswith("admin_reject_"):
        purchase_id = int(data.split("_")[2])
        purchase = db.get_purchase_by_id(purchase_id)
        
        if purchase:
            # Обновляем статус заказа
            db.update_purchase_status(purchase_id, "rejected")
            
            # Уведомляем клиента
            try:
                text = "❌ *Платеж не подтвержден!*\n\n" \
                       "⚠️ *Счет не оплачен или оплата не поступила.*\n\n" \
                       "🔍 *Пожалуйста, проверьте:*\n" \
                       "• Правильность введенных данных\n" \
                       "• Сумму оплаты\n" \
                       "• Адрес кошелька\n\n" \
                       "⏰ *Проверка оплаты занимает от 10 до 20 минут.*\n\n" \
                       "📞 *Если вы уверены что оплатили, обратитесь в поддержку.*"
                
                logger.info(f"Отправка отклонения оплаты клиенту {purchase['user_id']}")
                await safe_send_message(
                    context.bot,
                    chat_id=purchase['user_id'],
                    text=text,
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("📞 Поддержка", callback_data="support_from_rejected")],
                        [InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
                    ])
                )
            except Exception as e:
                logger.error(f"❌ Ошибка отправки уведомления клиенту: {e}")
                # Сообщаем админу об ошибке
                await query.message.reply_text(
                    f"❌ Не удалось уведомить клиента {purchase['user_id']}: {e}"
                )
            
            await query.message.edit_text(
                text=f"❌ *Платеж отклонен для заказа #{purchase_id}*\n\n"
                     f"👤 Клиент уведомлен о проблеме с оплатой.",
                parse_mode="Markdown"
            )

async def handle_support_from_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    await query.message.delete()
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text="📞 *Напишите вашу проблему или вопрос:*\n\nМы ответим вам в ближайшее время!",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Назад к оплате", callback_data="back_to_payment")]])
    )
    
    return SUPPORT

async def handle_back_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if not is_callback_valid(context, "back"):
        return await reset_state(update, context)
    
    update_interaction_time(context)
    
    if query.data == "back_start":
        return await start(update, context)
    
    elif query.data == "back_to_cities":
        # Возврат к выбору городов
        keyboard = []
        half = (len(cities) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(cities):
                row.append(InlineKeyboardButton(cities[i], callback_data=f"city_{cities[i]}"))
            if i + half < len(cities):
                row.append(InlineKeyboardButton(cities[i + half], callback_data=f"city_{cities[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="🏙 *Выберите город:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CITY
    
    elif query.data == "back_to_products":
        # Возврат к выбору товаров
        city = context.user_data.get('city')
        keyboard = []
        half = (len(products) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(products):
                row.append(InlineKeyboardButton(products[i], callback_data=f"product_{products[i]}"))
            if i + half < len(products):
                row.append(InlineKeyboardButton(products[i + half], callback_data=f"product_{products[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_cities"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text=f"🏙 *Город:* {city}\n\n💎 *Выберите товар:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return PRODUCT
    
    elif query.data == "back_to_districts":
        # Возврат к выбору округов
        city = context.user_data.get('city')
        product = context.user_data.get('product')
        city_districts = districts.get(city, [])
        
        keyboard = []
        half = (len(city_districts) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(city_districts):
                row.append(InlineKeyboardButton(city_districts[i], callback_data=f"district_{city_districts[i]}"))
            if i + half < len(city_districts):
                row.append(InlineKeyboardButton(city_districts[i + half], callback_data=f"district_{city_districts[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_products"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text=f"🏙 *Город:* {city}\n💎 *Товар:* {product}\n\n📍 *Выберите округ:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return DISTRICT
    
    elif query.data == "back_to_areas":
        # Возврат к выбору районов
        city = context.user_data.get('city')
        product = context.user_data.get('product')
        district = context.user_data.get('district')
        district_areas = areas.get(district, [])
        
        keyboard = []
        half = (len(district_areas) + 1) // 2
        
        for i in range(half):
            row = []
            if i < len(district_areas):
                row.append(InlineKeyboardButton(district_areas[i], callback_data=f"area_{district_areas[i]}"))
            if i + half < len(district_areas):
                row.append(InlineKeyboardButton(district_areas[i + half], callback_data=f"area_{district_areas[i + half]}"))
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_districts"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text=f"🏙 *Город:* {city}\n💎 *Товар:* {product}\n📍 *Округ:* {district}\n\n🗺 *Выберите район:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return AREA
    
    elif query.data == "back_to_weights":
        # Возврат к выбору весов
        city = context.user_data.get('city')
        product = context.user_data.get('product')
        district = context.user_data.get('district')
        area = context.user_data.get('area')
        weights = product_weights.get(product, {})
        
        keyboard = []
        row = []
        for i, weight in enumerate(weights.keys()):
            row.append(InlineKeyboardButton(f"{weight} - {weights[weight]} USDT", callback_data=f"weight_{weight}"))
            if (i + 1) % 2 == 0:
                keyboard.append(row)
                row = []
        if row:
            keyboard.append(row)
        
        keyboard.append([InlineKeyboardButton("🔙 Назад", callback_data="back_to_areas"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")])
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text=f"🏙 *Город:* {city}\n💎 *Товар:* {product}\n📍 *Округ:* {district}\n🗺 *Район:* {area}\n\n⚖️ *Выберите вес:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return WEIGHT

    elif query.data == "back_to_order_summary":
        # Возврат к сводке заказа
        city = context.user_data.get('city')
        district = context.user_data.get('district')
        area = context.user_data.get('area')
        product = context.user_data.get('product')
        weight = context.user_data.get('weight')
        original_price = context.user_data.get('original_price')
        final_price = context.user_data.get('final_price')
        discount = context.user_data.get('discount', 0)
        
        user_id = update.effective_user.id
        purchase_count = db.get_purchase_count(user_id)
        
        if purchase_count >= DISCOUNT_THRESHOLD:
            discount_text = f"🎯 *Постоянная скидка {discount * 100}%*: -{original_price * discount:.2f} USDT"
        else:
            remaining = DISCOUNT_THRESHOLD - purchase_count
            discount_text = f"🔜 *До постоянной скидки осталось {remaining} покупок*"
        
        order_summary = (
            f"📋 *Сводка заказа:*\n\n"
            f"🏙 *Город:* {city}\n"
            f"📍 *Округ:* {district}\n"
            f"🗺 *Район:* {area}\n"
            f"💎 *Товар:* {product}\n"
            f"⚖️ *Вес:* {weight}\n\n"
            f"💰 *Цена:* {original_price:.2f} USDT\n"
            f"{discount_text}\n"
            f"💵 *Итого к оплате:* {final_price:.2f} USDT"
        )
        
        keyboard = [
            [InlineKeyboardButton("✅ Подтвердить заказ", callback_data="confirm_order")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_weights"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
        ]
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text=order_summary,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return CONFIRM
    
    elif query.data == "back_to_payment":
        # Возврат к выбору способа оплаты
        keyboard = [
            [InlineKeyboardButton("₿ Bitcoin", callback_data="payment_bitcoin")],
            [InlineKeyboardButton("Ξ Ethereum", callback_data="payment_ethereum")],
            [InlineKeyboardButton("💎 TON", callback_data="payment_ton")],
            [InlineKeyboardButton("🔷 Solana", callback_data="payment_solana")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_order_summary"), InlineKeyboardButton("🔙 Главное меню", callback_data="back_start")]
        ]
        
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="💳 *Выберите способ оплаты:*",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return PAYMENT
    
    return START

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text="❌ *Диалог прерван*\n\nИспользуйте /start чтобы начать заново."
    )
    return ConversationHandler.END

async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /broadcast для администратора"""
    user_id = update.effective_user.id
    
    if user_id != ADMIN_ID:
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text="❌ У вас нет прав для выполнения этой команды."
        )
        return
    
    if not context.args:
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text="❌ Использование: /broadcast <текст сообщения>"
        )
        return
    
    message_text = " ".join(context.args)
    
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text="📢 *Начинаю рассылку...*"
    )
    
    # Получаем всех пользователей
    users = db.get_all_users()
    total_users = len(users)
    sent_count = 0
    failed_count = 0
    
    # Отправляем сообщение каждому пользователю
    for user in users:
        try:
            await safe_send_message(
                context.bot,
                chat_id=user['user_id'],
                text=f"📢 *ОБЪЯВЛЕНИЕ ОТ АДМИНИСТРАЦИИ*\n\n{message_text}"
            )
            sent_count += 1
        except Exception as e:
            logger.error(f"❌ Ошибка отправки сообщения пользователю {user['user_id']}: {e}")
            failed_count += 1
        
        # Небольшая задержка чтобы не превысить лимиты Telegram
        await asyncio.sleep(0.1)
    
    # Отчет администратору
    report_message = (
        f"📊 *Отчет о рассылке завершен*\n\n"
        f"✅ *Отправлено успешно:* {sent_count}\n"
        f"❌ *Не удалось отправить:* {failed_count}\n"
        f"👥 *Всего пользователей:* {total_users}"
    )
    
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text=report_message
    )

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /stats для администратора"""
    user_id = update.effective_user.id
    
    if user_id != ADMIN_ID:
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text="❌ У вас нет прав для выполнения этой команды."
        )
        return
    
    total_users = db.get_user_count()
    users = db.get_all_users()
    
    stats_message = (
        f"📊 *Статистика бота*\n\n"
        f"👥 *Всего пользователей:* {total_users}\n\n"
        f"📋 *Последние 5 пользователей:*\n"
    )
    
    # Добавляем информацию о последних 5 пользователях
    for i, user in enumerate(users[-5:], 1):
        stats_message += f"{i}. {user['first_name']} (@{user['username'] or 'нет'}) - ID: {user['user_id']}\n"
    
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text=stats_message
    )

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Ошибка: {context.error}", exc_info=context.error)
    
    try:
        if update and update.effective_chat:
            await safe_send_message(
                context.bot,
                chat_id=update.effective_chat.id,
                text="❌ *Произошла ошибка*\n\nПожалуйста, попробуйте позже или начните заново с /start"
            )
    except:
        pass

# ==================== ГЛОБАЛЬНЫЕ ОБРАБОТЧИКИ ====================

async def global_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Глобальный обработчик callback-запросов для кнопок вне ConversationHandler"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    
    # Обрабатываем кнопку "Поддержка" из меню после оплаты
    if query.data == "support_from_paid":
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="📞 *Напишите вашу проблему или вопрос:*\n\nМы ответим вам в ближайшее время!",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start_global")]])
        )
        # Сохраняем состояние для обработки следующего сообщения
        context.user_data['awaiting_support'] = True
        return
    
    # Обрабатываем кнопку "Главное меню" отовсюду
    elif query.data == "back_start" or query.data == "back_start_global":
        # Полностью перезапускаем бота, сбрасывая все состояния
        context.user_data.clear()
        return await start(update, context)
    
    # Обрабатываем кнопку "Поддержка" из других мест
    elif query.data == "support_from_rejected":
        await query.message.delete()
        await safe_send_message(
            context.bot,
            chat_id=query.message.chat_id,
            text="📞 *Напишите вашу проблему с оплатой:*\n\nМы поможем вам разобраться!",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start_global")]])
        )
        context.user_data['awaiting_support'] = True
        return
    
    # Если callback не обработан, отправляем сообщение о перезапуске
    await safe_send_message(
        context.bot,
        chat_id=query.message.chat_id,
        text="🔄 *Сессия устарела*\n\nДля перезапуска бота нажмите /start",
        parse_mode="Markdown"
    )

async def global_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Глобальный обработчик сообщений для поддержки вне ConversationHandler"""
    if 'awaiting_support' in context.user_data and context.user_data['awaiting_support']:
        # Обрабатываем сообщение в поддержку
        user = update.effective_user
        message_text = update.message.text
        
        admin_message = (
            f"📞 *Новое обращение в поддержку:*\n\n"
            f"👤 *Пользователь:* {user.first_name} {user.last_name or ''} (@{user.username or 'нет'})\n"
            f"🆔 *ID:* {user.id}\n"
            f"📝 *Сообщение:* {message_text}"
        )
        
        await notify_admin(context.bot, admin_message)
        
        context.user_data['last_support_message'] = message_text
        context.user_data['awaiting_support'] = False
        
        await safe_send_message(
            context.bot,
            chat_id=update.effective_chat.id,
            text="✅ *Ваше сообщение отправлено!*\n\nМы ответим вам в ближайшее время.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Главное меню", callback_data="back_start_global")]])
        )
        return
    
    # Если сообщение не обработано, предлагаем начать заново
    await safe_send_message(
        context.bot,
        chat_id=update.effective_chat.id,
        text="🤖 *Бот ожидает команды*\n\nИспользуйте /start чтобы начать работу с ботом."
    )

# ==================== ОСНОВНАЯ ФУНКЦИЯ ====================

def main():
    application = Application.builder().token(BOT_TOKEN).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            CAPTCHA: [MessageHandler(filters.TEXT & ~filters.COMMAND, check_captcha)],
            START: [CallbackQueryHandler(start_buttons, pattern="^(order|support|recruit|profile|rules)$")],
            CITY: [CallbackQueryHandler(city_selected, pattern="^city_")],
            PRODUCT: [CallbackQueryHandler(product_selected, pattern="^product_")],
            DISTRICT: [CallbackQueryHandler(district_selected, pattern="^district_")],
            AREA: [CallbackQueryHandler(area_selected, pattern="^area_")],
            WEIGHT: [CallbackQueryHandler(weight_selected, pattern="^weight_")],
            CONFIRM: [
                CallbackQueryHandler(confirm_order, pattern="^confirm_order$"),
                CallbackQueryHandler(paid_confirmation, pattern="^paid$")
            ],
            PAYMENT: [CallbackQueryHandler(payment_selected, pattern="^payment_")],
            SUPPORT: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_support_message)],
            RECRUIT: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_recruit_message)],
            PROFILE: [CallbackQueryHandler(profile_buttons, pattern="^(order_from_profile|support_from_profile)$")],
            RULES: [CallbackQueryHandler(show_rules, pattern="^rules$")]
        },
        fallbacks=[
            CallbackQueryHandler(handle_back_button, pattern="^back_"),
            CallbackQueryHandler(handle_support_from_payment, pattern="^support_from_payment$"),
            CallbackQueryHandler(handle_admin_confirmation, pattern="^admin_(confirm|reject)_"),
            CommandHandler('cancel', cancel),
            CommandHandler('start', start)
        ],
        allow_reentry=True
    )
    
    # Добавляем глобальные обработчики для callback-запросов вне ConversationHandler
    application.add_handler(CallbackQueryHandler(global_callback_handler, pattern="^(support_from_paid|back_start|back_start_global|support_from_rejected)$"))
    
    # Добавляем глобальный обработчик сообщений
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, global_message_handler))
    
    # Добавляем диагностические команды
    application.add_handler(CommandHandler("debug", debug_info))
    application.add_handler(CommandHandler("check_db", check_database))
    application.add_handler(CommandHandler("test", start_simple))
    
    # Добавляем обработчики команд
    application.add_handler(CommandHandler("broadcast", broadcast_command))
    application.add_handler(CommandHandler("stats", stats_command))
    
    # Обработчик ошибок
    application.add_error_handler(error_handler)
    
    logger.info("🤖 Бот запущен с расширенной диагностикой!")
    application.run_polling()

if __name__ == '__main__':
    main()
