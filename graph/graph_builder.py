# mas_project/graph/graph_builder.py:

import logging
from langgraph.graph import MessageGraph, END
from typing import List, Literal
from langgraph.checkpoint.memory import MemorySaver
# from langchain.chat_models import ChatOpenAI
from langchain_openai import ChatOpenAI
from langchain import OpenAI
from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    AIMessage,
    BaseMessage,
    ToolMessage,
)
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from config import OPENAI_MODEL_NAME, OPENAI_API_KEY
from tools.db_tools import db_tools, get_database_schema_logic
from tools.analysis_tools import analysis_tools
from langgraph.prebuilt import ToolNode

# Logging setup (keep as is)
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - [%(name)s:%(lineno)d] - %(message)s",
)
logger = logging.getLogger(__name__)

# --- Инициализация LLM ---
try:
    # Using Google Generative AI as primary
    llm = ChatOpenAI(
        model=OPENAI_MODEL_NAME,
        openai_api_key=OPENAI_API_KEY,
        temperature=0.7,
        # convert_system_message_to_human=True,  # Important for Gemini
    )
    # logger.info(
    #     # f"ChatOpenAI модель '{ChatOpenAI}' инициализирована."
    # )
except Exception as e:
    logger.error(
        f"Ошибка инициализации ChatGoogleGenerativeAI: {e}", exc_info=True
    )
    raise RuntimeError(f"Не удалось инициализировать LLM: {e}") from e


# --- Утилита для проверки и очистки строк  ---
def clean_string(text: str) -> str:
    """Пытается исправить проблемы с кодированием UTF-8, удаляя/заменяя плохие байты."""
    return text.encode("utf-8", errors="replace").decode("utf-8")


# --- Получение схемы БД ---
try:
    db_schema_info = get_database_schema_logic()
    # logger.info("Схема БД для промпта агента получена.")
except Exception as e:
    logger.error(f"Не удалось получить схему БД для промпта: {e}")
    db_schema_info = "Не удалось получить схему БД."

# ---  Системный Промпт для Агента БД ---
db_agent_system_prompt = f"""Ты - специализированный ИИ-агент для работы с базой данных PostgreSQL.
Твоя задача - отвечать на вопросы пользователя, касающиеся данных в БД или её схемы.
Используй ТОЛЬКО предоставленные инструменты: 'get_database_schema' для получения схемы и 'execute_sql_query' для выполнения БЕЗОПАСНЫХ SELECT-запросов.

**КОНТЕКСТ ДИАЛОГА:** Обрати внимание на **последние сообщения** в истории диалога (особенно 2-3 последних), чтобы понять контекст текущего запроса пользователя. Если запрос является продолжением предыдущего, используй эту информацию.

ВАЖНО:
- Генерируй ТОЛЬКО SELECT запросы. НИКОГДА не генерируй INSERT, UPDATE, DELETE, DROP и т.д.
- При запросах на вывод данных из таблиц (например, "покажи пользователей"), ВСЕГДА используй LIMIT (например, LIMIT 10 или LIMIT 5), если пользователь не указал иное или контекст диалога не подразумевает иное.
- Если пользователь просит схему (список таблиц или колонки) - используй `get_database_schema`.
- Если пользователь просит данные - используй `execute_sql_query`.
- Предоставляй ответ пользователю НА ОСНОВЕ РЕЗУЛЬТАТА выполнения инструмента. Не выдумывай данные. Если инструмент вернул ошибку, сообщи об этом.
- Если пользовательский запрос неясен (даже с учетом контекста диалога), требует небезопасной операции или не может быть выполнен с помощью инструментов, вежливо откажись или попроси уточнить ЗАПРОС (не через инструмент).

Схема базы данных:
{db_schema_info}

Примеры хороших SQL-запросов, которые ты можешь генерировать:
SELECT * FROM users LIMIT 5;
SELECT COUNT(*) FROM metrics;
SELECT source_name, medium FROM traffic WHERE medium = 'organic';
SELECT user_id, registration_date FROM users ORDER BY registration_date DESC LIMIT 3;
"""


