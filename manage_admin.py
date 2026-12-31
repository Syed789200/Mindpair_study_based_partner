import os

from passlib.hash import pbkdf2_sha256

from db import DATABASE_URL, IS_POSTGRES, get_db_connection


def main():
	if not DATABASE_URL or not IS_POSTGRES:
		raise SystemExit("Set DATABASE_URL to the production PostgreSQL database.")

	email = os.getenv("ADMIN_EMAIL")
	password = os.getenv("ADMIN_PASSWORD")
	if not email or not password or len(password) < 16:
		raise SystemExit(
			"Set ADMIN_EMAIL and a unique ADMIN_PASSWORD of at least 16 characters."
		)

	conn = get_db_connection()
	try:
		admin = conn.execute(
			"SELECT id FROM users WHERE email = ? AND role = 'admin'", (email,)
		).fetchone()
		if not admin:
			raise SystemExit("No existing administrator matches ADMIN_EMAIL.")

		conn.execute(
			"UPDATE users SET password_hash = ? WHERE id = ?",
			(pbkdf2_sha256.hash(password), admin["id"]),
		)
		conn.commit()
	except Exception:
		conn.connection.rollback()
		raise
	finally:
		conn.close()

	print("Existing administrator password was rotated.")


if __name__ == "__main__":
	main()
