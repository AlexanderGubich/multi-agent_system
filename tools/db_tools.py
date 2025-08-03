# mas_project/tools/db_tools.py:

import logging
from typing import List, Dict, Any, Optional

from sqlalchemy import create_engine, text, inspect, MetaData, Connection, exc
from langchain_core.tools import tool
from tabulate import tabulate  # Для красивого вывода таблиц

from config import DATABASE_URL, DEFAULT_SQL_ROW_LIMIT

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

# --- Database Connection Handling ---
_engine = None


def get_db_engine():
    """Возвращает синглтон-экземпляр SQLAlchemy engine."""
    global _engine
    if _engine is None:
        if not DATABASE_URL:
            raise ValueError("DATABASE_URL не настроен в конфигурации.")
        try:
            _engine = create_engine(DATABASE_URL)
            # Пробное подключение для проверки
            with _engine.connect() as connection:
                print("Успешное подключение к базе данных.")
        except exc.SQLAlchemyError as e:
            logging.error(f"Ошибка подключения к базе данных: {e}")
            _engine = (
                None  # Сбрасываем, чтобы не использовать невалидный engine
            )
            raise ConnectionError(f"Не удалось подключиться к БД: {e}") from e
    return _engine


def _execute_safe_query(
    connection: Connection, query: str, params: Optional[Dict] = None
) -> List[Dict[str, Any]]:
    """Выполняет ТОЛЬКО SELECT запрос и возвращает результат."""
    # Простая, но важная проверка: разрешаем только SELECT
    if not query.strip().upper().startswith("SELECT"):
        raise ValueError("Разрешены только SELECT запросы.")

    try:
        # Используем text() для безопасной параметризации, если params переданы
        statement = text(query)
        result_proxy = connection.execute(statement, params or {})

        # Проверяем, есть ли строки для возврата (не все SELECT возвращают строки, e.g., COUNT)
        if result_proxy.returns_rows:
            columns = list(result_proxy.keys())
            results = [
                dict(zip(columns, row)) for row in result_proxy.fetchall()
            ]
            return results
        else:
            # Для запросов типа COUNT(*) или если SELECT не вернул строк
            # Пытаемся получить scalar_one_or_none(), если это был COUNT
            try:
                scalar_result = result_proxy.scalar_one_or_none()
                if scalar_result is not None:
                    # Возвращаем как будто это таблица с одной строкой и колонкой 'result'
                    return [{"result": scalar_result}]
                else:
                    return []  # Пустой результат, если ничего не вернулось
            except exc.MultipleResultsFound:
                # Это не должно произойти для COUNT, но на всякий случай
                logging.warning(
                    "Запрос не вернул строки, но и не является скалярным."
                )
                return []
            except (
                Exception
            ):  # Ловим другие возможные ошибки при попытке получить скаляр
                return []  # Безопасный возврат пустого списка

    except exc.SQLAlchemyError as e:
        logging.error(f"Ошибка выполнения SQL запроса: {e}\nЗапрос: {query}")
        # Можно вернуть информацию об ошибке или пробросить исключение выше
        raise RuntimeError(f"Ошибка SQL: {e}") from e


def _format_results_to_text(results: List[Dict[str, Any]]) -> str:
    """Форматирует список словарей в текстовую таблицу."""
    if not results:
        return "Нет данных для отображения."
    try:
        # Используем tabulate для красивого форматирования
        headers = results[0].keys()
        rows = [list(row.values()) for row in results]
        return tabulate(rows, headers=headers, tablefmt="grid")
    except Exception as e:
        logging.error(f"Ошибка форматирования результатов: {e}")
        # Возвращаем как есть, если tabulate не сработал
        return str(results)


# --- LangChain Tools ---


