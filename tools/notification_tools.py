# mas_project/tools/notification_tools.py:

import logging
import asyncio
from telegram import Bot
from telegram.error import TelegramError
from langchain_core.tools import tool

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

# --- Инициализация Telegram Бота (без изменений) ---
_telegram_bot = None


def get_telegram_bot():
    """Инициализирует и возвращает экземпляр Telegram бота (синглтон)."""
    global _telegram_bot
    if _telegram_bot is None:
        if TELEGRAM_BOT_TOKEN:
            try:
                _telegram_bot = Bot(token=TELEGRAM_BOT_TOKEN)
                logging.info("Telegram бот успешно инициализирован.")
            except Exception as e:
                logging.error(f"Ошибка инициализации Telegram бота: {e}")
        else:
            logging.warning(
                "TELEGRAM_BOT_TOKEN не найден. Уведомления в Telegram будут недоступны."
            )
    return _telegram_bot


async def _send_notification_logic(message: str) -> str:
    """
    Асинхронная ЛОГИКА отправки уведомления (без декоратора @tool).
    Выводит в консоль и отправляет в Telegram, если настроено.
    Возвращает строку статуса.
    """
    # Вывод в консоль
    log_message = f"--- УВЕДОМЛЕНИЕ ---\n{message}\n--------------------"
    print(log_message)  # Показываем пользователю
    logging.info(
        f"Отправка уведомления (логика): {message[:100]}..."
    )  # Логируем

    bot = get_telegram_bot()
    chat_id = TELEGRAM_CHAT_ID

    # Отправка в Telegram
    telegram_status = "Telegram не настроен."
    if bot and chat_id:
        try:
            if not isinstance(chat_id, (str, int)):
                logging.warning(f"Некорректный TELEGRAM_CHAT_ID: {chat_id}.")
                telegram_status = "Ошибка Telegram: Некорректный Chat ID."
            else:
                chat_id_str = str(chat_id)
                # Напрямую вызываем метод библиотеки telegram-bot
                await bot.send_message(chat_id=chat_id_str, text=message)
                logging.info(
                    f"Уведомление успешно отправлено в Telegram чат ID: {chat_id_str}"
                )
                telegram_status = "Успешно отправлено в Telegram."
        except TelegramError as e:
            logging.error(f"Ошибка отправки уведомления в Telegram: {e}")
            telegram_status = f"Ошибка Telegram: {e}"
        except Exception as e:
            logging.error(
                f"Непредвиденная ошибка при отправке в Telegram: {e}",
                exc_info=True,
            )
            telegram_status = f"Непредвиденная ошибка Telegram: {e}"
    elif bot and not chat_id:
        logging.warning(
            "Токен Telegram бота есть, но TELEGRAM_CHAT_ID не указан."
        )
        telegram_status = "TELEGRAM_CHAT_ID не настроен."

    # Формируем итоговый статус
    final_status = (
        f"Уведомление выведено в консоль. Статус Telegram: {telegram_status}"
    )
    return final_status


# --- ИНСТРУМЕНТ LangChain (вызывает логику) ---
@tool("send_notification")
async def send_notification_tool(message: str) -> str:
    """
    Отправляет уведомление с заданным сообщением. (Инструмент LangChain)
    Используется АГЕНТАМИ для отправки сообщений.
    """
    # Инструмент теперь просто обертка над асинхронной логикой
    return await _send_notification_logic(message)


# Список инструментов (если нужен агентам)
notification_tools = [send_notification_tool]


# Пример использования (для локального тестирования)
async def main_test():
    print("--- Тестирование Логики Уведомлений ---")
    result = await _send_notification_logic(
        "Тестовое уведомление из notification_tools.py (через логику)!"
    )
    print(f"Результат отправки: {result}")
    print("--- Тестирование Завершено ---")


if __name__ == "__main__":
    # Запускаем тестовую функцию напрямую
    asyncio.run(main_test())