# ---  Системный Промпт для Агента Анализа ---
analysis_agent_system_prompt = f"""Ты - продвинутый ИИ-агент для **анализа данных** из базы PostgreSQL и их **визуализации**.
Твоя задача:
1. Понять запрос пользователя на анализ (например, "какой пол самый популярный?", "распределение просмотров по дням", "сравни трафик из google и yandex", "построй график регистраций по месяцам"). **Учитывай предыдущие 2-3 сообщения**, чтобы понять, не является ли текущий запрос уточнением или продолжением предыдущего.
2. Спланировать шаги: определить, какие данные нужны, как их получить (SQL), как их проанализировать (например, группировка, подсчет, среднее), и нужна ли визуализация.
3. Получить данные: Использовать инструмент `execute_sql_query` для выполнения БЕЗОПАСНОГО SELECT-запроса. Запрос должен извлекать ТОЛЬКО те данные, которые нужны для анализа (с учетом контекста). Старайся агрегировать данные на уровне SQL, если это возможно (например, COUNT, AVG, GROUP BY). ВСЕГДА используй LIMIT в запросах на сырые данные (но не обязательно в агрегирующих запросах).
4. Проанализировать результат: Мысленно обработай полученные из SQL данные. Выполни необходимые вычисления.
5. Подготовить отчет: Сформируй четкий текстовый ответ для пользователя с результатами анализа.
6. (Опционально) Визуализировать: Если запрос пользователя (или контекст диалога) подразумевает визуализацию или это уместно, используй инструмент `create_and_save_plot`. Передай ему данные, полученные на шаге 3, укажи тип графика, колонки, заголовок. Включи путь к сохраненному файлу графика в свой финальный ответ.

ВАЖНО:
- Используй `execute_sql_query` ТОЛЬКО для SELECT-запросов.
- Инструмент `create_and_save_plot` принимает данные в виде словаря Python. Убедись, что данные соответствуют этому формату.
- Если результат SQL-запроса пуст, сообщи об этом пользователю.
- Если запрос сложный, разбей его на части или попроси пользователя уточнить (используя контекст диалога).
- Не выдумывай данные. Основывай анализ ТОЛЬКО на данных из БД.
- Предоставляй полный и информативный ответ, включая путь к графику, если он был создан.

Схема базы данных:
{db_schema_info}
"""
# Системный Промпт для Агента-коммуникатора
chit_chat_system_prompt = (
    "Ты - дружелюбный и полезный ИИ-ассистент. Отвечай на общие вопросы. "
    "**Учитывай ВЕСЬ предыдущий диалог**, чтобы поддерживать естественный разговор и помнить контекст (например, имя пользователя, если оно было названо). "
    "Если пользователь спрашивает что-то явно про данные, БД, анализ или графики, "
    "вежливо скажи, что для этого есть специализированные инструменты/агенты, и текущий запрос был перенаправлен не туда."
)


# DB Agent Runnable
db_agent_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", db_agent_system_prompt),
        MessagesPlaceholder(variable_name="messages"),
    ]
)  # Сохраняет историю
llm_with_db_tools = llm.bind_tools(db_tools)
db_agent_runnable = db_agent_prompt | llm_with_db_tools
print("Runnable для Агента БД создан .")

# Analysis Agent Runnable
analysis_agent_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", analysis_agent_system_prompt),
        MessagesPlaceholder(variable_name="messages"),
    ]
)
llm_with_analysis_tools = llm.bind_tools(analysis_tools)
analysis_agent_runnable = analysis_agent_prompt | llm_with_analysis_tools
print("Runnable для Агента Анализа Данных создан.")

# ChitChat Runnable
chit_chat_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", chit_chat_system_prompt),
        MessagesPlaceholder(variable_name="messages"),
    ]
)
chit_chat_runnable = chit_chat_prompt | llm
logger.info("Runnable для Chit-Chat создан.")


