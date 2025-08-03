# mas_project/tools/plotting_tool.py:

import logging
import os
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime
from langchain_core.tools import tool
from typing import Optional
from config import PLOTS_SAVE_DIR

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

# Устанавливаем стиль графиков
sns.set_theme(style="whitegrid")


@tool("create_and_save_plot")
def create_and_save_plot(
    data_dict: dict,
    plot_type: str,
    x_column: str,
    y_column: Optional[str] = None,
    title: Optional[str] = "Анализ данных",
    xlabel: Optional[str] = None,
    ylabel: Optional[str] = None,
    hue_column: Optional[str] = None,
) -> str:
    """
    Создает график на основе предоставленных данных (в виде словаря, который можно преобразовать в DataFrame)
    и сохраняет его в файл. Возвращает путь к сохраненному файлу или сообщение об ошибке.

    Args:
        data_dict (dict): Данные для графика в формате {'col1': [val1, val2,...], 'col2': [val1, val2,...]}.
                           Должен быть легко преобразуем в Pandas DataFrame.
        plot_type (str): Тип графика. Поддерживаемые: 'line', 'bar', 'hist', 'scatter', 'pie'.
        x_column (str): Название колонки для оси X (или для значений гистограммы/круговой диаграммы).
        y_column (Optional[str]): Название колонки для оси Y (для 'line', 'bar', 'scatter'). Не используется для 'hist', 'pie'.
        title (Optional[str]): Заголовок графика.
        xlabel (Optional[str]): Метка оси X. Если None, используется x_column.
        ylabel (Optional[str]): Метка оси Y. Если None, используется y_column.
        hue_column (Optional[str]): Колонка для группировки и раскраски (для 'bar', 'scatter', 'line').

    Returns:
        str: Сообщение об успехе с путем к файлу или сообщение об ошибке.
    """
    logging.info(
        f"Запрос на создание графика: тип={plot_type}, x={x_column}, y={y_column}, hue={hue_column}"
    )

    try:
        # Преобразуем словарь в DataFrame
        df = pd.DataFrame(data_dict)
        if df.empty:
            return (
                "Ошибка: Предоставлены пустые данные для построения графика."
            )

        # Проверка наличия необходимых колонок
        required_cols = [x_column]
        if y_column and plot_type not in ["hist", "pie"]:
            required_cols.append(y_column)
        if hue_column:
            required_cols.append(hue_column)

        missing_cols = [col for col in required_cols if col not in df.columns]
        if missing_cols:
            return f"Ошибка: Отсутствуют необходимые колонки в данных: {', '.join(missing_cols)}"

        plt.figure(figsize=(10, 6))  # Задаем размер фигуры

        # Выбираем и строим график
        if plot_type == "line":
            if not y_column:
                return f"Ошибка: Для графика типа 'line' нужна колонка 'y_column'."
            sns.lineplot(data=df, x=x_column, y=y_column, hue=hue_column)
        elif plot_type == "bar":
            if not y_column:
                return (
                    f"Ошибка: Для графика типа 'bar' нужна колонка 'y_column'."
                )
            # Используем dodge=False если нет hue, чтобы бары не смещались
            sns.barplot(
                data=df,
                x=x_column,
                y=y_column,
                hue=hue_column,
                dodge=(hue_column is not None),
            )
        elif plot_type == "hist":
            sns.histplot(
                data=df, x=x_column, kde=True, hue=hue_column
            )  # Добавим оценку плотности
        elif plot_type == "scatter":
            if not y_column:
                return f"Ошибка: Для графика типа 'scatter' нужна колонка 'y_column'."
            sns.scatterplot(data=df, x=x_column, y=y_column, hue=hue_column)
        elif plot_type == "pie":
            # Для круговой диаграммы нужны агрегированные данные или одна колонка с категориями
            # Если y_column не задан, считаем частоты по x_column
            if y_column:
                # Если y_column задан, предполагаем, что это значения для секторов, а x_column - метки
                if x_column not in df.columns or y_column not in df.columns:
                    return f"Ошибка: Для 'pie' с 'y_column' нужны колонки '{x_column}' (метки) и '{y_column}' (значения)."
                # Убедимся, что y_column числовой
                if not pd.api.types.is_numeric_dtype(df[y_column]):
                    return f"Ошибка: Для 'pie' колонка значений '{y_column}' должна быть числовой."
                # Ограничим количество секторов для читаемости
                pie_data = df.set_index(x_column)[y_column].sort_values(
                    ascending=False
                )
                if len(pie_data) > 10:
                    pie_data = pie_data.head(9)  # Покажем топ-9 и "остальное"
                    pie_data["Другое"] = df[y_column].iloc[9:].sum()

                plt.pie(
                    pie_data,
                    labels=pie_data.index,
                    autopct="%1.1f%%",
                    startangle=90,
                )

            else:  # Считаем частоты по x_column
                if x_column not in df.columns:
                    return f"Ошибка: Для 'pie' без 'y_column' нужна колонка '{x_column}' (категории)."
                counts = df[x_column].value_counts()
                # Ограничим количество секторов
                if len(counts) > 10:
                    counts = counts.head(9)
                    counts["Другое"] = (
                        df[x_column].value_counts().iloc[9:].sum()
                    )
                plt.pie(
                    counts,
                    labels=counts.index,
                    autopct="%1.1f%%",
                    startangle=90,
                )

            # Для pie не нужны метки осей, но нужен заголовок
            plt.ylabel(
                ""
            )  # Убираем метку Y, которую matplotlib может добавить

        else:
            return f"Ошибка: Неподдерживаемый тип графика '{plot_type}'. Доступные: 'line', 'bar', 'hist', 'scatter', 'pie'."

        # Настройка внешнего вида
        plt.title(title)
        plt.xlabel(xlabel if xlabel else x_column)
        if plot_type not in ["pie"]:  # Для pie не нужна метка Y
            plt.ylabel(
                ylabel
                if ylabel
                else (
                    y_column
                    if y_column
                    else ("Частота" if plot_type == "hist" else "")
                )
            )

        plt.xticks(
            rotation=45, ha="right"
        )  # Поворачиваем метки на оси X для лучшей читаемости
        plt.tight_layout()  # Автоматически подгоняет размеры

        # Создание имени файла и сохранение
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{plot_type}_{x_column}{'_' + y_column if y_column else ''}_{timestamp}.png"
        filepath = os.path.join(PLOTS_SAVE_DIR, filename)

        plt.savefig(filepath)
        plt.close()  # Закрываем фигуру, чтобы освободить память

        logging.info(f"График '{title}' успешно сохранен в файл: {filepath}")
        return f"График '{title}' успешно создан и сохранен в {filepath}"

    except pd.errors.EmptyDataError:
        return "Ошибка: Предоставленные данные для графика пусты."
    except KeyError as e:
        return f"Ошибка: Колонка {e} не найдена в предоставленных данных."
    except Exception as e:
        logging.error(
            f"Ошибка при создании или сохранении графика: {e}", exc_info=True
        )
        # Закрываем фигуру matplotlib в случае ошибки, если она была создана
        plt.close()
        return f"Произошла внутренняя ошибка при создании графика: {e}"


