import os
import json
import random
import base64
import asyncio
import logging
from datetime import datetime, timedelta, timezone, date
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from openai import AsyncOpenAI
from pypdf import PdfReader
from docx import Document

# === НАСТРОЙКИ БЕРУТСЯ ИЗ ENVIRONMENT НА RENDER ===
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")

SBER_PHONE = "+7 965 609-96-60"
OZON_PHONE = "+7 965 068-56-73"
RECIPIENT_NAME = "Бабаханов С. С."
DAILY_PRO_LIMIT = 40
# =================================================

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

client = AsyncOpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api." + "groq.com" + "/openai/v1"
)

user_cache = {}
user_state = {}      # 'feedback' | 'wait_receipt' | None
pending_pay = {}     # uid -> {"days": int, "exact_amount": float, "price_str": str}
daily_usage = {}     # (uid, "YYYY-MM-DD") -> count

PLANS = {
    7: {"base": 199, "label_ru": "⚡ 7 дней — 199 ₽", "label_tj": "⚡ 7 рӯз — 199 ₽", "label_uz": "⚡ 7 kun — 199 ₽", "label_en": "⚡ 7 days — 199 ₽", "label_zh": "⚡ 7天 — 199 ₽"},
    30: {"base": 349, "label_ru": "🔥 30 дней (Сессия) — 349 ₽", "label_tj": "🔥 30 рӯз (Сессия) — 349 ₽", "label_uz": "🔥 30 kun (Sessiya) — 349 ₽", "label_en": "🔥 30 days (Exam) — 349 ₽", "label_zh": "🔥 30天 (考试季) — 349 ₽"},
    365: {"base": 1490, "label_ru": "👑 1 год (2 сессии) — 1 490 ₽", "label_tj": "👑 1 сол (2 сессия) — 1 490 ₽", "label_uz": "👑 1 yil (2 sessiya) — 1 490 ₽", "label_en": "👑 1 year (2 Semesters) — 1 490 ₽", "label_zh": "👑 1年 (全年两学期) — 1 490 ₽"}
}

LANG_NAMES = {
    "tj": "Tajik (Тоҷикӣ)",
    "uz": "Uzbek (O'zbekcha)",
    "ru": "Russian (Русский)",
    "en": "English",
    "zh": "Chinese (Simplified 中文)"
}

