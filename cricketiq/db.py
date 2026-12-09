import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv


def connect_db():
    project_directory = Path(__file__).resolve().parents[1]
    load_dotenv(project_directory / ".env")

    return mysql.connector.connect(
        host=os.environ.get("DB_HOST", "127, 0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"]
    )