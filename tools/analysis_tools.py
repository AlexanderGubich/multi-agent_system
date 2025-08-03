# mas_project/agents/analysis_tools.py:
from tools.db_tools import execute_sql_query
from tools.plotting_tool import create_and_save_plot

# Собираем инструменты, которые будут доступны Агенту Анализа Данных
analysis_tools = [execute_sql_query, create_and_save_plot]

print(f"Инструменты для Агента Анализа Данных загружены: {[t.name for t in analysis_tools]}")