UI = {
    "ru": {
        "welcome": "Салом! Я <b>Устод-AI</b> — твой наставник для сессии и экзаменов.\n\n1️⃣ Выбери язык объяснений:\n2️⃣ Отправь текст, фото, голос или <b>файл с билетами (.pdf, .docx, .txt)</b>:",
        "welcome_trial": "Салом! Я <b>Устод-AI</b> — твой наставник для сессии и экзаменов.\n\n🎉 <b>Подарок активирован: 3 дня безлимитного PRO-доступа бесплатно!</b>\n1️⃣ Выбери язык объяснений:\n2️⃣ Отправь билет, тест, фото или <b>файл (.pdf, .docx, .txt)</b>:",
        "lang_set": "✅ Язык установлен: <b>Русский</b>.\nВыбери своё направление или сразу отправь задание / файл:",
        "fac_set": "✅ Направление: <b>{fac}</b>.\nОтправь вопрос, файл (.pdf/.docx) или фото билета!",
        "mode_answer": "💡 Полный ответ",
        "mode_cheat": "📝 Шпаргалка",
        "mode_exam": "🎓 Экзаменатор",
        "btn_faculty": "🏛️ Направление",
        "btn_pro": "⭐ Тарифы PRO",
        "btn_lang": "🌐 Язык",
        "btn_wish": "💬 Пожелания",
        "btn_clear": "🗑️ Очистить",
        "mode_switched": "Режим переключён: <b>{mode}</b>. Отправь тему, файл или фото!",
        "cleared": "🧹 Контекст очищен. <b>Устод-AI</b> готов к новому предмету!",
        "choose_fac": "Выбери профильное направление:",
        "choose_lang": "Выбери язык объяснений:",
        "fac_it": "💻 IT и точные науки",
        "fac_med": "🩺 Медицина и биология",
        "fac_law": "⚖️ Право и экономика",
        "fac_hum": "📚 Гуманитарные и языки",
        "photo_wait": "🔍 Читаю скриншот и готовлю разбор...",
        "doc_wait": "📄 Читаю файл и готовлю разбор...",
        "doc_unsupported": "⚠️ Поддерживаются файлы форматов <b>.pdf</b>, <b>.docx</b> и <b>.txt</b> (до 15 МБ).",
        "doc_empty": "⚠️ Не удалось извлечь текст из файла (возможно, внутри отсканированные картинки — отправь их как фото).",
        "receipt_checking": "🔍 Проверяю чек и сумму автоматически...",
        "receipt_duplicate": "⛔ <b>Этот чек уже был использован ранее!</b>\nПовторная отправка одного и того же скриншота запрещена.",
        "free_left_msg": "\n\n<i>🎁 Осталось бесплатных разборов: {n} из 3</i>",
        "daily_cap": "⏳ Достигнут дневной лимит PRO ({n} разборов в сутки). Новый лимит откроется завтра!",
        "wish_prompt": "✍️ Напиши одним сообщением, что стоит <b>добавить или убрать</b> в Устод-AI (или отправь «Отмена»):",
        "wish_thanks": "✅ Спасибо! Твоё пожелание передано создателю бота.",
        "paywall": (
            "🔒 <b>Бесплатные 3 дня PRO-доступа закончились!</b>\n\n"
            "Обычный исполнитель берёт <b>15 000 – 30 000 ₽</b> за сессию, а с <b>Устод-AI</b> ты закрываешь все предметы в десятки раз дешевле:\n\n"
            "• ⚡ <b>7 дней (Экспресс)</b> — <b>199 ₽</b>\n"
            "• 🔥 <b>30 дней (Сессия PRO)</b> — <b>349 ₽</b>\n"
            "• 👑 <b>1 год (2 сессии)</b> — <b>1 490 ₽</b>\n\n"
            "👇 <b>Выбери подходящий тариф ниже:</b>"
        ),
        "plan_instr": (
            "💳 Тариф: <b>{plan_name}</b>\n\n"
            "1️⃣ ⚠️ Переведите <b>ТОЧНУЮ СУММУ с копейками: <code>{exact_price}</code> ₽</b>\n"
            "<i>(Копейки нужны для мгновенной автоматической проверки без комментариев к переводу)</i>\n\n"
            "2️⃣ Перевод по СБП на любой из банков (нажмите на номер, чтобы скопировать):\n"
            "🟢 <b>Сбербанк:</b> <code>{sber}</code>\n"
            "🔵 <b>Озон Банк:</b> <code>{ozon}</code>\n"
            "👤 <b>Получатель:</b> {recipient}\n\n"
            "3️⃣ Сразу отправьте сюда <b>скриншот или фото чека</b>:"
        ),
        "receipt_sent": "⏳ Чек отправлен на ручную проверку. Обычно активация занимает 1–5 минут.",
        "pro_activated": "🎉 <b>Тариф Устод-AI PRO активирован на {days} дн.!</b>\nУдачи на сессии — отправляй любые билеты, файлы и тесты!",
        "pro_rejected": "❌ Оплата по чеку не подтверждена или доступ отозван. Проверь перевод и отправь корректный скриншот.",
        "err": "⚠️ Не удалось обработать запрос. Попробуй ещё раз через пару секунд!"
    },
    "tj": {
        "welcome": "Салом! Ман <b>Устод-AI</b> — роҳнамои ту барои сессия ва имтиҳонҳо.\n\n1️⃣ Забонро интихоб кун:\n2️⃣ Савол, овоз, акс ё <b>файл (.pdf, .docx, .txt)</b> фирист.",
        "welcome_trial": "Салом! Ман <b>Устод-AI</b> — роҳнамои ту барои сессия ва имтиҳонҳо.\n\n🎉 <b>Тӯҳфа фаъол шуд: 3 рӯз дастрасии бемаҳдуди PRO ройгон!</b>\n1️⃣ Забонро интихоб кун:\n2️⃣ Ҳар гуна билет, акс ё <b>файл (.pdf, .docx)</b> фирист:",
        "lang_set": "✅ Забон: <b>Тоҷикӣ</b>.\nСамти таҳсилро интихоб кун ё супориш/файлро фирист:",
        "fac_set": "✅ Самт: <b>{fac}</b>.\nСавол, файл (.pdf/.docx) ё акси билетро фирист!",
        "mode_answer": "💡 Ҷавоби пурра",
        "mode_cheat": "📝 Шпаргалка",
        "mode_exam": "🎓 Имтиҳонгир",
        "btn_faculty": "🏛️ Самт",
        "btn_pro": "⭐ Таърифаҳои PRO",
        "btn_lang": "🌐 Забон",
        "btn_wish": "💬 Пешниҳодҳо",
        "btn_clear": "🗑️ Тоза кардан",
        "mode_switched": "Реҷа: <b>{mode}</b>. Мавзӯъ, файл ё аксро фирист!",
        "cleared": "🧹 Таърих тоза шуд!",
        "choose_fac": "Самти касбиро интихоб кун:",
        "choose_lang": "Забони шарҳро интихоб кун:",
        "fac_it": "💻 IT ва илмҳои дақиқ",
        "fac_med": "🩺 Тиб ва биология",
        "fac_law": "⚖️ Ҳуқуқ ва иқтисод",
        "fac_hum": "📚 Илмҳои гуманитарӣ ва забонҳо",
        "photo_wait": "🔍 Аксро мехонам...",
        "doc_wait": "📄 Файлро мехонам ва ҷавоб омода мекунам...",
        "doc_unsupported": "⚠️ Танҳо файлҳои <b>.pdf</b>, <b>.docx</b> ва <b>.txt</b> қабул карда мешаванд.",
        "doc_empty": "⚠️ Аз файл матн ёфт нашуд (агар дарунаш расм бошад, онро ҳамчун акс фиристед).",
        "receipt_checking": "🔍 Чек ва маблағро ба таври худкор месанҷам...",
        "receipt_duplicate": "⛔ <b>Ин чек аллакай истифода шудааст!</b>\nИстифодаи дубораи як скриншот манъ аст.",
        "free_left_msg": "\n\n<i>🎁 Ҳаллҳои ройгони боқимонда: {n} аз 3</i>",
        "daily_cap": "⏳ Лимити рӯзонаи PRO ({n} ҳал дар як шабонарӯз) ба охир расид.",
        "wish_prompt": "✍️ Бо як паём навис, ки дар Устод-AI чӣ бояд <b>илова ё хориҷ</b> карда шавад:",
        "wish_thanks": "✅ Ташаккур! Пешниҳоди ту ба созандаи бот фиристода шуд.",
        "paywall": (
            "🔒 <b>3 рӯзи ройгони PRO ба охир расид!</b>\n\n"
            "Таърифаи мувофиқро интихоб кун:\n\n"
            "• ⚡ <b>7 рӯз</b> — <b>199 ₽</b>\n"
            "• 🔥 <b>30 рӯз (Сессия)</b> — <b>349 ₽</b>\n"
            "• 👑 <b>1 сол (2 сессия)</b> — <b>1 490 ₽</b>\n\n"
            "👇 <b>Таърифаро интихоб кунед:</b>"
        ),
        "plan_instr": (
            "💳 Таърифа: <b>{plan_name}</b>\n\n"
            "1️⃣ ⚠️ <b>МАБЛАҒИ ДАҚИҚРО бо тинҳояш гузаронед: <code>{exact_price}</code> ₽</b>\n\n"
            "2️⃣ Интиқол тавассути СБП ба яке аз бонкҳо:\n"
            "🟢 <b>Сбербанк:</b> <code>{sber}</code>\n"
            "🔵 <b>Озон Банк:</b> <code>{ozon}</code>\n"
            "👤 <b>Қабулкунанда:</b> {recipient}\n\n"
            "3️⃣ Ҳозир ба ин ҷо <b>скриншот ё акси чекро</b> фиристед:"
        ),
        "receipt_sent": "⏳ Чек барои санҷиш фиристода шуд! Фаъолсозӣ 1–5 дақиқа мегирад.",
        "pro_activated": "🎉 <b>Таърифаи Устод-AI PRO барои {days} рӯз фаъол шуд!</b>",
        "pro_rejected": "❌ Пардохт тасдиқ нашуд. Лутфан чеки дурустро фиристед.",
        "err": "⚠️ Хатогӣ рӯй дод. Лутфан дубора кӯшиш кунед!"
    },
    "uz": {
        "welcome": "Salom! Men <b>Ustod-AI</b> — sessiya va imtihonlar uchun ustozingizman.\n\n1️⃣ Tilni tanlang:\n2️⃣ Savol, ovoz, rasm yoki <b>fayl (.pdf, .docx, .txt)</b> yuboring.",
        "welcome_trial": "Salom! Men <b>Ustod-AI</b> — sessiya va imtihonlar uchun ustozingizman.\n\n🎉 <b>Bonus faollashdi: 3 kun cheksiz PRO bepul!</b>\n1️⃣ Tilni tanlang:\n2️⃣ Istalgan bilet, rasm yoki <b>fayl (.pdf, .docx)</b> yuboring:",
        "lang_set": "✅ Til: <b>O'zbekcha</b>.\nYo'nalishni tanlang yoki topshiriq/fayl yuboring:",
        "fac_set": "✅ Yo'nalish: <b>{fac}</b>.\nSavol, fayl (.pdf/.docx) yoki bilet rasmini yuboring!",
        "mode_answer": "💡 To'liq javob",
        "mode_cheat": "📝 Shpargalka",
        "mode_exam": "🎓 Imtihonchi",
        "btn_faculty": "🏛️ Yo'nalish",
        "btn_pro": "⭐ PRO Tariflar",
        "btn_lang": "🌐 Til",
        "btn_wish": "💬 Takliflar",
        "btn_clear": "🗑️ Tozalash",
        "mode_switched": "Rejim: <b>{mode}</b>. Mavzu, fayl yoki rasm yuboring!",
        "cleared": "🧹 Suhbat tozalandi!",
        "choose_fac": "Mutaxassislik yo'nalishini tanlang:",
        "choose_lang": "Tushuntirish tilini tanlang:",
        "fac_it": "💻 IT va aniq fanlar",
        "fac_med": "🩺 Tibbiyot va biologiya",
        "fac_law": "⚖️ Huquq va iqtisodiyot",
        "fac_hum": "📚 Gumanitar fanlar va tillar",
        "photo_wait": "🔍 Rasmni o'qiyapman...",
        "doc_wait": "📄 Faylni o'qib javob tayyorlayapman...",
        "doc_unsupported": "⚠️ Faqat <b>.pdf</b>, <b>.docx</b> va <b>.txt</b> fayllar qo'llab-quvvatlanadi.",
        "doc_empty": "⚠️ Fayldan matn topilmadi (agar ichida rasm bo'lsa, uni rasm sifatida yuboring).",
        "receipt_checking": "🔍 Chek va summa avtomatik tekshirilmoqda...",
        "receipt_duplicate": "⛔ <b>Bu chek avval ishlatilgan!</b>\nBir xil skrinshotni qayta yuborish taqiqlangan.",
        "free_left_msg": "\n\n<i>🎁 Qolgan bepul yechimlar: {n} / 3</i>",
        "daily_cap": "⏳ Kunlik PRO limiti ({n} ta yechim) tugadi.",
        "wish_prompt": "✍️ Ustod-AI ga nima <b>qo'shish yoki olib tashlash</b> kerakligini yozing:",
        "wish_thanks": "✅ Rahmat! Taklifingiz bot yaratuvchisiga yuborildi.",
        "paywall": (
            "🔒 <b>3 kunlik bepul PRO tugadi!</b>\n\n"
            "Qulay tarifni tanlang:\n\n"
            "• ⚡ <b>7 kun</b> — <b>199 ₽</b>\n"
            "• 🔥 <b>30 kun (Sessiya)</b> — <b>349 ₽</b>\n"
            "• 👑 <b>1 yil (2 sessiya)</b> — <b>1 490 ₽</b>\n\n"
            "👇 <b>Tarifni tanlang:</b>"
        ),
        "plan_instr": (
            "💳 Tarif: <b>{plan_name}</b>\n\n"
            "1️⃣ ⚠️ <b>ANIQ SUMMANI tiyinlari bilan o'tkazing: <code>{exact_price}</code> ₽</b>\n\n"
            "2️⃣ SBP orqali istalgan bankka o'tkazing:\n"
            "🟢 <b>Sberbank:</b> <code>{sber}</code>\n"
            "🔵 <b>Ozon Bank:</b> <code>{ozon}</code>\n"
            "👤 <b>Qabul qiluvchi:</b> {recipient}\n\n"
            "3️⃣ Shu yerga <b>chek skrinshotini</b> yuboring:"
        ),
        "receipt_sent": "⏳ Chek tekshirishga yuborildi! 1–5 daqiqada faollashadi.",
        "pro_activated": "🎉 <b>Ustod-AI PRO tarifi {days} kunga faollashtirildi!</b>",
        "pro_rejected": "❌ To'lov tasdiqlanmadi. To'g'ri chek rasmini yuboring.",
        "err": "⚠️ Xatolik yuz berdi. Qayta urinib ko'ring!"
    },
    "en": {
        "welcome": "Hello! I am <b>Ustod-AI</b> — your exam mentor.\n\n1️⃣ Choose your language:\n2️⃣ Send a question via text, voice, photo, or <b>file (.pdf, .docx, .txt)</b>.",
        "welcome_trial": "Hello! I am <b>Ustod-AI</b> — your exam mentor.\n\n🎉 <b>Welcome bonus activated: 3 days of unlimited PRO for free!</b>\n1️⃣ Choose your language:\n2️⃣ Send any exam ticket, photo, or <b>file (.pdf, .docx)</b>:",
        "lang_set": "✅ Language: <b>English</b>.\nChoose your field or send your question / file:",
        "fac_set": "✅ Field: <b>{fac}</b>.\nSend your question, file (.pdf/.docx), or exam photo!",
        "mode_answer": "💡 Full Answer",
        "mode_cheat": "📝 Cheat Sheet",
        "mode_exam": "🎓 Examiner",
        "btn_faculty": "🏛️ Field",
        "btn_pro": "⭐ PRO Plans",
        "btn_lang": "🌐 Language",
        "btn_wish": "💬 Feedback",
        "btn_clear": "🗑️ Clear",
        "mode_switched": "Mode: <b>{mode}</b>. Send a topic, file, or photo!",
        "cleared": "🧹 Context cleared!",
        "choose_fac": "Choose your field of study:",
        "choose_lang": "Choose response language:",
        "fac_it": "💻 IT & Exact Sciences",
        "fac_med": "🩺 Medicine & Biology",
        "fac_law": "⚖️ Law & Economics",
        "fac_hum": "📚 Humanities & Languages",
        "photo_wait": "🔍 Reading image...",
        "doc_wait": "📄 Reading document and preparing solution...",
        "doc_unsupported": "⚠️ Supported file formats: <b>.pdf</b>, <b>.docx</b>, and <b>.txt</b> (up to 15 MB).",
        "doc_empty": "⚠️ Could not extract text from this file (if it contains scanned images, send them as photos).",
        "receipt_checking": "🔍 Verifying receipt & exact amount...",
        "receipt_duplicate": "⛔ <b>This receipt has already been used!</b>\nReusing the same screenshot is not allowed.",
        "free_left_msg": "\n\n<i>🎁 Free solutions left: {n} of 3</i>",
        "daily_cap": "⏳ Daily PRO limit ({n} solutions/day) reached.",
        "wish_prompt": "✍️ Write what we should <b>add or remove</b> in Ustod-AI:",
        "wish_thanks": "✅ Thank you! Your feedback has been sent to the creator.",
        "paywall": (
            "🔒 <b>Your 3-day free PRO trial has ended!</b>\n\n"
            "Choose a plan for your exams:\n\n"
            "• ⚡ <b>7 days</b> — <b>199 ₽</b>\n"
            "• 🔥 <b>30 days (Exam Session)</b> — <b>349 ₽</b>\n"
            "• 👑 <b>1 year (2 Semesters)</b> — <b>1 490 ₽</b>\n\n"
            "👇 <b>Select your plan below:</b>"
        ),
        "plan_instr": (
            "💳 Plan: <b>{plan_name}</b>\n\n"
            "1️⃣ ⚠️ Transfer the <b>EXACT AMOUNT: <code>{exact_price}</code> ₽</b>\n\n"
            "2️⃣ Transfer via SBP to either bank:\n"
            "🟢 <b>Sberbank:</b> <code>{sber}</code>\n"
            "🔵 <b>Ozon Bank:</b> <code>{ozon}</code>\n"
            "👤 <b>Recipient:</b> Babakhanov S. S. ({recipient})\n\n"
            "3️⃣ Send your <b>payment receipt screenshot</b> right here:"
        ),
        "receipt_sent": "⏳ Receipt sent for manual review! Activation takes 1–5 minutes.",
        "pro_activated": "🎉 <b>Ustod-AI PRO activated for {days} days!</b>",
        "pro_rejected": "❌ Payment could not be verified. Please send a valid screenshot.",
        "err": "⚠️ Could not process request. Please try again!"
    },
    "zh": {
        "welcome": "你好！我是 <b>Ustod-AI</b> 考试导师。\n\n1️⃣ 请选择语言：\n2️⃣ 发送文字、语音、考题照片或<b>文档 (.pdf, .docx, .txt)</b>。",
        "welcome_trial": "你好！我是 <b>Ustod-AI</b> 考试导师。\n\n🎉 <b>新人专属福利已激活：免费畅享3天无限 PRO 版！</b>\n1️⃣ 请选择语言：\n2️⃣ 发送任何考题、照片或<b>文档 (.pdf, .docx)</b>：",
        "lang_set": "✅ 语言：<b>中文</b>。\n请选择专业方向或直接发送题目/文档：",
        "fac_set": "✅ 方向：<b>{fac}</b>。\n请发送问题、文档 (.pdf/.docx) 或考题照片！",
        "mode_answer": "💡 完整解答",
        "mode_cheat": "📝 速记小抄",
        "mode_exam": "🎓 模拟考官",
        "btn_faculty": "🏛️ 专业方向",
        "btn_pro": "⭐ PRO 套餐",
        "btn_lang": "🌐 语言",
        "btn_wish": "💬 意见反馈",
        "btn_clear": "🗑️ 清空记录",
        "mode_switched": "模式：<b>{mode}</b>。请发送题目、文档或照片！",
        "cleared": "🧹 对话已清空！",
        "choose_fac": "请选择专业领域：",
        "choose_lang": "请选择讲解语言：",
        "fac_it": "💻 IT与理工科",
        "fac_med": "🩺 医学与生物",
        "fac_law": "⚖️ 法律与经济",
        "fac_hum": "📚 人文与语言",
        "photo_wait": "🔍 正在识别图片...",
        "doc_wait": "📄 正在读取文档并生成解答...",
        "doc_unsupported": "⚠️ 仅支持 <b>.pdf</b>、<b>.docx</b> 和 <b>.txt</b> 格式文件（15MB以内）。",
        "doc_empty": "⚠️ 无法从文档中提取文字（若为扫描图片请直接发送照片）。",
        "receipt_checking": "🔍 正在自动核验付款金额与凭证...",
        "receipt_duplicate": "⛔ <b>该付款凭证已被使用过！</b>\n禁止重复使用同一张截图。",
        "free_left_msg": "\n\n<i>🎁 剩余免费次数：{n} / 3</i>",
        "daily_cap": "⏳ 今日 PRO 额度（每日{n}次）已用完。",
        "wish_prompt": "✍️ 请留言告诉我们希望在 Ustod-AI 中<b>增加或删除</b>什么功能：",
        "wish_thanks": "✅ 谢谢！你的建议已发送给开发者。",
        "paywall": (
            "🔒 <b>3天免费 PRO 试用已结束！</b>\n\n"
            "请选择考试季套餐：\n\n"
            "• ⚡ <b>7天体验</b> — <b>199 ₽</b>\n"
            "• 🔥 <b>30天考试季</b> — <b>349 ₽</b>\n"
            "• 👑 <b>1年全年两学期</b> — <b>1 490 ₽</b>\n\n"
            "👇 <b>请在下方选择套餐：</b>"
        ),
        "plan_instr": (
            "💳 套餐：<b>{plan_name}</b>\n\n"
            "1️⃣ ⚠️ 请转账<b>准确金额（含小数）：<code>{exact_price}</code> ₽</b>\n\n"
            "2️⃣ 通过 SBP 向以下任一银行转账：\n"
            "🟢 <b>Sberbank（储蓄银行）：</b> <code>{sber}</code>\n"
            "🔵 <b>Ozon Bank：</b> <code>{ozon}</code>\n"
            "👤 <b>收款人：</b> {recipient}\n\n"
            "3️⃣ 请直接在此发送<b>付款截图</b>："
        ),
        "receipt_sent": "⏳ 凭证已提交人工审核！通常1–5分钟内开通。",
        "pro_activated": "🎉 <b>Ustod-AI PRO 套餐已开通 {days} 天！</b>",
        "pro_rejected": "❌ 付款未通过核验，请发送正确的转账截图。",
        "err": "⚠️ 处理失败，请稍后重试！"
    }
}

