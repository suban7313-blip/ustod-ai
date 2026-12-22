import os
import base64
import asyncio
import logging
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from openai import AsyncOpenAI

# === ВСТАВЬТЕ ВАШИ 4 КЛЮЧА СЮДА ===
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

# =================================

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

client = AsyncOpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api." + "groq.com" + "/openai/v1"
)

user_cache = {}

LANG_NAMES = {
    "tj": "Tajik (Тоҷикӣ)",
    "uz": "Uzbek (O'zbekcha)",
    "ru": "Russian (Русский)",
    "en": "English",
    "zh": "Chinese (Simplified 中文)"
}

UI = {
    "ru": {
        "welcome": "Салом! Я <b>Устод-AI</b> — твой персональный наставник для сессии и экзаменов.\n\n1️⃣ Выбери язык объяснений:\n2️⃣ Отправь вопрос текстом, голосом или <b>фото билета/задачи</b>.",
        "lang_set": "✅ Язык установлен: <b>Русский</b>.\nВыбери своё направление или сразу отправь задание:",
        "fac_set": "✅ Направление: <b>{fac}</b>.\nОтправь вопрос, конспект или фото билета!",
        "mode_answer": "💡 Полный ответ",
        "mode_cheat": "📝 Шпаргалка",
        "mode_exam": "🎓 Экзаменатор",
        "btn_faculty": "🏛️ Направление",
        "btn_lang": "🌐 Язык",
        "btn_clear": "🗑️ Очистить",
        "mode_switched": "Режим переключён: <b>{mode}</b>. Отправь тему, вопрос или фото!",
        "cleared": "🧹 Контекст очищен. <b>Устод-AI</b> готов к новому предмету!",
        "choose_fac": "Выбери профильное направление для точной терминологии:",
        "choose_lang": "Выбери язык, на котором я буду объяснять:",
        "fac_it": "💻 IT и точные науки",
        "fac_med": "🩺 Медицина и биология",
        "fac_law": "⚖️ Право и экономика",
        "fac_hum": "📚 Гуманитарные и языки",
        "photo_wait": "🔍 Читаю фото и готовлю разбор...",
        "err": "⚠️ Ошибка сети, попробуй отправить ещё раз через пару секунд."
    },
    "tj": {
        "welcome": "Салом! Ман <b>Устод-AI</b> — роҳнамои шахсии ту барои сессия ва имтиҳонҳо ҳастам.\n\n1️⃣ Забони шарҳро интихоб кун:\n2️⃣ Саволро бо матн, овоз ё <b>акси билет/масъала</b> фирист.",
        "lang_set": "✅ Забон интихоб шуд: <b>Тоҷикӣ</b>.\nАкнун самти таҳсилро интихоб кун ё супоришро фирист:",
        "fac_set": "✅ Самт: <b>{fac}</b>.\nСавол, конспект ё акси билетро фирист!",
        "mode_answer": "💡 Ҷавоби пурра",
        "mode_cheat": "📝 Шпаргалка",
        "mode_exam": "🎓 Имтиҳонгир",
        "btn_faculty": "🏛️ Самт",
        "btn_lang": "🌐 Забон",
        "btn_clear": "🗑️ Тоза кардан",
        "mode_switched": "Реҷа иваз шуд: <b>{mode}</b>. Мавзӯъ ё аксро фирист!",
        "cleared": "🧹 Таърих тоза шуд. <b>Устод-AI</b> ба фанни нав омода аст!",
        "choose_fac": "Барои истилоҳоти дақиқ самти касбиро интихоб кун:",
        "choose_lang": "Забони шарҳро интихоб кун:",
        "fac_it": "💻 IT ва илмҳои дақиқ",
        "fac_med": "🩺 Тиб ва биология",
        "fac_law": "⚖️ Ҳуқуқ ва иқтисод",
        "fac_hum": "📚 Илмҳои гуманитарӣ ва забонҳо",
        "photo_wait": "🔍 Аксро мехонам ва ҳалли онро омода мекунам...",
        "err": "⚠️ Хатогии шабака, пас аз чанд сония дубора фирист."
    },
    "uz": {
        "welcome": "Salom! Men <b>Ustod-AI</b> — sessiya va imtihonlar uchun shaxsiy ustozingizman.\n\n1️⃣ Tushuntirish tilini tanlang:\n2️⃣ Savolni matn, ovoz yoki <b>bilet/masala rasmi</b> ko'rinishida yuboring.",
        "lang_set": "✅ Til tanlandi: <b>O'zbekcha</b>.\nYo'nalishingizni tanlang yoki topshiriqni yuboring:",
        "fac_set": "✅ Yo'nalish: <b>{fac}</b>.\nSavol, konspekt yoki bilet rasmini yuboring!",
        "mode_answer": "💡 To'liq javob",
        "mode_cheat": "📝 Shpargalka",
        "mode_exam": "🎓 Imtihonchi",
        "btn_faculty": "🏛️ Yo'nalish",
        "btn_lang": "🌐 Til",
        "btn_clear": "🗑️ Tozalash",
        "mode_switched": "Rejim o'zgardi: <b>{mode}</b>. Mavzu yoki rasm yuboring!",
        "cleared": "🧹 Suhbat tozalandi. <b>Ustod-AI</b> yangi fanga tayyor!",
        "choose_fac": "Aniq atamalar uchun mutaxassislik yo'nalishini tanlang:",
        "choose_lang": "Tushuntirish tilini tanlang:",
        "fac_it": "💻 IT va aniq fanlar",
        "fac_med": "🩺 Tibbiyot va biologiya",
        "fac_law": "⚖️ Huquq va iqtisodiyot",
        "fac_hum": "📚 Gumanitar fanlar va tillar",
        "photo_wait": "🔍 Rasmni o'qiyapman va yechim tayyorlayapman...",
        "err": "⚠️ Tarmoq xatosi, bir necha soniyadan so'ng qayta yuboring."
    },
    "en": {
        "welcome": "Hello! I am <b>Ustod-AI</b> — your personal academic mentor for exams and university studies.\n\n1️⃣ Choose your response language:\n2️⃣ Send a question via text, voice, or a <b>photo of your exam ticket/problem</b>.",
        "lang_set": "✅ Language set: <b>English</b>.\nChoose your field of study or send your task right away:",
        "fac_set": "✅ Field: <b>{fac}</b>.\nSend your question, notes, or exam photo!",
        "mode_answer": "💡 Full Answer",
        "mode_cheat": "📝 Cheat Sheet",
        "mode_exam": "🎓 Examiner",
        "btn_faculty": "🏛️ Field",
        "btn_lang": "🌐 Language",
        "btn_clear": "🗑️ Clear",
        "mode_switched": "Mode switched: <b>{mode}</b>. Send a topic, question, or photo!",
        "cleared": "🧹 Context cleared. <b>Ustod-AI</b> is ready for the next subject!",
        "choose_fac": "Choose your field for accurate professional terminology:",
        "choose_lang": "Choose the language for explanations:",
        "fac_it": "💻 IT & Exact Sciences",
        "fac_med": "🩺 Medicine & Biology",
        "fac_law": "⚖️ Law & Economics",
        "fac_hum": "📚 Humanities & Languages",
        "photo_wait": "🔍 Reading the image and preparing the breakdown...",
        "err": "⚠️ Network error, please try again in a few seconds."
    },
    "zh": {
        "welcome": "你好！我是 <b>Ustod-AI</b> —— 你的考试与大学学习专属AI导师。\n\n1️⃣ 请选择回复语言：\n2️⃣ 发送文字、语音或<b>考题/笔记照片</b>即可获得详细解答。",
        "lang_set": "✅ 语言已设为：<b>中文</b>。\n请选择你的专业方向，或直接发送题目：",
        "fac_set": "✅ 专业方向：<b>{fac}</b>。\n请发送问题、笔记或考题照片！",
        "mode_answer": "💡 完整解答",
        "mode_cheat": "📝 速记小抄",
        "mode_exam": "🎓 模拟考官",
        "btn_faculty": "🏛️ 专业方向",
        "btn_lang": "🌐 语言",
        "btn_clear": "🗑️ 清空记录",
        "mode_switched": "模式已切换：<b>{mode}</b>。请发送题目或照片！",
        "cleared": "🧹 对话已清空，<b>Ustod-AI</b> 已准备好学习下一门课程！",
        "choose_fac": "请选择专业领域以使用准确的专业术语：",
        "choose_lang": "请选择讲解语言：",
        "fac_it": "💻 IT与理工科",
        "fac_med": "🩺 医学与生物",
        "fac_law": "⚖️ 法律与经济",
        "fac_hum": "📚 人文与语言",
        "photo_wait": "🔍 正在识别图片并整理详细解答...",
        "err": "⚠️ 网络错误，请几秒后重试。"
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

async def get_user(uid: int) -> dict:
    if uid in user_cache:
        return user_cache[uid]
    data = {"user_id": uid, "lang": "ru", "faculty": "it", "mode": "answer", "history": []}
    if SUPABASE_KEY.strip() and "ВСТАВЬТЕ" not in SUPABASE_KEY:
        url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/student_users?user_id=eq.{uid}&select=*"
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(url, headers=sb_headers(), timeout=6) as r:
                    if r.status == 200:
                        rows = await r.json()
                        if rows:
                            data.update(rows[0])
        except Exception as e:
            logging.error(f"DB load err: {e}")
    user_cache[uid] = data
    return data

async def save_user(uid: int):
    data = user_cache.get(uid)
    if not data or "ВСТАВЬТЕ" in SUPABASE_KEY:
        return
    url = f"{SUPABASE_URL.rstrip('/')}/rest/v1/student_users"
    payload = {
        "user_id": uid,
        "lang": data["lang"],
        "faculty": data["faculty"],
        "mode": data["mode"],
        "history": (data.get("history") or [])[-12:]
    }
    try:
        async with aiohttp.ClientSession() as s:
            await s.post(url, json=payload, headers=sb_headers(), timeout=6)
    except Exception as e:
        logging.error(f"DB save err: {e}")

def main_kb(lang: str):
    u = UI.get(lang, UI["ru"])
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=u["mode_answer"]), KeyboardButton(text=u["mode_cheat"])],
            [KeyboardButton(text=u["mode_exam"]), KeyboardButton(text=u["btn_faculty"])],
            [KeyboardButton(text=u["btn_lang"]), KeyboardButton(text=u["btn_clear"])]
        ],
        resize_keyboard=True
    )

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
        f"Task mode: {mode_prompt}\n"
        f"CRITICAL RULE: Even if the user's exam ticket, photo, or text is in another language (e.g., Russian, English, or Chinese), "
        f"you MUST write your entire explanation and answer strictly in {target_lang}. "
        f"Be concise, crystal clear, well-structured with bullet points, and directly helpful for passing an exam."
    )

