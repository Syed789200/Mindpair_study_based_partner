import os

from db import get_db_connection


def main():
	email = os.getenv("ADMIN_EMAIL")
	if not email:
		raise SystemExit("Set ADMIN_EMAIL to check an administrator account.")

	conn = get_db_connection()
	try:
		admin = conn.execute(
			"SELECT id FROM users WHERE email = ? AND role = 'admin'", (email,)
		).fetchone()
	finally:
		conn.close()

	if admin:
		print("Admin account found.")
	else:
		raise SystemExit("No administrator account matches ADMIN_EMAIL.")


if __name__ == "__main__":
	main()