FACULTY_PROMPTS = {
    "it": "Computer Science, Programming, Mathematics, Physics, and Engineering. Provide clean formulas, step-by-step calculations, and commented code.",
    "med": "Medicine, Anatomy, Pharmacology, Clinical Practice, and Biology. Include accurate medical and Latin terminology, mechanisms, and clinical logic.",
    "law": "Law, Jurisprudence, Economics, Finance, and Accounting. Structure answers with legal definitions, principles, economic formulas, and practical examples.",
    "hum": "Humanities, History, Pedagogy, Philology, and Foreign Languages. Provide structured arguments, key dates/concepts, and clear academic style."
}

MODE_PROMPTS = {
    "answer": "Give a complete, structured, high-scoring university exam answer: 1) Core definition/thesis, 2) Step-by-step explanation or solution, 3) Key takeaway for the professor.",
    "cheat": "Create a compact ultra-clear cheat sheet (шпаргалка) for quick memorization before an exam: bullet points, key terms, formulas, and a 3-sentence summary.",
    "exam": "Act as a strict yet supportive university professor. Ask 1–2 targeted exam questions on the user's topic, evaluate their answer, point out gaps, and give a grade (1-5)."
}

def sb_headers():
    key = SUPABASE_KEY.strip()
    h = {"apikey": key, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates"}
    if key.startswith("eyJ"):
        h["Authorization"] = f"Bearer {key}"
    return h

async def get_user(uid: int) -> tuple[dict, bool]:
    if uid in user_cache:
        return user_cache[uid], False
    is_new = True
    data = {
        "user_id": uid,
        "lang": "ru",
        "faculty": "it",
        "mode": "answer",
        "history": [],
        "free_left": 0,
        "pro_until": None,
        "source": "organic"
    }
    if SUPABASE_KEY.strip():
        url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/student_users?user_id=eq.{uid}&select=*"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, headers=sb_headers(), timeout=6) as r:
                    if r.status == 200:
                        rows = await r.json()
                        if rows:
                            is_new = False
                            row = rows[0]
                            if row.get("free_left") is None:
                                row["free_left"] = 0
                            data.update(row)
        except Exception as e:
            logging.error(f"DB load err: {e}")
    user_cache[uid] = data
    return data, is_new

async def save_user(uid: int):
    data = user_cache.get(uid)
    if not data or not SUPABASE_KEY.strip():
        return
    url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/student_users"
    payload = {
        "user_id": uid,
        "lang": data["lang"],
        "faculty": data["faculty"],
        "mode": data["mode"],
        "free_left": data.get("free_left", 0),
        "pro_until": data.get("pro_until"),
        "source": data.get("source", "organic"),
        "history": (data.get("history") or [])[-12:]
    }
    try:
        async with aiohttp.ClientSession() as s:
            await s.post(url, json=payload, headers=sb_headers(), timeout=6)
    except Exception as e:
        logging.error(f"DB save err: {e}")

async def save_feedback(uid: int, username: str, lang: str, text: str):
    if not SUPABASE_KEY.strip():
        return
    url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/student_feedback"
    payload = {"user_id": uid, "username": username, "lang": lang, "message": text}
    try:
        async with aiohttp.ClientSession() as s:
            await s.post(url, json=payload, headers=sb_headers(), timeout=6)
    except Exception as e:
        logging.error(f"Feedback save err: {e}")

async def is_receipt_duplicate(file_uid: str, fingerprint: str) -> bool:
    if not SUPABASE_KEY.strip():
        return False
    base = SUPABASE_URL.rstrip("/")
    try:
        async with aiohttp.ClientSession() as s:
            u1 = f"{base}/rest/v1/used_receipts?file_unique_id=eq.{file_uid}&select=id"
            async with s.get(u1, headers=sb_headers(), timeout=6) as r1:
                if r1.status == 200 and len(await r1.json()) > 0:
                    return True
            if fingerprint:
                u2 = f"{base}/rest/v1/used_receipts?receipt_fingerprint=eq.{fingerprint}&select=id"
                async with s.get(u2, headers=sb_headers(), timeout=6) as r2:
                    if r2.status == 200 and len(await r2.json()) > 0:
                        return True
    except Exception as e:
        logging.error(f"Dup check err: {e}")
    return False

async def register_receipt(uid: int, file_uid: str, fingerprint: str, days: int, amount: str):
    if not SUPABASE_KEY.strip():
        return
    url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/used_receipts"
    payload = {
        "user_id": uid,
        "file_unique_id": file_uid,
        "receipt_fingerprint": fingerprint or file_uid,
        "plan_days": days,
        "amount": amount
    }
    try:
        async with aiohttp.ClientSession() as s:
            await s.post(url, json=payload, headers=sb_headers(), timeout=6)
    except Exception as e:
        logging.error(f"Register receipt err: {e}")

async def verify_receipt_with_ai(b64_img: str, expected_amount: float) -> dict:
    prompt = (
        f"Analyze this Russian bank transfer receipt screenshot (Sberbank / Ozon Bank / SBP). "
        f"Check carefully:\n"
        f"1. Is it a completed/successful money transfer receipt?\n"
        f"2. Read the exact transferred amount with kopecks (e.g. 349.24 or 349,24). Expected amount: {expected_amount:.2f}. "
        f"Set amount_ok=true ONLY if the exact rubles and kopecks match {expected_amount:.2f}!\n"
        f"3. Is the recipient Babakhanov (Бабаханов) or phone ending in 9660 or 5673?\n"
        f"4. Extract transaction date & time string (e.g. '23.12.2026_07:25_{expected_amount:.2f}') or document/receipt number to form a unique fingerprint.\n"
        f"Respond ONLY with valid JSON: "
        f'{{"is_receipt": true, "amount_ok": true, "recipient_ok": true, "detected_amount": "349.24", "fingerprint": "2026-12-23_07:25_349.24", "summary": "brief note"}}'
    )
    try:
        resp = await client.chat.completions.create(
            model="qwen/qwen3.8-27b",
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
                ]
            }],
            temperature=0.1,
            max_tokens=300
        )
        raw = (resp.choices[0].message.content or "").strip()
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start != -1 and end > start:
            return json.loads(raw[start:end])
    except Exception as e:
        logging.warning(f"AI receipt check err: {e}")
    return {"is_receipt": False, "amount_ok": False, "recipient_ok": False, "detected_amount": "?", "fingerprint": "", "summary": "AI parse failed"}

