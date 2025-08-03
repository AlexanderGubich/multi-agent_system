# mas_project/monitoring/monitor.py:

import logging
import time
import asyncio
import os
import matplotlib
matplotlib.use('Agg')
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers.json import JsonOutputParser
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import seaborn as sns # Добавляем Seaborn
from sqlalchemy import create_engine, text, exc, desc, asc # Добавили text, asc
from config import (
    DATABASE_URL, METRICS_TO_MONITOR, PLOTS_SAVE_DIR, MONITORING_GENERAL_INTERVAL_SECONDS
)
# Импортируем базовые настройки и утилиты
from config import DATABASE_URL, METRICS_TO_MONITOR,MONITORING_PLOT_FILENAME_TEMPLATE
from tools.notification_tools import _send_notification_logic
from tools.db_tools import get_db_engine

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - [%(name)s:%(lineno)d] - %(message)s')
logger = logging.getLogger(__name__)

# --- Состояния мониторинга (без изменений) ---
last_checked_times = {}
anomaly_status = {m['metric_name']: False for m in METRICS_TO_MONITOR}

last_plotted_times = {} # НОВОЕ: Для генерации графиков



# --- LLM Runnable для Анализа Аномалий ---
# Этот Runnable будет создан один раз и передан в цикл мониторинга

def create_anomaly_analyzer_runnable(llm):
    """Создает LangChain Runnable для анализа аномалий метрик."""

    system_prompt = """Ты - ИИ-аналитик, специализирующийся на мониторинге метрик.
Твоя задача - оценить, является ли представленное превышение порога метрики достаточно ЗНАЧИМЫМ для отправки СРОЧНОГО уведомления команде.

Тебе будут предоставлены:
- Имя метрики (`metric_name`)
- Текущее значение (`current_value`)
- Установленный порог (`threshold`), который уже превышен.

Учитывай следующие факторы:
- **Величина превышения:** Насколько `current_value` больше `threshold`? Небольшое превышение может быть менее критичным.
- **Абсолютное значение:** Иногда само по себе высокое значение уже критично, даже если порог превышен ненамного.

Твой ответ ДОЛЖЕН быть ТОЛЬКО в формате JSON со следующими ключами:
- `notify` (boolean): `true`, если нужно отправить срочное уведомление, `false` в противном случае.
- `reason` (string): Краткое пояснение твоего решения (например, "Значительное превышение порога", "Небольшое превышение, можно понаблюдать", "Критически высокое значение").

Пример ответа:
{{"notify": true, "reason": "Значительное превышение порога (в 2 раза)."}} <-- ИЗМЕНЕНО

Еще пример:
{{"notify": false, "reason": "Небольшое превышение порога (на 5%)."}} <-- ИЗМЕНЕНО

ВАЖНО: Возвращай ТОЛЬКО JSON и ничего больше.
"""
    prompt_template = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("human", "Анализ метрики: metric_name='{metric_name}', current_value={current_value}, threshold={threshold}")
    ])

    # Используем JsonOutputParser для парсинга ответа LLM
    return prompt_template | llm | JsonOutputParser()

def plot_metric_trend(metric_name: str, data: pd.DataFrame, threshold: Optional[float], save_path: str) -> bool:
    """Строит график временного ряда для метрики и сохраняет его."""
    if data.empty or 'timestamp' not in data.columns or 'value' not in data.columns:
        # logger.warning(f"Некорректные или пустые данные для графика '{metric_name}'.")
        if os.path.exists(save_path): # Удаляем старый график, если данных нет
            try:
                os.remove(save_path)
                # logger.info(f"Удален старый файл графика: {save_path}")
            except OSError as e:
                print()
#                 logger.error(f"Не удалось удалить старый файл графика {save_path}: {e}")
        return False
    if len(data) < 2:
#         logger.warning(f"Недостаточно точек ({len(data)}) для линейного графика '{metric_name}'.")
        return False # Не строим график с одной точкой