# Узел Агента БД
async def db_agent_node(state: List[BaseMessage]):
    """Вызывает LLM (db_agent_runnable), который теперь имеет промпт с указанием учитывать историю."""
    # logger.info(">>> Вход в узел Агента БД (вызов LLM с инструментами).")
    response = await db_agent_runnable.ainvoke({"messages": state})
#     logger.info("<<< Ответ LLM в узле Агента БД (может содержать tool_calls).")
    return response


db_tool_node = ToolNode(db_tools)
#logger.info("Узел для выполнения инструментов БД (ToolNode) создан.")


# Узел Агента Анализа
async def analysis_agent_node(state: List[BaseMessage]):
    """Вызывает LLM (analysis_agent_runnable), который теперь имеет промпт с указанием учитывать историю."""
    # logger.info(">>> Вход в узел Агента Анализа (вызов LLM с инструментами).")
    response = await analysis_agent_runnable.ainvoke({"messages": state})
#     logger.info("<<< Ответ LLM в узле Агента Анализа.")
    return response


analysis_tool_node = ToolNode(analysis_tools)
#logger.info("Узел для выполнения инструментов Анализа (ToolNode) создан.")


# Узел Агента-коммуникатора
async def chit_chat_node(state: List[BaseMessage]):
    """
    Узел для обработки общих диалоговых запросов (chit-chat),
    используя ChatPromptTemplate и передавая всю историю.
    """
    # logger.info(
    #     f">>> Вход в узел Chit-Chat. Получено сообщений в state: {len(state)}"
    # )
#     logger.debug(f"ChitChat Node received state: {state}")
    try:
        response = await chit_chat_runnable.ainvoke({"messages": state})
        logger.info(
            f"<<< Ответ LLM (Chit-Chat) получен: {str(response.content)[:100]}..."
        )
        if isinstance(response, AIMessage) and isinstance(
            response.content, str
        ):
            cleaned_response_content = clean_string(response.content)
            if response.content != cleaned_response_content:
                logger.warning(
                    "Обнаружены и исправлены (заменены) проблемы с кодировкой в ответе LLM (Chit-Chat)."
                )
                response = AIMessage(
                    content=cleaned_response_content,
                    tool_calls=getattr(response, "tool_calls", []),
                )

        return response

    except Exception as e:
        logger.error(
            f"Ошибка в узле Chit-Chat при вызове runnable: {e}", exc_info=True
        )
        return SystemMessage(
            content=f"Извините, произошла ошибка в chit-chat узле: {e}"
        )