async def ask_llm(messages: list, is_vision: bool = False) -> str:
    models = (
        ["meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"]
        if is_vision else
        ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "meta-llama/llama-4-scout-17b-16e-instruct"]
    )
    last_err = ""
    for m in models:
        try:
            resp = await client.chat.completions.create(
                model=m,
                messages=messages,
                temperature=0.35,
                max_tokens=1200
            )
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return txt
        except Exception as e:
            last_err = str(e)
    raise Exception(last_err)

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    uid = message.from_user.id
    user = await get_user(uid)
    u = UI.get(user["lang"], UI["ru"])
    await message.answer(u["welcome"], parse_mode="HTML", reply_markup=lang_inline_kb())

@dp.callback_query(F.data.startswith("setlang_"))
async def cb_set_lang(call: types.CallbackQuery):
    uid = call.from_user.id
    lang = call.data.split("_")[1]
    user = await get_user(uid)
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
    user = await get_user(uid)
    user["faculty"] = fac
    await save_user(uid)
    u = UI[user["lang"]]
    fac_title = u["fac_" + fac]
    await call.message.answer(u["fac_set"].format(fac=fac_title), parse_mode="HTML", reply_markup=main_kb(user["lang"]))
    await call.answer()

@dp.message(F.photo)
async def handle_photo(message: types.Message):
    uid = message.from_user.id
    user = await get_user(uid)
    u = UI[user["lang"]]
    wait_msg = await message.answer(u["photo_wait"])
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")

    img_path = f"exam_{uid}_{message.message_id}.jpg"
    try:
        photo = message.photo[-1]
        file_info = await bot.get_file(photo.file_id)
        await bot.download_file(file_info.file_path, img_path)

        with open(img_path, "rb") as f:
            b64_img = base64.b64encode(f.read()).decode("utf-8")

        caption = message.caption or "Solve and explain this exam question / problem completely."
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
        user["history"].append({"role": "user", "content": f"[Photo task]: {caption}"})
        user["history"].append({"role": "assistant", "content": reply})
        await save_user(uid)
        await wait_msg.delete()
        await message.answer(reply)
    except Exception as e:
        logging.error(f"Photo err: {e}")
        await wait_msg.edit_text(u["err"])
    finally:
        if os.path.exists(img_path):
            os.remove(img_path)