#     logger.info(f"Построение графика для '{metric_name}' ({len(data)} точек) -> {save_path}")
    try:
        sns.set_theme(style="whitegrid")
        plt.figure(figsize=(12, 6))
        ax = sns.lineplot(data=data, x='timestamp', y='value', marker='.')
        if threshold is not None:
            ax.axhline(threshold, color='r', linestyle='--', label=f'Порог ({threshold:.2f})')
            ax.legend()
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M:%S %d-%b')) # Формат времени и даты
        plt.xticks(rotation=30, ha='right')
        plt.title(f"Динамика метрики '{metric_name}'")
        plt.xlabel("Время")
        plt.ylabel("Значение")
        plt.tight_layout()
        plt.savefig(save_path) # Перезаписываем файл
        plt.close()
#         logger.debug(f"График для '{metric_name}' успешно сохранен.")
        return True
    except Exception as e:
#         logger.error(f"Ошибка при построении/сохранении графика для '{metric_name}': {e}", exc_info=True)
        plt.close()
        return False
async def generate_monitoring_plots():
    """Получает данные и генерирует графики для настроенных метрик."""
    now = time.time()
#     logger.debug("Запуск генерации графиков мониторинга...")
    plotted_count = 0

    metrics_to_plot = [m for m in METRICS_TO_MONITOR if m.get('plot_enabled') and 'timestamp_column' in m]
    if not metrics_to_plot:
#         logger.debug("Нет метрик, настроенных для построения графиков.")
        return

    try:
        engine = get_db_engine()
    except Exception as e:
        logger.error(f"Ошибка получения DB Engine при генерации графиков: {e}")
        return

    for metric_config in metrics_to_plot:
        metric_name = metric_config['metric_name']
        plot_interval = metric_config.get('plot_interval_seconds', 300)

        # Проверяем, пора ли обновлять график
        last_plotted = last_plotted_times.get(metric_name, 0)
        if now - last_plotted < plot_interval:
            continue # Еще не время

        # logger.info(f"Обновление графика для метрики: '{metric_name}'")
        last_plotted_times[metric_name] = now # Обновляем время последней генерации

        try:
            # Получаем параметры из конфига
            plot_lookback_minutes = metric_config.get('plot_lookback_minutes', 60)
            table = metric_config['table']
            value_column = metric_config['value_column']
            timestamp_column = metric_config['timestamp_column'] # Уже проверили, что он есть
            threshold = metric_config.get('threshold')

            # Определяем временной интервал
            # min_time = datetime.utcnow() - timedelta(minutes=plot_lookback_minutes)
            # params = {'min_time': min_time, 'metric_name': metric_name}

            # Безопасные имена
            safe_table = ''.join(c for c in table if c.isalnum() or c == '_')
            safe_value_col = ''.join(c for c in value_column if c.isalnum() or c == '_')
            safe_ts_col = ''.join(c for c in timestamp_column if c.isalnum() or c == '_')

            # Собираем запрос
            # Простой фильтр по metric_name, если таблица == 'metrics' (упрощение)
            metric_filter_sql = "AND metric_name = :metric_name" if table == 'metrics' else ""

            query_str = f"""
                SELECT {safe_ts_col} as timestamp, {safe_value_col} as value
                FROM {safe_table}
                ORDER BY {safe_ts_col} ASC
            """
            query = text(query_str)
#             logger.debug(f"SQL для графика '{metric_name}': {query} ")

            # Выполняем запрос и читаем в DataFrame
            with engine.connect() as connection:
                df = pd.read_sql(query, connection, parse_dates=['timestamp'])
                # Убедимся, что timestamp это datetime
                df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')
                df = df.dropna(subset=['timestamp']) # Удаляем строки с невалидными датами

            # Строим и сохраняем график
            save_filename = MONITORING_PLOT_FILENAME_TEMPLATE.format(metric_name=metric_name)
            save_path = os.path.join(PLOTS_SAVE_DIR, save_filename)

            # Вызов синхронной функции построения графика
            # Для CPU-bound задач лучше использовать asyncio.to_thread,
            # но matplotlib/seaborn могут быть капризны с потоками.
            # Пока вызываем напрямую в event loop'е, созданном asyncio.run.
            plot_success = plot_metric_trend(metric_name, df, threshold, save_path)
            if plot_success:
                plotted_count += 1

        except exc.SQLAlchemyError as e:
            logger.error(f"Ошибка SQLAlchemy при получении данных для графика '{metric_name}': {e}")
        except Exception as e:
            logger.error(f"Непредвиденная ошибка при генерации графика для '{metric_name}': {e}", exc_info=True)

    if plotted_count > 0:
        print()