def extract_text_from_file(path: str, ext: str) -> str:
    text_parts = []
    if ext == ".pdf":
        reader = PdfReader(path)
        for page in reader.pages[:25]:
            t = page.extract_text() or ""
            if t.strip():
                text_parts.append(t.strip())
    elif ext == ".docx":
        doc = Document(path)
        for p in doc.paragraphs:
            if p.text.strip():
                text_parts.append(p.text.strip())
        for table in doc.tables:
            for row in table.rows:
                row_txt = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_txt:
                    text_parts.append(row_txt)
    elif ext == ".txt":
        for enc in ("utf-8", "cp1251", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    text_parts.append(f.read())
                break
            except Exception:
                continue
    return "\n".join(text_parts).strip()

async def send_long_message(message: types.Message, text: str, parse_mode: str = "HTML"):
    max_len = 4000
    if len(text) <= max_len:
        try:
            await message.answer(text, parse_mode=parse_mode)
        except Exception:
            await message.answer(text)
        return
    chunks = [text[i:i + max_len] for i in range(0, len(text), max_len)]
    for ch in chunks:
        try:
            await message.answer(ch, parse_mode=parse_mode)
        except Exception:
            await message.answer(ch)

def has_active_pro(user: dict) -> bool:
    if ADMIN_ID and user.get("user_id") == ADMIN_ID:
        return True
    pro_str = user.get("pro_until")
    if not pro_str:
        return False
    try:
        dt = datetime.fromisoformat(pro_str.replace("Z", "+00:00"))
        return dt > datetime.now(timezone.utc)
    except Exception:
        return False

def main_kb(lang: str):
    u = UI.get(lang, UI["ru"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=u["mode_answer"]), KeyboardButton(text=u["mode_cheat"])],
            [KeyboardButton(text=u["mode_exam"]), KeyboardButton(text=u["btn_faculty"])],
            [KeyboardButton(text=u["btn_pro"]), KeyboardButton(text=u["btn_wish"])],
            [KeyboardButton(text=u["btn_lang"]), KeyboardButton(text=u["btn_clear"])]
        ],
        resize_keyboard=True
    )

