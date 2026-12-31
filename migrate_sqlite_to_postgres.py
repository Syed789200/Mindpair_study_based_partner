import argparse
import os
import secrets
import sqlite3
import sys

from passlib.hash import pbkdf2_sha256

TABLE_ORDER = (
	"users",
	"matches",
	"trainer_assignments",
	"quiz_questions",
	"quiz_answers",
	"quiz_results",
)


def verify_password_hashes(source_users, target):
	for user in source_users:
		migrated_user = target.execute(
			"SELECT password_hash FROM users WHERE id = ?", (user["id"],)
		).fetchone()
		if (
			not migrated_user
			or migrated_user["password_hash"] != user["password_hash"]
		):
			raise RuntimeError(
				f"Password hash verification failed for migrated user id {user['id']}."
			)


def migrate(source_path):
	if not os.getenv("DATABASE_URL"):
		raise RuntimeError("Export the destination PostgreSQL DATABASE_URL first.")
	if not os.path.isfile(source_path):
		raise FileNotFoundError(f"SQLite source database does not exist: {source_path}")

	os.environ["PYTHON_DOTENV_DISABLED"] = "1"
	from db import IS_POSTGRES, get_db_connection

	if not IS_POSTGRES:
		raise RuntimeError("DATABASE_URL did not configure a PostgreSQL connection.")

	from app import init_db

	init_db()
	source = sqlite3.connect(source_path)
	source.row_factory = sqlite3.Row
	target = get_db_connection()
	migrated = {}
	try:
		source_tables = {
			row["name"]
			for row in source.execute(
				"SELECT name FROM sqlite_master WHERE type = 'table'"
			)
		}
		if "users" not in source_tables:
			raise RuntimeError("The SQLite source does not contain a users table.")

		nonempty_tables = []
		for table in TABLE_ORDER:
			count = target.execute(f'SELECT COUNT(*) AS count FROM "{table}"').fetchone()["count"]
			if count:
				nonempty_tables.append(table)
		if nonempty_tables:
			raise RuntimeError(
				"Refusing to import into non-empty tables: "
				+ ", ".join(nonempty_tables)
				+ ". Back up PostgreSQL and use an empty database."
			)

		for table in TABLE_ORDER:
			if table not in source_tables:
				continue
			columns = [
				row["name"] for row in source.execute(f'PRAGMA table_info("{table}")')
			]
			rows = source.execute(f'SELECT * FROM "{table}"').fetchall()
			if not columns:
				continue
			migrated[table] = (columns, rows)

		source_users = migrated["users"][1]
		user_ids = {row["id"] for row in migrated["users"][1]}
		referenced_user_ids = set()
		for table, columns in (
			("matches", ("user1_id", "user2_id")),
			("trainer_assignments", ("student_id", "trainer_id")),
			("quiz_results", ("user_id",)),
		):
			for row in migrated.get(table, ([], []))[1]:
				referenced_user_ids.update(row[column] for column in columns)
		archived_user_ids = sorted(referenced_user_ids - user_ids)

		question_ids = {row["id"] for row in migrated.get("quiz_questions", ([], []))[1]}
		missing_question_ids = {
			row["question_id"] for row in migrated.get("quiz_answers", ([], []))[1]
		} - question_ids
		if missing_question_ids:
			raise RuntimeError(
				"Quiz answers reference missing question records; "
				"refusing to alter the quiz data."
			)

		for table in TABLE_ORDER:
			if table not in migrated:
				continue
			columns, rows = migrated[table]
			column_list = ", ".join(f'"{column}"' for column in columns)
			placeholders = ", ".join(["?"] * len(columns))
			for row in rows:
				target.execute(
					f'INSERT INTO "{table}" ({column_list}) VALUES ({placeholders})',
					tuple(row[column] for column in columns),
				)
			if table == "users":
				for user_id in archived_user_ids:
					target.execute(
						"""
						INSERT INTO users (id, name, email, password_hash, role)
						VALUES (?, ?, ?, ?, 'archived')
						""",
						(
							user_id,
							f"[Archived profile #{user_id}]",
							f"archived-user-{user_id}@migration.invalid",
							pbkdf2_sha256.hash(secrets.token_urlsafe(32)),
						),
					)
			actual_count = target.execute(
				f'SELECT COUNT(*) AS count FROM "{table}"'
			).fetchone()["count"]
			expected_count = len(rows) + (
				len(archived_user_ids) if table == "users" else 0
			)
			if actual_count != expected_count:
				raise RuntimeError(
					f"Row-count mismatch for {table}: "
					f"expected={expected_count}, destination={actual_count}"
				)
			migrated[table] = len(rows)

		verify_password_hashes(source_users, target)

		for table, count in migrated.items():
			if count:
				target.execute(
					"SELECT setval(pg_get_serial_sequence(?, 'id'), MAX(id), TRUE) "
					f"FROM {table}",
					(table,),
				)
		target.commit()
	except Exception:
		target.connection.rollback()
		raise
	finally:
		source.close()
		target.close()

	for table, count in migrated.items():
		print(f"{table}: {count} rows migrated")
	if "users" in migrated:
		print(f"{migrated['users']} user password hashes verified")
	if archived_user_ids:
		print(f"Archived placeholders created for {len(archived_user_ids)} missing referenced users.")
	print("SQLite data migration completed.")


def main():
	parser = argparse.ArgumentParser(
		description="Copy MindPair SQLite data into its configured PostgreSQL database."
	)
	parser.add_argument(
		"--source",
		default=os.path.join(os.path.dirname(__file__), "mindpair.db"),
		help="Path to the SQLite database to import.",
	)
	args = parser.parse_args()
	try:
		migrate(args.source)
	except Exception as exc:
		print(f"Migration failed: {exc}", file=sys.stderr)
		raise SystemExit(1) from exc


if __name__ == "__main__":
	main()