#         logger.debug(f"Генерация {plotted_count} графиков завершена.")


# --- Основная Логика Мониторинга (обновленная) ---

async def check_metrics_and_notify(anomaly_analyzer):
    """
    Проверяет метрики, использует LLM для оценки аномалий и отправляет уведомления.
    """
    now = time.time()
    # logger.debug("Запуск проверки метрик (с анализом LLM)...")

    if not METRICS_TO_MONITOR:
#         logger.debug("Нет метрик для мониторинга в конфигурации.")
        return

    if anomaly_analyzer is None:
#         logger.error("LLM анализатор аномалий не передан в check_metrics_and_notify.")
        return

    try:
        engine = get_db_engine()
    except Exception as e:
#         logger.error(f"Ошибка получения DB Engine в мониторинге: {e}")
        return

    processed_metrics = 0
    for metric_config in METRICS_TO_MONITOR:

        metric_name = metric_config['metric_name']
        table = metric_config['table']
        value_column = metric_config['value_column']
        threshold = metric_config['threshold']
        interval = metric_config.get('check_interval_seconds', 60)
        timestamp_column = metric_config.get('timestamp_column', 'timestamp')


        last_checked = last_checked_times.get(metric_name, 0)
        if now - last_checked < interval:
            continue

        # logger.info(f"Проверка метрики: '{metric_name}' (Таблица: {table}, Порог: >{threshold})")
        last_checked_times[metric_name] = now

        try:
            with engine.connect() as connection:

                time_filter = ""
                params = {}

                safe_table = ''.join(c for c in table if c.isalnum() or c == '_')
                safe_value_col = ''.join(c for c in value_column if c.isalnum() or c == '_')
                safe_ts_col = ''.join(
                    c for c in timestamp_column if c.isalnum() or c == '_') if timestamp_column else None


                query_str = (f"SELECT {safe_value_col} FROM {safe_table} {time_filter} where value >1000 "
                             f"ORDER BY {safe_ts_col if safe_ts_col else '1'} DESC LIMIT 1")
                query = text(query_str)
                # logger.info(query)

                # logger.debug(f"Выполнение SQL для мониторинга '{metric_name}': {query} с параметрами {params}")
                result = connection.execute(query, params).scalar_one_or_none()




                current_value = float(result)
                logger.info(f"Метрика '{metric_name}': Текущее значение = {current_value}")

                # --- Логика принятия решения ---
                was_anomaly = anomaly_status.get(metric_name, False)
                is_above_threshold = current_value > threshold

                if is_above_threshold and not was_anomaly:
                    # Порог превышен ВПЕРВЫЕ -> Запрашиваем LLM
                    logger.info(f"Метрика '{metric_name}' превысила порог ({threshold}). Запрос к LLM для оценки...")
                    try:
                        llm_decision = await anomaly_analyzer.ainvoke({
                            "metric_name": metric_name,
                            "current_value": current_value,
                            "threshold": threshold
                        })

                        logger.info(f"Решение LLM для '{metric_name}': {llm_decision}")


                        should_notify = llm_decision.get("notify", False)
                        reason = llm_decision.get("reason", "Нет пояснения от LLM.")

                        if should_notify:
                            message = (f"🚨 ОБНАРУЖЕНА ЗНАЧИМАЯ АНОМАЛИЯ (по мнению LLM) 🚨\n"
                                       f"Метрика: '{metric_name}'\n"
                                       f"Текущее значение: {current_value:.2f}\n"
                                       f"Порог: > {threshold:.2f}\n"
                                       f"Комментарий LLM: {reason}")
                            logger.warning(message)
                            # Отправляем уведомление
                            import asyncio
                            asyncio.create_task(_send_notification_logic(message))

                            anomaly_status[metric_name] = True  # Помечаем аномалию активной
                        else:
                            logger.info(f"LLM решил НЕ уведомлять об аномалии '{metric_name}'. Причина: {reason}")
                            # Аномалию не активируем, если LLM сказал не уведомлять

                    except Exception as llm_err:
                        logger.error(f"Ошибка при вызове или обработке ответа LLM для '{metric_name}': {llm_err}",
                                     exc_info=True)
                        # Fallback: отправить уведомление по старинке? Или нет?
                        # Пока не будем отправлять, если LLM упал.
                        logger.warning(
                            f"Не удалось получить решение LLM для '{metric_name}', уведомление не отправлено.")


                elif not is_above_threshold and was_anomaly:
                    # Значение вернулось к норме -> Уведомляем без LLM
                    message = (f"✅ НОРМАЛИЗАЦИЯ ✅\n"
                               f"Метрика: '{metric_name}'\n"
                               f"Текущее значение: {current_value:.2f}\n"
                               f"(Порог был: > {threshold:.2f})")
                    logger.info(message)
                    # Отправляем уведомление о нормализации
                    import asyncio
                    asyncio.create_task(_send_notification_logic(message))
                    anomaly_status[metric_name] = False  # Снимаем флаг аномалии

                processed_metrics += 1

        except exc.SQLAlchemyError as e:
            logger.error(f"Ошибка SQLAlchemy при проверке метрики '{metric_name}': {e}")
        except ValueError as e:
            logger.error(f"Ошибка преобразования значения метрики '{metric_name}' в float: {e} (значение: {result})")
        except Exception as e:
            logger.error(f"Непредвиденная ошибка при проверке метрики '{metric_name}': {e}", exc_info=True)

    if processed_metrics > 0:
        logger.debug(f"Проверка {processed_metrics} метрик завершена.")
    else:
        logger.debug("Ни одна метрика не требовала проверки в этом цикле.")