@tool("get_database_schema")
def get_database_schema(specific_table: Optional[str] = None) -> str:
    """
    Возвращает схему базы данных.
    Если указано `specific_table`, возвращает информацию о колонках этой таблицы.
    Иначе возвращает список всех таблиц.
    """
    try:
        engine = get_db_engine()
        inspector = inspect(engine)
        if specific_table:
            if not inspector.has_table(specific_table):
                return f"Ошибка: Таблица '{specific_table}' не найдена."
            columns = inspector.get_columns(specific_table)
            schema_info = f"Схема таблицы '{specific_table}':\n"
            schema_info += tabulate(
                [
                    [
                        col["name"],
                        str(col["type"]),
                        "Да" if col["primary_key"] else "Нет",
                        "Да" if col["nullable"] else "Нет",
                    ]
                    for col in columns
                ],
                headers=[
                    "Имя колонки",
                    "Тип данных",
                    "Первичный ключ",
                    "Может быть NULL",
                ],
                tablefmt="grid",
            )
            # Добавим информацию о внешних ключах
            fks = inspector.get_foreign_keys(specific_table)
            if fks:
                schema_info += "\n\nВнешние ключи:\n"
                schema_info += tabulate(
                    [
                        [
                            fk["constrained_columns"],
                            fk["referred_table"],
                            fk["referred_columns"],
                        ]
                        for fk in fks
                    ],
                    headers=[
                        "Локальные колонки",
                        "Ссылается на таблицу",
                        "Ссылается на колонки",
                    ],
                    tablefmt="grid",
                )

            return schema_info
        else:
            tables = inspector.get_table_names()
            return f"Доступные таблицы в базе данных:\n{', '.join(tables)}"
    except ConnectionError as e:
        return f"Ошибка подключения к БД при получении схемы: {e}"
    except Exception as e:
        logging.error(f"Ошибка при получении схемы БД: {e}", exc_info=True)
        return f"Произошла внутренняя ошибка при получении схемы БД: {e}"


@tool("execute_sql_query")
def execute_sql_query(query: str) -> str:
    """
    Выполняет БЕЗОПАСНЫЙ (только SELECT) SQL-запрос к базе данных PostgreSQL
    и возвращает результат в виде текста.
    Для запросов на выборку данных (SELECT * ...) используй LIMIT,
    например, 'SELECT * FROM users LIMIT {DEFAULT_SQL_ROW_LIMIT}'.
    Не используй этот инструмент для получения схемы, для этого есть 'get_database_schema'.
    """
    logging.info(f"Попытка выполнить SQL: {query}")
    try:
        engine = get_db_engine()
        with engine.connect() as connection:
            with connection.begin():
                results = _execute_safe_query(connection, query)
                formatted_results = _format_results_to_text(results)
                logging.info(
                    f"Результат SQL запроса (первые 100 символов): {formatted_results[:100]}..."
                )
                return formatted_results
    except ConnectionError as e:
        return f"Ошибка подключения к БД при выполнении запроса: {e}"
    except ValueError as e:
        logging.warning(
            f"Отклонен небезопасный SQL запрос: {query}. Ошибка: {e}"
        )
        return f"Ошибка: {e}"
    except RuntimeError as e:
        return f"Ошибка выполнения SQL запроса: {e}"
    except Exception as e:
        logging.error(
            f"Непредвиденная ошибка при выполнении SQL: {e}", exc_info=True
        )
        return f"Произошла внутренняя ошибка при выполнении запроса: {e}"


