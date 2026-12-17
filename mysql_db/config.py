from contextlib import contextmanager
import os
from pathlib import Path

from dotenv import load_dotenv
import pymysql


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


@contextmanager
def transaction():
    """为一次存储调用提供独立的连接和事务。"""
    password = os.getenv("MYSQL_PASSWORD")
    if not password:
        raise RuntimeError("请在仓库根目录 .env 中配置 MYSQL_PASSWORD")
    connection = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "emotion_app"),
        password=password,
        database=os.getenv("MYSQL_DB", "emotion_qa"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        read_timeout=15,
        write_timeout=15,
        autocommit=False,
    )
    try:
        with connection.cursor() as cursor:
            yield cursor
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
