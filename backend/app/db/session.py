import os
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    dsn = os.environ["DATABASE_URL"].replace("+psycopg", "")
    return psycopg.connect(dsn, row_factory=dict_row)