# mas_project/config.py
import os
from dotenv import load_dotenv

# Загрузка переменных окружения из .env файла
load_dotenv()

# --- API Ключи и Токены ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
OPENAI_MODEL_NAME = "gpt-4o"
# --- Настройки Модели ---
# Используем gpt-4o-mini как более доступный и быстрый вариант
# GOOGLE_MODEL_NAME = "gemini-2.5-flash-preview-04-17"
# --- Настройки Базы Данных ---
DATABASE_URL = os.getenv("DATABASE_URL")
# Лимит по умолчанию для запросов типа "покажи всю таблицу"
DEFAULT_SQL_ROW_LIMIT = 10

# --- Настройки Мониторинга Метрик ---
# Список метрик для мониторинга
METRICS_TO_MONITOR = [
    {
        "metric_name": "page_views",
        "table": "metrics",  # Таблица, где хранятся данные метрики
        "value_column": "value",  # Колонка со значением метрики
        "timestamp_column": "timestamp",
        "threshold": 1000,  # Пороговое значение для аномалии (выше этого)
        "check_interval_seconds": 1000,
        "lookback_seconds": 3600,
        "plot_enabled": True,  # Включить периодическое построение графика? (True/False)
        "plot_lookback_minutes": 60,  # За какой период в прошлом строить график (в минутах)
        "plot_interval_seconds": 300,  # Как часто обновлять график (например, 300 сек = 5 минут)
        "plot_aggregation": None,
        # Как часто проверять (в секундах)
    },
]
# Общий интервал проверки для потока мониторинга (минимальный интервал из всех метрик)
# Или можно сделать отдельный поток для каждой метрики, но начнем с одного
MONITORING_GENERAL_INTERVAL_SECONDS = (
    min(m["check_interval_seconds"] for m in METRICS_TO_MONITOR)
    if METRICS_TO_MONITOR
    else 60
)

# --- Настройки Визуализации ---
PLOTS_SAVE_DIR = "generated_plots"  # Папка для сохранения графиков
MONITORING_PLOT_FILENAME_TEMPLATE = "monitor_plot_{metric_name}.png"
# Убедимся, что папка существует
if not os.path.exists(PLOTS_SAVE_DIR):
    os.makedirs(PLOTS_SAVE_DIR)

# --- Проверка наличия обязательных переменных ---
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY не найден в .env файле.")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL не найден в .env файле.")

# Создаем папку для графиков, если ее нет
if not os.path.exists(PLOTS_SAVE_DIR):
    os.makedirs(PLOTS_SAVE_DIR)

print("Конфигурация загружена.")
# Можно добавить вывод некоторых незащищенных параметров для отладки
# print(f"Модель GOOGLE_MODEL_NAME: {GOOGLE_MODEL_NAME}")
# print(
#     f"URL Базы данных: {'...' + DATABASE_URL[-10:] if DATABASE_URL else 'Не задан'}"
# )  # Не выводим полный URL
# print(f"Метрики для мониторинга: {len(METRICS_TO_MONITOR)}")
# print(f"Интервал мониторинга: {MONITORING_GENERAL_INTERVAL_SECONDS} сек")
# print(f"Папка для графиков: {PLOTS_SAVE_DIR}")
# print(f"Telegram Bot Token: {'Задан' if TELEGRAM_BOT_TOKEN else 'Не задан'}")
# print(f"Telegram Chat ID: {'Задан' if TELEGRAM_CHAT_ID else 'Не задан'}")
