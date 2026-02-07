import os
import logging
from pathlib import Path
from datetime import time, datetime, timedelta

from dotenv import load_dotenv

# 1) ВАЖНО: грузим env ДО импорта CONFIG (если CONFIG читает env)
load_dotenv()

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)
from telegram import ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup

from config import CONFIG
from storage import load_subscribers, save_subscribers

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("rhythm-bot")


# 2) ВАЖНО: фиксируем cwd = директория файла,
# чтобы storage/subscribers.json работали одинаково из терминала и VS Code
PROJECT_DIR = Path(__file__).resolve().parent
os.chdir(PROJECT_DIR)


def _t(hm: tuple[int, int]) -> time:
    h, m = hm
    # PTB JobQueue корректнее работает, когда time имеет tzinfo
    return time(hour=h, minute=m, tzinfo=CONFIG.tz)


def _week_plan() -> str:
    return (
        "🗓️ <b>План недели</b>\n\n"
        "Пн ~ 20:00 — Вайбкодинг\n"
        "Ср ~ 20:00 — Вайбкодинг\n"
        "Пт ~ 20:00 — Вайбкодинг\n"
        "Сб ~ 20:00 — Лёгкий блок\n"
        "Вс ~ 20:00 — Рефлексия недели\n"
        "Вс ~ 20:20 — План на неделю\n"
    )


def _plan_for_dow(dow: int) -> str:
    # Пн=0 ... Вс=6
    if dow in (0, 2, 4):
        return "📌 <b>План на сегодня</b>\n• Вайбкодинг ~ 20:00"
    if dow == 5:
        return "📌 <b>План на сегодня</b>\n• Лёгкий блок ~ 20:00"
    if dow == 6:
        return (
            "📌 <b>План на сегодня</b>\n"
            "• Рефлексия недели ~ 20:00\n"
            "• План на неделю ~ 20:20"
        )
    return "📌 <b>План на сегодня</b>\n• Без обязательных блоков."


MENU = ReplyKeyboardMarkup(
    keyboard=[
        ["📌 План на сегодня", "🗓️ План недели"],
        ["✅ Включить напоминания", "🛑 Выключить"],
        ["ℹ️ Статус"],
    ],
    resize_keyboard=True,
)

KIND_MWF = "mwf_dev"
KIND_SAT = "sat_light"
KIND_SUN_REF = "sun_reflection"
KIND_SUN_PLAN = "sun_planning"

KIND_TO_TITLE = {
    KIND_MWF: "💻 Вайбкодинг",
    KIND_SAT: "🧩 Лёгкий блок",
    KIND_SUN_REF: "📝 Рефлексия недели",
    KIND_SUN_PLAN: "📆 План на неделю",
}

KIND_TO_TEXT = {
    KIND_MWF: (
        "💻 Вайбкодинг\n"
        "30–40 минут.\n"
        "Один маленький шаг: код → запуск → фикс → пуш."
    ),
    KIND_SAT: (
        "🧩 Лёгкий блок\n"
        "20–30 минут, без напряга.\n"
        "Что угодно полезное: немного кода, идеи, мелкие улучшения."
    ),
    KIND_SUN_REF: (
        "📝 Рефлексия недели\n"
        "• что сделала\n"
        "• что сработало\n"
        "• что изменить"
    ),
    KIND_SUN_PLAN: (
        "📆 План на неделю\n"
        "• 3 приоритета\n"
        "• 1 первый шаг\n"
        "• что не делать"
    ),
}


def reminder_kb(kind: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Сделано", callback_data=f"done:{kind}"),
                InlineKeyboardButton("⏰ +30 мин", callback_data=f"snooze:{kind}"),
            ],
            [InlineKeyboardButton("🛑 Пропустить", callback_data=f"skip:{kind}")],
        ]
    )


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Меню:", reply_markup=MENU)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    now = datetime.now(CONFIG.tz)

    if text == "📌 План на сегодня":
        await update.message.reply_text(_plan_for_dow(now.weekday()), parse_mode=ParseMode.HTML)
        return

    if text == "🗓️ План недели":
        await update.message.reply_text(_week_plan(), parse_mode=ParseMode.HTML)
        return

    if text == "✅ Включить напоминания":
        chat_id = update.effective_chat.id
        subs = load_subscribers()
        subs.add(chat_id)
        save_subscribers(subs)
        await update.message.reply_text("✅ Напоминания включены.\n\n" + _week_plan(), parse_mode=ParseMode.HTML)
        return

    if text == "🛑 Выключить":
        chat_id = update.effective_chat.id
        subs = load_subscribers()
        if chat_id in subs:
            subs.remove(chat_id)
            save_subscribers(subs)
            await update.message.reply_text("🛑 Ок, напоминания выключены.")
        else:
            await update.message.reply_text("ℹ️ Этот чат и так не подписан.")
        return

    if text == "ℹ️ Статус":
        chat_id = update.effective_chat.id
        subs = load_subscribers()
        is_on = chat_id in subs
        await update.message.reply_text(
            ("✅ Напоминания включены.\n\n" if is_on else "🛑 Напоминания выключены.\n\n") + _week_plan(),
            parse_mode=ParseMode.HTML,
        )
        return

    await update.message.reply_text("Не поняла. Вот меню:", reply_markup=MENU)


async def _broadcast(context: ContextTypes.DEFAULT_TYPE, kind: str) -> None:
    subs = load_subscribers()
    log.info("Broadcast kind=%s to %d subscribers", kind, len(subs))
    if not subs:
        return

    text = KIND_TO_TEXT[kind]
    kb = reminder_kb(kind)

    for chat_id in list(subs):
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=kb,
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            log.exception("Failed to send to %s", chat_id)