def paywall_kb(lang: str):
    key = f"label_{lang}" if f"label_{lang}" in PLANS[30] else "label_ru"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=PLANS[7][key], callback_data="plan_7")],
        [InlineKeyboardButton(text=PLANS[30][key], callback_data="plan_30")],
        [InlineKeyboardButton(text=PLANS[365][key], callback_data="plan_365")]
    ])

def lang_inline_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇹🇯 Тоҷикӣ", callback_data="setlang_tj"),
         InlineKeyboardButton(text="🇺🇿 O'zbekcha", callback_data="setlang_uz")],
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="setlang_ru"),
         InlineKeyboardButton(text="🇬🇧 English", callback_data="setlang_en")],
        [InlineKeyboardButton(text="🇨🇳 中文", callback_data="setlang_zh")]
    ])

def faculty_inline_kb(lang: str):
    u = UI.get(lang, UI["ru"])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=u["fac_it"], callback_data="setfac_it")],
        [InlineKeyboardButton(text=u["fac_med"], callback_data="setfac_med")],
        [InlineKeyboardButton(text=u["fac_law"], callback_data="setfac_law")],
        [InlineKeyboardButton(text=u["fac_hum"], callback_data="setfac_hum")]
    ])

def build_system_prompt(user: dict) -> str:
    lang_code = user.get("lang", "ru")
    target_lang = LANG_NAMES.get(lang_code, "Russian")
    fac_prompt = FACULTY_PROMPTS.get(user.get("faculty", "it"), FACULTY_PROMPTS["it"])
    mode_prompt = MODE_PROMPTS.get(user.get("mode", "answer"), MODE_PROMPTS["answer"])
    return (
        f"You are Ustod-AI, an elite university professor and personal exam mentor. "
        f"Field of expertise: {fac_prompt}\n"
        f"Task mode: {mode_prompt}\n\n"
        f"ACCURACY & TRANSLATION PROTOCOL (CRITICAL):\n"
        f"1. First, read and solve the problem internally in the ORIGINAL language of the image/document/text (e.g., Chinese, English, or Russian) to ensure 100% mathematical, logical, and academic accuracy.\n"
        f"2. Do NOT output your internal scratchpad. Output the final response strictly in {target_lang}.\n"
        f"3. When translating technical/academic terms into {target_lang} (especially Tajik or Uzbek), keep key international or original Chinese/English terms in parentheses (e.g., 'ҳадди функсия (极限 / limit)') so the student understands both the explanation in their native language and the exact term required by their foreign professor.\n"
        f"4. If target language is Uzbek, use standard Uzbek Latin script by default, unless the user wrote their text prompt in Uzbek Cyrillic.\n"
        f"5. For multiple-choice tests or numbered exam tickets, always state the exact question number and option letter/number first (e.g., 1. ✅ A), followed by a clear explanation in {target_lang}."
    )