# Список инструментов
plotting_tools = [create_and_save_plot]

# Пример использования (для локального тестирования)
if __name__ == "__main__":
    print("--- Тестирование Инструмента Визуализации ---")

    # 1. Тестовые данные
    test_data = {
        "day": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "page_views": [120, 150, 160, 130, 180, 220, 210],
        "registrations": [5, 8, 6, 7, 10, 15, 12],
        "source": [
            "google",
            "yandex",
            "google",
            "vk",
            "google",
            "yandex",
            "vk",
        ]
        * 1,  # Умножаем на 1 для примера
    }
    test_df = pd.DataFrame(test_data)
    test_data_dict = test_df.to_dict(
        orient="list"
    )  # Преобразуем в словарь как ожидает инструмент

    # 2. Линейный график
    print("\nТест Line Plot:")
    result = create_and_save_plot(
        test_data_dict, "line", "day", "page_views", title="Просмотры по дням"
    )
    print(result)

    # 3. Столбчатая диаграмма
    print("\nТест Bar Plot:")
    result = create_and_save_plot(
        test_data_dict,
        "bar",
        "day",
        "registrations",
        title="Регистрации по дням",
        hue_column="source",
    )
    print(result)

    # 4. Гистограмма (нужны числовые данные)
    print("\nТест Histogram:")
    hist_data = {
        "values": [10, 15, 12, 18, 25, 22, 19, 14, 16, 28, 30, 29, 11, 13]
    }
    result = create_and_save_plot(
        hist_data, "hist", "values", title="Распределение значений"
    )
    print(result)

    # 5. Круговая диаграмма (по источнику)
    print("\nТест Pie Plot (по категориям):")
    pie_cat_data = {
        "source": [
            "google",
            "yandex",
            "google",
            "vk",
            "google",
            "yandex",
            "vk",
            "direct",
            "direct",
            "google",
        ]
    }
    result = create_and_save_plot(
        pie_cat_data, "pie", x_column="source", title="Доли источников трафика"
    )
    print(result)

    # 6. Круговая диаграмма (по значениям)
    print("\nТест Pie Plot (по значениям):")
    pie_val_data = {
        "category": ["A", "B", "C", "D"],
        "value": [100, 250, 80, 120],
    }
    result = create_and_save_plot(
        pie_val_data,
        "pie",
        x_column="category",
        y_column="value",
        title="Доли по значениям",
    )
    print(result)

    # 7. Ошибка - неверный тип
    print("\nТест Ошибки (неверный тип):")
    result = create_and_save_plot(
        test_data_dict, "invalid_type", "day", "page_views"
    )
    print(result)

    # 8. Ошибка - нет данных
    print("\nТест Ошибки (пустые данные):")
    result = create_and_save_plot({}, "line", "x", "y")
    print(result)

    # 9. Ошибка - отсутствует колонка
    print("\nТест Ошибки (отсутствует колонка):")
    result = create_and_save_plot(
        test_data_dict, "line", "day", "non_existent_column"
    )
    print(result)


    print("\n--- Тестирование Завершено ---")
    print(f"Проверьте папку '{PLOTS_SAVE_DIR}' на наличие созданных графиков.")