async def run_monitoring_loop(llm):
    """
    АСИНХРОННЫЙ Бесконечный цикл, который периодически запускает
    проверку аномалий и генерацию графиков в рамках основного event loop.
    """
    logger.info("Асинхронный фоновый мониторинг (с LLM и графиками) запущен.")

    anomaly_analyzer = None
    if llm:
        try:
            anomaly_analyzer = create_anomaly_analyzer_runnable(llm)
            print("Runnable для анализа аномалий создан.")
        except Exception as e:
            logger.error(f"Не удалось создать Runnable для анализа аномалий: {e}", exc_info=True)
            # Мониторинг может продолжать работу без LLM-анализа, если нужно

    interval_seconds = MONITORING_GENERAL_INTERVAL_SECONDS

    while True:
        logger.debug(f"Новая итерация цикла мониторинга (пауза {interval_seconds} сек)...")
        try:
            # Запускаем проверку аномалий
            logger.debug("Запуск проверки аномалий...")
            # Передаем анализатор, даже если он None (функция должна это обработать)
            await check_metrics_and_notify(anomaly_analyzer)

            # Запускаем генерацию графиков
            logger.debug("Запуск генерации графиков...")
            await generate_monitoring_plots()

            # Пауза перед следующей итерацией
            await asyncio.sleep(interval_seconds)

        except asyncio.CancelledError:
            logger.info("Цикл мониторинга прерван (CancelledError).")
            break # Выход из цикла while True
        except Exception as e:
            logger.error(f"Ошибка в основной итерации цикла мониторинга: {e}", exc_info=True)
            # Добавляем небольшую паузу после ошибки, чтобы не спамить лог
            await asyncio.sleep(min(interval_seconds, 30)) # Пауза не более 30 сек после ошибки

    logger.info("Асинхронный фоновый мониторинг остановлен.")