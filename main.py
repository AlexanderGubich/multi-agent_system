# mas_project/main.py:
import asyncio
import logging
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
import uuid
from graph.graph_builder import build_graph, llm as main_llm, clean_string
from monitoring.monitor import run_monitoring_loop


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - [%(name)s:%(lineno)d] - %(message)s",
)
logger = logging.getLogger(__name__)


async def run_conversation(agent_graph):
    """Запускает цикл диалога с пользователем в консоли с сохранением состояния."""
    # print("\n--- Мультиагентная Система v0.4 (с памятью и очисткой ввода) ---")
    conversation_id = str(uuid.uuid4())
    #logger.info(f"Начало новой сессии диалога ID: {conversation_id}")
    config = {"configurable": {"thread_id": conversation_id}}

    while True:
        raw_user_input = None
        try:
            raw_user_input = await asyncio.to_thread(input, "Вы: ")
            # --- Убираем input сразу ---
            user_input = clean_string(raw_user_input)
            if raw_user_input != user_input:
                print()
                # logger.warning(
                #     f"Очищен пользовательский ввод: '{raw_user_input}' -> '{user_input}'"
                # )

        except (EOFError, KeyboardInterrupt):
            logger.warning(
                "Ввод прерван (EOF или KeyboardInterrupt). Завершение диалога."
            )
            break
        if user_input is None:
            continue

        if user_input.lower() in ["выход", "exit"]:
            #logger.info("Пользователь ввел команду выхода.")
            break
        if not user_input.strip():
            continue

        # Входные данные для этого шага - список новых сообщений (с очищенным контентом)
        inputs = [HumanMessage(content=user_input)]

        node_name = "Ассистент"  # Имя по умолчанию

        try:
            async for output_chunk in agent_graph.astream(inputs, config=config):
                last_message = None
                processed_node = list(output_chunk.keys())[0]
                output_value = output_chunk[processed_node]
                if isinstance(output_value, (AIMessage, ToolMessage)):
                    last_message = output_value
                elif isinstance(output_value, dict) and "messages" in output_value:
                    if (
                        isinstance(output_value["messages"], list)
                        and output_value["messages"]
                    ):
                        last_message = output_value["messages"][-1]

                if last_message:
                    node_name = processed_node
                    if isinstance(last_message, AIMessage):
                        content_to_print = (
                            last_message.content
                            if isinstance(last_message.content, str)
                            else str(last_message.content)
                        )
                        if content_to_print.strip() or last_message.tool_calls:
                            print(f"\n{node_name}:")
                            if content_to_print.strip():
                                print(content_to_print)
                            if last_message.tool_calls:
                                tool_names = [
                                    tc["name"] for tc in last_message.tool_calls
                                ]
                                #logger.info(
                                #    f"Агент {node_name} вызвал инструменты: {tool_names}"
                                #)
                                print(
                                    f"...[Агент {node_name} использует инструмент(ы): {', '.join(tool_names)}]..."
                                )
                    elif isinstance(last_message, ToolMessage):
                        #logger.info(
                       #     f"Результат инструмента ({node_name}): {last_message.content[:100]}..."
                        #)
                        print(
                            f"...[Инструмент {last_message.name} ({node_name}) вернул результат]..."
                        )

        except Exception as e:
            logger.error(f"Ошибка во время выполнения графа: {e}", exc_info=True)
            print(
                f"\nСистемная Ошибка: Произошла ошибка при обработке вашего запроса. Пожалуйста, попробуйте еще раз или проверьте логи. "
                f"({type(e).__name__})"
            )

        print("-" * 30)

    logger.info(f"Цикл диалога для ID {conversation_id} завершен.")


async def main():
    monitoring_task = None
    agent_graph = None  # Инициализируем здесь

    try:
        # Init graph
        try:
            agent_graph = build_graph()
            print("Агентский граф собран.")
            if main_llm is None:
                raise ValueError("LLM (main_llm) не был успешно инициализирован.")
        except Exception as e:
            logger.critical(
                f"Критическая ошибка при инициализации графа: {e}", exc_info=True
            )
            return

        if main_llm:
            #logger.info("Запуск асинхронного фонового мониторинга...")
            monitoring_task = asyncio.create_task(run_monitoring_loop(main_llm))
            print("Задача фонового мониторинга создана.")
        else:
            logger.warning("main_llm не инициализирован, мониторинг не будет запущен.")

        await run_conversation(agent_graph)

    except KeyboardInterrupt:
        print()
        # logger.warning("Получен KeyboardInterrupt в main. Завершение работы...")
    finally:
        if monitoring_task and not monitoring_task.done():
            # logger.info("Отмена задачи мониторинга...")
            monitoring_task.cancel()
            try:
                await monitoring_task
            except asyncio.CancelledError:
                print()
                # logger.info("Задача мониторинга успешно отменена.")
            except Exception as e:
                logger.error(
                    f"Ошибка при ожидании отмены задачи мониторинга: {e}", exc_info=True
                )

        # logger.info("Основная функция main завершила работу.")


if __name__ == "__main__":
    # Запуск
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print()
        # logger.info("Программа прервана KeyboardInterrupt на верхнем уровне.")
    finally:
        print("\nПрограмма завершена.")