async def ask_llm(messages: list, is_vision: bool = False) -> str:
    models = (
        ["qwen/qwen3.8-27b", "meta-models/muse-spark-open"]
        if is_vision else
        ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
    )
    last_err = ""
    for m in models:
        try:
            resp = await client.chat.completions.create(
                model=m,
                messages=messages,
                temperature=0.3,
                max_tokens=1800
            )
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return txt
        except Exception as e:
            last_err = f"{m}: {e}"
            logging.warning(f"Model {m} failed: {e}")
    raise Exception(last_err)

async def check_quota_or_paywall(message: types.Message, user: dict) -> bool:
    uid = user["user_id"]
    if ADMIN_ID and uid == ADMIN_ID:
        return True
    if has_active_pro(user):
        today_key = (uid, date.today().isoformat())
        if daily_usage.get(today_key, 0) >= DAILY_PRO_LIMIT:
            await message.answer(UI[user["lang"]]["daily_cap"].format(n=DAILY_PRO_LIMIT))
            return False
        return True
    if user.get("free_left", 0) > 0:
        return True
    u = UI[user["lang"]]
    await message.answer(u["paywall"], parse_mode="HTML", reply_markup=paywall_kb(user["lang"]))
    return False

async def consume_quota(uid: int, user: dict) -> str:
    if ADMIN_ID and uid == ADMIN_ID:
        return ""
    if has_active_pro(user):
        today_key = (uid, date.today().isoformat())
        daily_usage[today_key] = daily_usage.get(today_key, 0) + 1
        return ""
    left = max(0, user.get("free_left", 0) - 1)
    user["free_left"] = left
    await save_user(uid)
    return UI[user["lang"]]["free_left_msg"].format(n=left)

@dp.message(CommandStart())
async def cmd_start(message: types.Message, command: CommandObject):
    uid = message.from_user.id
    user_state[uid] = None
    user_cache.pop(uid, None)
    user, is_new = await get_user(uid)

    ref_arg = (command.args or "").strip().lower()
    trial_given = False

    if is_new:
        user["source"] = ref_arg[:30] if ref_arg else "organic"
        user["pro_until"] = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        trial_given = True
        await save_user(uid)
    elif ref_arg == "insta" and user.get("source") != "insta":
        user["source"] = "insta"
        if not has_active_pro(user):
            user["pro_until"] = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
            trial_given = True
        await save_user(uid)

    u = UI.get(user["lang"], UI["ru"])
    welcome_text = u["welcome_trial"] if trial_given else u["welcome"]
    await message.answer(welcome_text, parse_mode="HTML", reply_markup=lang_inline_kb())

