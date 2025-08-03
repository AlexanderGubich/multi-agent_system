# mas_project/data/populate_db.py:
import logging
from datetime import datetime, timedelta
from faker import Faker
from sqlalchemy import (
    create_engine,
    text,
    inspect,
    MetaData,
    Table,
    Column,
    Integer,
    String,
    DateTime,
    Float,
    ForeignKey,
)
from config import DATABASE_URL

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

fake = Faker("ru_RU")


def create_and_populate_database():
    """Создает таблицы и наполняет их тестовыми данными."""
    if not DATABASE_URL:
        logging.error("DATABASE_URL не установлен. Невозможно подключиться к БД.")
        return

    logging.info(f"Подключение к базе данных: {'...' + DATABASE_URL[-10:]}")
    try:
        engine = create_engine(DATABASE_URL)
        metadata = MetaData()

        # Определение таблиц
        users = Table(
            "users",
            metadata,
            Column("user_id", Integer, primary_key=True),
            Column("name", String(100)),
            Column("gender", String(10)),
            Column("registration_date", DateTime),
        )

        traffic = Table(
            "traffic",
            metadata,
            Column("source_id", Integer, primary_key=True),
            Column("source_name", String(50), nullable=False),
            Column("medium", String(50)),
        )

        metrics = Table(
            "metrics",
            metadata,
            Column("id", Integer, primary_key=True),
            Column("timestamp", DateTime, default=datetime.utcnow),
            Column("metric_name", String(50), nullable=False),
            Column("value", Float, nullable=False),
            Column("user_id", Integer, ForeignKey("users.user_id"), nullable=True),
            Column(
                "traffic_source_id",
                Integer,
                ForeignKey("traffic.source_id"),
                nullable=True,
            ),
        )

        with engine.connect() as connection:
            logging.info("Проверка и удаление существующих таблиц (если они есть)...")
            inspector = inspect(engine)
            # Удаляем в обратном порядке из-за внешних ключей
            if inspector.has_table("metrics"):
                logging.info("Удаление таблицы 'metrics'...")
                metrics.drop(engine)
            if inspector.has_table("users"):
                logging.info("Удаление таблицы 'users'...")
                users.drop(engine)
            if inspector.has_table("traffic"):
                logging.info("Удаление таблицы 'traffic'...")
                traffic.drop(engine)

            logging.info("Создание новых таблиц...")
            metadata.create_all(engine)
            logging.info("Таблицы успешно созданы.")

            logging.info("Наполнение таблицы 'users'...")
            user_data = []
            genders = ["male", "female"]
            for i in range(1, 51):  # Создадим 50 пользователей
                user_data.append(
                    {
                        "user_id": i,
                        "name": fake.name(),
                        "gender": fake.random_element(elements=genders),
                        "registration_date": fake.date_time_between(
                            start_date="-2y", end_date="now"
                        ),
                    }
                )
            connection.execute(users.insert(), user_data)
            connection.commit()  # Коммит после вставки пользователей

            logging.info("Наполнение таблицы 'traffic'...")
            traffic_data = [
                {"source_id": 1, "source_name": "google", "medium": "organic"},
                {"source_id": 2, "source_name": "yandex", "medium": "organic"},
                {"source_id": 3, "source_name": "google_ads", "medium": "cpc"},
                {"source_id": 4, "source_name": "vk", "medium": "social"},
                {"source_id": 5, "source_name": "direct", "medium": "none"},
                {"source_id": 6, "source_name": "partner_site", "medium": "referral"},
            ]
            connection.execute(traffic.insert(), traffic_data)
            connection.commit()  # Коммит после вставки источников

            logging.info("Наполнение таблицы 'metrics' (генерация page_views)...")
            metric_data = []
            now = datetime.utcnow()
            user_ids = list(range(1, 51))
            traffic_ids = list(range(1, 7))
            for i in range(1000):  # Сгенерируем 1000 записей метрик
                ts = now - timedelta(
                    days=fake.random_int(min=0, max=60),
                    hours=fake.random_int(min=0, max=23),
                    minutes=fake.random_int(min=0, max=59),
                )
                # Генерируем page_views - обычно от 1 до 2000, иногда пики выше
                views = fake.random_int(min=1, max=2000)
                if (
                    fake.random_int(min=0, max=100) > 95
                ):  # 5% шанс аномально высокого значения
                    views = fake.random_int(min=2000, max=5000)

                metric_data.append(
                    {
                        "timestamp": ts,
                        "metric_name": "page_views",
                        "value": float(views),
                        "user_id": fake.random_element(elements=user_ids),
                        "traffic_source_id": fake.random_element(elements=traffic_ids),
                    }
                )

            # Используем батчи для вставки метрик для производительности
            batch_size = 100
            for i in range(0, len(metric_data), batch_size):
                batch = metric_data[i : i + batch_size]
                connection.execute(metrics.insert(), batch)
                logging.info(
                    f"Вставлено {len(batch)} записей метрик (всего {i + len(batch)})..."
                )
            connection.commit()  # Коммит после вставки метрик

            logging.info("База данных успешно создана и наполнена данными.")

            # Проверка: выведем количество строк в каждой таблице
            logging.info("Проверка количества строк:")
            for table_name in ["users", "traffic", "metrics"]:
                count = connection.execute(
                    text(f"SELECT COUNT(*) FROM {table_name}")
                ).scalar_one()
                logging.info(f"Таблица '{table_name}': {count} строк.")

    except Exception as e:
        logging.error(f"Ошибка при работе с базой данных: {e}", exc_info=True)
    finally:
        if "engine" in locals() and engine:
            engine.dispose()
            logging.info("Соединение с базой данных закрыто.")
create_and_populate_database()