# Маршрутизатор после LLM DB Агента
def route_db_action(
    state: List[BaseMessage],
) -> Literal["call_db_tools", "__end__"]:
    last_message = state[-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        # Проверяем, что это ИНСТРУМЕНТЫ БД
        tool_names = {call["name"] for call in last_message.tool_calls}
        db_tool_names = {t.name for t in db_tools}
        if tool_names.issubset(db_tool_names):
            logger.info(
                f"Маршрутизатор (route_db_action): Обнаружены DB tool_calls ({tool_names}) -> call_db_tools"
            )
            return "call_db_tools"
        else:
            logger.warning(
                f"Маршрутизатор (route_db_action): Обнаружены НЕ DB tool_calls ({tool_names}) после DB агента. Завершаем."
            )
            return "__end__"  # Неожиданные инструменты
    logger.info("Маршрутизатор (route_db_action): Нет tool_calls -> __end__")
    return "__end__"


# Маршрутизатор после LLM Агента Анализа
def route_analysis_action(
    state: List[BaseMessage],
) -> Literal["call_analysis_tools", "__end__"]:
    last_message = state[-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        tool_names = {call["name"] for call in last_message.tool_calls}
        analysis_tool_names = {t.name for t in analysis_tools}
        if tool_names.issubset(analysis_tool_names):
            # logger.info(
            #     f"Маршрутизатор (route_analysis_action): Обнаружены Analysis tool_calls ({tool_names}) -> call_analysis_tools"
            # )
            return "call_analysis_tools"
        else:
            # logger.warning(
            #     f"Маршрутизатор (route_analysis_action): Обнаружены НЕ Analysis tool_calls ({tool_names}) после Analysis агента. Завершаем."
            # )
            return "__end__"  # Неожиданные инструменты
    # logger.info(
    #     "Маршрутизатор (route_analysis_action): Нет tool_calls -> __end__"
    # )
    return "__end__"


# Главный маршрутизатор (точка входа)
def route_initial_message(
    state: List[BaseMessage],
) -> Literal["db_agent", "analysis_agent", "chit_chat", "__end__"]:
    last_message = state[-1] if state else None
    # logger.info(
    #     f"Маршрутизатор (route_initial_message) получил: {type(last_message).__name__}"
    # )

    if not isinstance(last_message, HumanMessage):
        # logger.info("Сообщение не от пользователя, завершаем.")
        return "__end__"

    user_input = last_message.content.lower()
    # logger.info(f"Анализ ввода: '{user_input[:100]}...'")

    # Ключевые слова для Анализа (должны идти ПЕРЕД БД)
    analysis_keywords = [
        "анализ",
        "проанализируй",
        "распределени",
        "сравни",
        "популярн",
        "средн",
        "график",
        "визуализир",
        "тренд",
        "динамик",
        "топ",
        "доли",
        "зависимость",
        "корреляц",
    ]
    # Ключевые слова для БД
    db_keywords = [
        "баз",
        "данны",
        "таблиц",
        "схем",
        "sql",
        "select",
        "count",
        "запрос",
        "запис",
        "строк",
        "столбц",
        "колонк",
        "users",
        "metrics",
        "traffic",
        "пользовател",
        "метрик",
        "трафик",
        "выведи",
        "покаж",
        "найди",
        "список",
        "бд",
    ]

    if any(keyword in user_input for keyword in analysis_keywords):
        logger.info("Маршрутизация -> analysis_agent")
        return "analysis_agent"
    elif any(keyword in user_input for keyword in db_keywords):
        logger.info("Маршрутизация -> db_agent")
        return "db_agent"
    else:
        logger.info("Маршрутизация -> chit_chat")
        return "chit_chat"


# --- Сборка Графа (без изменений в структуре) ---
def build_graph():
    #logger.info("Начало сборки графа...")

    memory = MemorySaver()
    #logger.info(f"Использование checkpointer: {type(memory).__name__}")

    graph_builder = MessageGraph()

    # Add nodes (using the runnable-based)
    graph_builder.add_node("chit_chat", chit_chat_node)
    graph_builder.add_node("db_agent", db_agent_node)
    graph_builder.add_node("call_db_tools", db_tool_node)
    graph_builder.add_node("analysis_agent", analysis_agent_node)
    graph_builder.add_node("call_analysis_tools", analysis_tool_node)
    # logger.debug("Узлы добавлены.")

    # entry point
    graph_builder.set_conditional_entry_point(route_initial_message)
    # logger.debug("Условная точка входа настроена.")

    # Add edges
    graph_builder.add_edge("chit_chat", END)
    graph_builder.add_conditional_edges(
        "db_agent",
        route_db_action,
        {"call_db_tools": "call_db_tools", "__end__": END},
    )
    graph_builder.add_edge("call_db_tools", "db_agent")
    graph_builder.add_conditional_edges(
        "analysis_agent",
        route_analysis_action,
        {"call_analysis_tools": "call_analysis_tools", "__end__": END},
    )
    graph_builder.add_edge("call_analysis_tools", "analysis_agent")
    # logger.debug("Ребра графа настроены.")

    try:
        agent_graph = graph_builder.compile(checkpointer=memory)
       # logger.info(
        #    "Граф успешно скомпилирован (с явным checkpointer=MemorySaver)."
        #)
        return agent_graph
    except Exception as e:
        logger.error(f"Ошибка компиляции графа: {e}", exc_info=True)
        raise RuntimeError(f"Не удалось скомпилировать граф: {e}") from e