@dp.message(F.text.startswith("/vip"))
async def cmd_vip(message: types.Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование: <code>/vip ID_ПОЛЬЗОВАТЕЛЯ</code>", parse_mode="HTML")
        return
    target_uid = int(parts[1])
    target_user, _ = await get_user(target_uid)
    target_user["pro_until"] = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()
    await save_user(target_uid)
    await message.answer(f"✅ Безлимит на 365 дней выдан пользователю <code>{target_uid}</code>!", parse_mode="HTML")
    try:
        await bot.send_message(target_uid, UI[target_user["lang"]]["pro_activated"].format(days=365), parse_mode="HTML")
    except Exception:
        pass

@dp.callback_query(F.data.startswith("plan_"))
async def cb_choose_plan(call: types.CallbackQuery):
    uid = call.from_user.id
    days = int(call.data.split("_")[1])
    user, _ = await get_user(uid)
    lang = user["lang"]
    plan = PLANS.get(days, PLANS[30])
    key = f"label_{lang}" if f"label_{lang}" in plan else "label_ru"

    kopecks = random.randint(11, 98)
    exact_amount = round(plan["base"] + kopecks / 100.0, 2)
    exact_str = f"{exact_amount:.2f}"

    pending_pay[uid] = {"days": days, "exact_amount": exact_amount, "price_str": f"{exact_str} ₽"}
    user_state[uid] = "wait_receipt"

    await call.message.answer(
        UI[lang]["plan_instr"].format(
            plan_name=plan[key],
            exact_price=exact_str,
            sber=SBER_PHONE,
            ozon=OZON_PHONE,
            recipient=RECIPIENT_NAME
        ),
        parse_mode="HTML"
    )
    await call.answer()

@dp.callback_query(F.data.startswith("approve_"))
async def cb_approve_pro(call: types.CallbackQuery):
    if ADMIN_ID and call.from_user.id != ADMIN_ID:
        await call.answer("Нет доступа", show_alert=True)
        return
    parts = call.data.split("_")
    target_uid = int(parts[1])
    days = int(parts[2]) if len(parts) > 2 else 30

    target_user, _ = await get_user(target_uid)
    target_user["pro_until"] = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    await save_user(target_uid)

    await call.message.edit_caption(
        caption=(call.message.caption or "") + f"\n\n✅ <b>АКТИВИРОВАНО НА {days} ДНЕЙ</b>",
        parse_mode="HTML"
    )
    try:
        await bot.send_message(
            target_uid,
            UI[target_user["lang"]]["pro_activated"].format(days=days),
            parse_mode="HTML"
        )
    except Exception:
        pass
    await call.answer(f"Активировано на {days} дн.!")

@dp.callback_query(F.data.startswith("reject_"))
async def cb_reject_pro(call: types.CallbackQuery):
    if ADMIN_ID and call.from_user.id != ADMIN_ID:
        await call.answer("Нет доступа", show_alert=True)
        return
    target_uid = int(call.data.split("_")[1])
    target_user, _ = await get_user(target_uid)
    target_user["pro_until"] = None
    await save_user(target_uid)

    await call.message.edit_caption(
        caption=(call.message.caption or "") + "\n\n❌ <b>ОТКЛОНЕНО / ДОСТУП ОТОЗВАН</b>",
        parse_mode="HTML"
    )
    try:
        await bot.send_message(target_uid, UI[target_user["lang"]]["pro_rejected"], parse_mode="HTML")
    except Exception:
        pass
    await call.answer("Отклонено")

@dp.callback_query(F.data.startswith("setlang_"))
async def cb_set_lang(call: types.CallbackQuery):
    uid = call.from_user.id
    lang = call.data.split("_")[1]
    user, _ = await get_user(uid)
    user["lang"] = lang
    await save_user(uid)
    u = UI[lang]
    await call.message.answer(u["lang_set"], parse_mode="HTML", reply_markup=main_kb(lang))
    await call.message.answer(u["choose_fac"], reply_markup=faculty_inline_kb(lang))
    await call.answer()

@dp.callback_query(F.data.startswith("setfac_"))
async def cb_set_fac(call: types.CallbackQuery):
    uid = call.from_user.id
    fac = call.data.split("_")[1]
    user, _ = await get_user(uid)
    user["faculty"] = fac
    await save_user(uid)
    u = UI[user["lang"]]
    await call.message.answer(u["fac_set"].format(fac=u["fac_" + fac]), parse_mode="HTML", reply_markup=main_kb(user["lang"]))
    await call.answer()

@dp.message(F.document)
async def handle_document(message: types.Message):
    uid = message.from_user.id
    user, _ = await get_user(uid)
    u = UI[user["lang"]]

    if not await check_quota_or_paywall(message, user):
        return

    doc = message.document
    fname = (doc.file_name or "file.txt").lower()
    ext = os.path.splitext(fname)[1]
    if ext not in (".pdf", ".docx", ".txt") or (doc.file_size and doc.file_size > 15 * 1024 * 1024):
        await message.answer(u["doc_unsupported"], parse_mode="HTML")
        return

    wait_msg = await message.answer(u["doc_wait"])
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    doc_path = f"doc_{uid}_{message.message_id}{ext}"
    try:
        file_info = await bot.get_file(doc.file_id)
        await bot.download_file(file_info.file_path, doc_path)

        extracted = await asyncio.to_thread(extract_text_from_file, doc_path, ext)
        if not extracted or len(extracted.strip()) < 5:
            await wait_msg.edit_text(u["doc_empty"])
            return

        # Ограничиваем объём текста до ~14 000 символов, чтобы уместиться в лимит токенов Groq
        clipped = extracted[:14000]
        user_task = message.caption or "Solve / summarize / answer all questions from this document clearly according to the current mode."
        prompt_text = f"User instruction: {user_task}\n\nDocument content ({doc.file_name}):\n{clipped}"

        reply = await ask_llm([
            {"role": "system", "content": build_system_prompt(user)},
            {"role": "user", "content": prompt_text}
        ])
        quota_note = await consume_quota(uid, user)
        user["history"].append({"role": "user", "content": f"[File {doc.file_name}]: {user_task}"})
        user["history"].append({"role": "assistant", "content": reply[:1500]})
        await save_user(uid)
        await wait_msg.delete()
        await send_long_message(message, reply + quota_note, parse_mode="HTML")
    except Exception as e:
        logging.error(f"Doc err: {e}")
        await wait_msg.edit_text(u["err"])
    finally:
        if os.path.exists(doc_path):
            os.remove(doc_path)

@dp.message(F.photo)
async def handle_photo(message: types.Message):
    uid = message.from_user.id
    user, _ = await get_user(uid)
    u = UI[user["lang"]]

    if user_state.get(uid) == "wait_receipt":
        user_state[uid] = None
        pay_info = pending_pay.get(uid, {"days": 30, "exact_amount": 349.00, "price_str": "349.00 ₽"})
        days = pay_info["days"]
        expected_amount = pay_info["exact_amount"]

        photo = message.photo[-1]
        file_uid = photo.file_unique_id

        if await is_receipt_duplicate(file_uid, ""):
            await message.answer(u["receipt_duplicate"], parse_mode="HTML")
            return

        check_msg = await message.answer(u["receipt_checking"])
        rcp_path = f"rcp_{uid}_{message.message_id}.jpg"
        try:
            file_info = await bot.get_file(photo.file_id)
            await bot.download_file(file_info.file_path, rcp_path)
            with open(rcp_path, "rb") as f:
                b64_rcp = base64.b64encode(f.read()).decode("utf-8")

            ai_res = await verify_receipt_with_ai(b64_rcp, expected_amount)
            fp = str(ai_res.get("fingerprint", "")).strip()

            if fp and await is_receipt_duplicate(file_uid, fp):
                await check_msg.edit_text(u["receipt_duplicate"], parse_mode="HTML")
                return

            await register_receipt(uid, file_uid, fp, days, pay_info["price_str"])

            auto_approved = (
                ai_res.get("is_receipt") is True
                and ai_res.get("amount_ok") is True
                and ai_res.get("recipient_ok") is True
            )

            uname = f"@{message.from_user.username}" if message.from_user.username else str(uid)
            if auto_approved:
                user["pro_until"] = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
                await save_user(uid)
                await check_msg.edit_text(u["pro_activated"].format(days=days), parse_mode="HTML")

                if ADMIN_ID:
                    rev_kb = InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="❌ Отозвать доступ (если ошибка)", callback_data=f"reject_{uid}")]
                    ])
                    await bot.send_photo(
                        chat_id=ADMIN_ID,
                        photo=photo.file_id,
                        caption=(
                            f"🤖✅ <b>АВТО-ОПЛАТА ПОДТВЕРЖДЕНА ИИ!</b>\n"
                            f"Студент: {uname} (ID: <code>{uid}</code>)\n"
                            f"Тариф: <b>{days} дн. ({pay_info['price_str']})</b>\n"
                            f"Отпечаток: <code>{fp}</code>"
                        ),
                        parse_mode="HTML",
                        reply_markup=rev_kb
                    )
            else:
                await check_msg.edit_text(u["receipt_sent"])
                if ADMIN_ID:
                    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
                        [
                            InlineKeyboardButton(text="✅ 7 дн", callback_data=f"approve_{uid}_7"),
                            InlineKeyboardButton(text="✅ 30 дн", callback_data=f"approve_{uid}_30"),
                            InlineKeyboardButton(text="✅ 365 дн", callback_data=f"approve_{uid}_365")
                        ],
                        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{uid}")]
                    ])
                    await bot.send_photo(
                        chat_id=ADMIN_ID,
                        photo=photo.file_id,
                        caption=(
                            f"💳 <b>Чек на ручную проверку ({RECIPIENT_NAME})</b>\n"
                            f"Студент: {uname} (ID: <code>{uid}</code>)\n"
                            f"Ожидалось: <b>{pay_info['price_str']}</b> | Найдено: <b>{ai_res.get('detected_amount', '?')}</b>\n"
                            f"Комментарий ИИ: <i>{ai_res.get('summary', '')}</i>"
                        ),
                        parse_mode="HTML",
                        reply_markup=admin_kb
                    )
        finally:
            if os.path.exists(rcp_path):
                os.remove(rcp_path)
        return

    if not await check_quota_or_paywall(message, user):
        return

    wait_msg = await message.answer(u["photo_wait"])
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    img_path = f"exam_{uid}_{message.message_id}.jpg"
    try:
        photo = message.photo[-2] if len(message.photo) >= 2 else message.photo[-1]
        file_info = await bot.get_file(photo.file_id)
        await bot.download_file(file_info.file_path, img_path)

        with open(img_path, "rb") as f:
            b64_img = base64.b64encode(f.read()).decode("utf-8")

        caption = message.caption or "Read all questions and options in this image carefully and give the exact correct answers with brief explanations."
        messages = [
            {"role": "system", "content": build_system_prompt(user)},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": caption},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
                ]
            }
        ]
        reply = await ask_llm(messages, is_vision=True)
        quota_note = await consume_quota(uid, user)
        user["history"].append({"role": "user", "content": f"[Photo task]: {caption}"})
        user["history"].append({"role": "assistant", "content": reply[:1500]})
        await save_user(uid)
        await wait_msg.delete()
        await send_long_message(message, reply + quota_note, parse_mode="HTML")
    except Exception as e:
        logging.error(f"Photo err: {e}")
        await wait_msg.edit_text(u["err"])
    finally:
        if os.path.exists(img_path):
            os.remove(img_path)

