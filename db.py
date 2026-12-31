import os
import sqlite3
from datetime import datetime


DATABASE_URL = os.getenv("DATABASE_URL")
IS_POSTGRES = bool(DATABASE_URL)
IS_PRODUCTION = bool(os.getenv("RENDER") or os.getenv("VERCEL"))

if IS_POSTGRES:
	import psycopg
	from psycopg.rows import dict_row

	IntegrityError = psycopg.IntegrityError
else:
	IntegrityError = sqlite3.IntegrityError


def postgres_row_factory(cursor):
	make_dict = dict_row(cursor)

	def make_row(values):
		row = make_dict(values)
		return {
			key: value.isoformat(sep=" ") if isinstance(value, datetime) else value
			for key, value in row.items()
		}

	return make_row


class DatabaseConnection:
	def __init__(self, connection):
		self.connection = connection

	def execute(self, query, parameters=()):
		if not IS_POSTGRES:
			return self.connection.execute(query, parameters)

		query = query.replace("INSERT OR REPLACE INTO", "INSERT INTO")
		query = query.replace(
			"datetime('now', '-7 days')",
			"(CURRENT_TIMESTAMP - INTERVAL '7 days')",
		)
		query = query.replace(
			"datetime('now', '-30 days')",
			"(CURRENT_TIMESTAMP - INTERVAL '30 days')",
		)
		query = query.replace("?", "%s")
		return self.connection.execute(query, parameters)

	def commit(self):
		self.connection.commit()

	def close(self):
		self.connection.close()


def get_db_connection():
	if IS_PRODUCTION and not DATABASE_URL:
		raise RuntimeError("DATABASE_URL must be configured for production deployments.")

	if IS_POSTGRES:
		connection = psycopg.connect(
			DATABASE_URL,
			connect_timeout=10,
			row_factory=postgres_row_factory,
		)
	else:
		database_path = os.getenv(
			"MINDPAIR_DB_PATH",
			os.path.join(os.path.dirname(__file__), "mindpair.db"),
		)
		connection = sqlite3.connect(
			database_path, timeout=30, check_same_thread=False
		)
		connection.row_factory = sqlite3.Row
		connection.execute("PRAGMA journal_mode=WAL;")
		connection.execute("PRAGMA busy_timeout=30000;")
		connection.execute("PRAGMA synchronous=NORMAL;")
	return DatabaseConnection(connection)