# ===== jobs =====
async def job_mwf_dev(context: ContextTypes.DEFAULT_TYPE) -> None:
    await _broadcast(context, KIND_MWF)


async def job_sat_light(context: ContextTypes.DEFAULT_TYPE) -> None:
    await _broadcast(context, KIND_SAT)


async def job_sun_reflection(context: ContextTypes.DEFAULT_TYPE) -> None:
    await _broadcast(context, KIND_SUN_REF)


async def job_sun_planning(context: ContextTypes.DEFAULT_TYPE) -> None:
    await _broadcast(context, KIND_SUN_PLAN)


# ===== commands =====
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    subs = load_subscribers()
    subs.add(chat_id)
    save_subscribers(subs)

    await update.message.reply_text(
        "✅ Напоминания включены для этого чата.\n\n" + _week_plan(),
        parse_mode=ParseMode.HTML,
        reply_markup=MENU,
    )


async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    subs = load_subscribers()
    if chat_id in subs:
        subs.remove(chat_id)
        save_subscribers(subs)
        await update.message.reply_text("🛑 Ок, напоминания выключены для этого чата.")
    else:
        await update.message.reply_text("ℹ️ Этот чат и так не подписан.")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    subs = load_subscribers()
    is_on = chat_id in subs

    await update.message.reply_text(
        ("✅ Напоминания включены.\n\n" if is_on else "🛑 Напоминания выключены.\n\n") + _week_plan(),
        parse_mode=ParseMode.HTML,
    )


async def cmd_plan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    now = datetime.now(CONFIG.tz)
    text = _plan_for_dow(now.weekday()) + "\n\n" + _week_plan()
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def _send_one(context: ContextTypes.DEFAULT_TYPE, chat_id: int, kind: str) -> None:
    await context.bot.send_message(
        chat_id=chat_id,
        text=KIND_TO_TEXT[kind],
        reply_markup=reminder_kb(kind),
        parse_mode=ParseMode.HTML,
    )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()

    data = (q.data or "")
    if ":" not in data:
        return

    action, kind = data.split(":", 1)
    chat_id = q.message.chat.id

    if action == "done":
        title = KIND_TO_TITLE.get(kind, "Готово")
        await q.edit_message_text(f"{title}\n✅ Сделано", reply_markup=None)
        return

    if action == "skip":
        title = KIND_TO_TITLE.get(kind, "Ок")
        await q.edit_message_text(f"{title}\n🛑 Пропущено", reply_markup=None)
        return

    if action == "snooze":
        title = KIND_TO_TITLE.get(kind, "Ок")

        async def snoozed_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
            await _send_one(ctx, chat_id, kind)

        # run_once принимает секунды или datetime; даём секунды
        context.application.job_queue.run_once(
            snoozed_job,
            when=30 * 60,
            name=f"snooze_{chat_id}_{kind}",
        )

        await q.edit_message_text(f"{title}\n⏰ Перенесено на 30 минут", reply_markup=None)
        return


async def cmd_test_job(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _broadcast(context, KIND_SUN_REF)
    await update.message.reply_text("🧪 Тестовое напоминание отправлено")


async def cmd_test_reminder(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Диагностическая команда: напоминание через 60 секунд (проверяет, что JobQueue реально работает)."""
    chat_id = update.effective_chat.id

    async def test_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
        log.info("TEST_REMINDER firing for chat_id=%s", chat_id)
        await ctx.bot.send_message(chat_id=chat_id, text="🧪 TEST REMINDER OK")

    context.application.job_queue.run_once(test_job, when=60, name=f"test_reminder_{chat_id}")
    log.info("TEST_REMINDER scheduled for chat_id=%s (+60s)", chat_id)
    await update.message.reply_text("Ок. Пришлю тест через 60 секунд.")


def _schedule_jobs(app: Application) -> None:
    jq = app.job_queue
    if jq is None:
        raise RuntimeError(
            "JobQueue is not available. Install with: pip install 'python-telegram-bot[job-queue]'"
        )

    # 3) ВАЖНО: принудительно выставляем timezone планировщика
    try:
        jq.scheduler.configure(timezone=CONFIG.tz)
    except Exception:
        log.exception("Failed to configure scheduler timezone; continuing")

    mwf = (0, 2, 4)  # Пн, Ср, Пт (Пн=0 ... Вс=6)

    jq.run_daily(job_mwf_dev, time=_t(CONFIG.dev_time), days=mwf, name="mwf_dev")
    jq.run_daily(job_sat_light, time=_t(CONFIG.sat_light_time), days=(5,), name="sat_light")
    jq.run_daily(job_sun_reflection, time=_t(CONFIG.sun_reflection_time), days=(6,), name="sun_reflection")
    jq.run_daily(job_sun_planning, time=_t(CONFIG.sun_planning_time), days=(6,), name="sun_planning")

    # Логи созданных job'ов и их следующего запуска
    for j in jq.jobs():
        log.info("Job scheduled: name=%s next_run=%s", j.name, getattr(j, "next_t", None))


def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN is missing. Put it into .env")

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("plan", cmd_plan))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("testjob", cmd_test_job))
    app.add_handler(CommandHandler("test_reminder", cmd_test_reminder))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(CallbackQueryHandler(on_callback))

    _schedule_jobs(app)

    log.info("Bot started (tz=%s, cwd=%s)", CONFIG.tz, os.getcwd())
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()