@dp.message(F.voice)
async def handle_voice(message: types.Message):
    uid = message.from_user.id
    user, _ = await get_user(uid)
    u = UI[user["lang"]]
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    in_file = f"v_{uid}_{message.message_id}.ogg"
    try:
        file_info = await bot.get_file(message.voice.file_id)
        await bot.download_file(file_info.file_path, in_file)
        with open(in_file, "rb") as af:
            tr = await client.audio.transcriptions.create(
                file=(in_file, af.read()),
                model="whisper-large-v3-turbo"
            )
        text = tr.text.strip()
        if text:
            await process_text_query(message, text)
    except Exception:
        await message.answer(u["err"])
    finally:
        if os.path.exists(in_file):
            os.remove(in_file)

async def process_text_query(message: types.Message, text: str):
    uid = message.from_user.id
    user, _ = await get_user(uid)
    lang = user["lang"]
    u = UI[lang]

    if user_state.get(uid) == "feedback":
        user_state[uid] = None
        if text.lower() not in ("отмена", "cancel", "бекор"):
            uname = f"@{message.from_user.username}" if message.from_user.username else str(uid)
            await save_feedback(uid, uname, lang, text)
            if ADMIN_ID:
                try:
                    await bot.send_message(
                        ADMIN_ID,
                        f"💡 <b>Новое пожелание для Устод-AI</b>\nОт: {uname} (язык: {lang})\n\n{text}",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass
        await message.answer(u["wish_thanks"], reply_markup=main_kb(lang))
        return

    if text == u["btn_pro"]:
        await message.answer(u["paywall"], parse_mode="HTML", reply_markup=paywall_kb(lang))
        return
    if text == u["btn_wish"]:
        user_state[uid] = "feedback"
        await message.answer(u["wish_prompt"], parse_mode="HTML")
        return
    if text == u["btn_lang"]:
        await message.answer(u["choose_lang"], reply_markup=lang_inline_kb())
        return
    if text == u["btn_faculty"]:
        await message.answer(u["choose_fac"], reply_markup=faculty_inline_kb(lang))
        return
    if text == u["btn_clear"]:
        user["history"] = []
        await save_user(uid)
        await message.answer(u["cleared"], parse_mode="HTML", reply_markup=main_kb(lang))
        return
    if text == u["mode_answer"]:
        user["mode"] = "answer"
        await save_user(uid)
        await message.answer(u["mode_switched"].format(mode=text), parse_mode="HTML")
        return
    if text == u["mode_cheat"]:
        user["mode"] = "cheat"
        await save_user(uid)
        await message.