@dp.message(F.voice)
async def handle_voice(message: types.Message):
    uid = message.from_user.id
    user = await get_user(uid)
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
    user = await get_user(uid)
    lang = user["lang"]
    u = UI[lang]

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
        await message.answer(u["mode_switched"].format(mode=text), parse_mode="HTML")
        return
    if text == u["mode_exam"]:
        user["mode"] = "exam"
        await save_user(uid)
        await message.answer(u["mode_switched"].format(mode=text), parse_mode="HTML")
        return

    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    user["history"].append({"role": "user", "content": text})
    user["history"] = user["history"][-12:]

    try:
        reply = await ask_llm([
            {"role": "system", "content": build_system_prompt(user)},
            *user["history"]
        ])
        user["history"].append({"role": "assistant", "content": reply})
        await save_user(uid)
        await message.answer(reply)
    except Exception as e:
        logging.error(f"Text err: {e}")
        user["history"].pop()
        await message.answer(u["err"])

@dp.message(F.text)
async def handle_text(message: types.Message):
    await process_text_query(message, message.text)

async def ping(request):
    return web.Response(text="Ustod-AI 5-Language Student Mentor is running!")

async def main():
    app = web.Application()
    app.router.add_get("/", ping)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 10000))
    await web.TCPSite(runner, "0.0.0.0", port).start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