def get_database_schema_logic(specific_table: Optional[str] = None) -> str:
    """
    Возвращает схему базы данных (логика без декоратора @tool).
    Если указано `specific_table`, возвращает информацию о колонках этой таблицы.
    Иначе возвращает список всех таблиц.
    """
    logging.debug(
        f"Вызов get_database_schema_logic для: {specific_table or 'всех таблиц'}"
    )
    try:
        engine = get_db_engine()
        inspector = inspect(engine)
        if specific_table:
            if not inspector.has_table(specific_table):
                return f"Ошибка: Таблица '{specific_table}' не найдена."
            columns = inspector.get_columns(specific_table)
            schema_info = f"Схема таблицы '{specific_table}':\n"
            schema_info += tabulate(
                [
                    [
                        col["name"],
                        str(col["type"]),
                        "Да" if col["primary_key"] else "Нет",
                        "Да" if col["nullable"] else "Нет",
                    ]
                    for col in columns
                ],
                headers=[
                    "Имя колонки",
                    "Тип данных",
                    "Первичный ключ",
                    "Может быть NULL",
                ],
                tablefmt="grid",
            )
            fks = inspector.get_foreign_keys(specific_table)
            if fks:
                schema_info += "\n\nВнешние ключи:\n"
                schema_info += tabulate(
                    [
                        [
                            fk["constrained_columns"],
                            fk["referred_table"],
                            fk["referred_columns"],
                        ]
                        for fk in fks
                    ],
                    headers=[
                        "Локальные колонки",
                        "Ссылается на таблицу",
                        "Ссылается на колонки",
                    ],
                    tablefmt="grid",
                )
            return schema_info
        else:
            tables = inspector.get_table_names()
            return f"Доступные таблицы в базе данных:\n{', '.join(tables)}"
    except ConnectionError as e:
        # Логируем ошибку подключения здесь тоже
        logging.error(f"Ошибка подключения к БД при получении схемы: {e}")
        return f"Ошибка подключения к БД при получении схемы: {e}"
    except Exception as e:
        logging.error(f"Ошибка при получении схемы БД: {e}", exc_info=True)
        return f"Произошла внутренняя ошибка при получении схемы БД: {e}"


@tool("get_database_schema")  # Имя инструмента остается прежним для LLM
def get_database_schema_tool(specific_table: Optional[str] = None) -> str:
    """
    Возвращает схему базы данных. (Инструмент LangChain)
    Если указано `specific_table`, возвращает информацию о колонках этой таблицы.
    Иначе возвращает список всех таблиц. Используй этот инструмент, если пользователь явно спрашивает о схеме.
    """
    # Инструмент теперь просто вызывает внутреннюю логику
    return get_database_schema_logic(specific_table)


# Список инструментов для передачи агенту
db_tools = [get_database_schema_tool, execute_sql_query]

# Пример использования (для локального тестирования)
if __name__ == "__main__":
    print("--- Тестирование Инструментов БД ---")
    print("\n1. Получение списка таблиц:")
    print(get_database_schema())

    print("\n2. Получение схемы таблицы 'users':")
    print(get_database_schema(specific_table="users"))

    print("\n3. Получение схемы таблицы 'metrics':")
    print(get_database_schema(specific_table="metrics"))

    print(f"\n4. Выполнение запроса: SELECT COUNT(*) FROM users")
    print(execute_sql_query("SELECT COUNT(*) FROM users"))

    print(f"\n5. Выполнение запроса: SELECT * FROM users LIMIT 3")
    print(execute_sql_query("SELECT * FROM users LIMIT 3"))

    print(
        f"\n6. Выполнение запроса: SELECT name, registration_date FROM users WHERE gender = 'female' LIMIT 2"
    )
    print(
        execute_sql_query(
            "SELECT name, registration_date FROM users WHERE gender = 'female' LIMIT 2"
        )
    )  # Безопасный запрос

    print("\n7. Попытка выполнить небезопасный запрос (DROP TABLE):")
    print(execute_sql_query("DROP TABLE users"))  # Должен вернуть ошибку

    print("\n8. Выполнение запроса с ошибкой синтаксиса:")
    print(
        execute_sql_query("SELECT name FROM users WHER id = 1")
    )  # Должен вернуть ошибку SQL

    print("\n9. Запрос к несуществующей таблице:")
    print(
        execute_sql_query("SELECT * FROM non_existent_table LIMIT 1")
    )  # Должен вернуть ошибку SQL

    print("\n10. Получение схемы несуществующей таблицы:")
    print(
        get_database_schema(specific_table="non_existent_table")
    )  # Должен вернуть ошибку

    # Закрываем соединение после тестов
    if _engine:
        _engine.dispose()
        logging.info("Соединение с БД закрыто после тестов.")
    print("\n--- Тестирование Завершено ---")
