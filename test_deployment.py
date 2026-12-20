import os
import tempfile
import unittest


os.environ.pop("DATABASE_URL", None)
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ.setdefault("SECRET_KEY", "test-only-session-key")
_database_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_database_file.close()
os.environ["MINDPAIR_DB_PATH"] = _database_file.name

import app as mindpair
from db import get_db_connection
from passlib.hash import pbkdf2_sha256


class DeploymentSmokeTests(unittest.TestCase):
	@classmethod
	def tearDownClass(cls):
		for suffix in ("", "-wal", "-shm"):
			try:
				os.unlink(_database_file.name + suffix)
			except FileNotFoundError:
				pass

	def setUp(self):
		self.client = mindpair.app.test_client()
		conn = get_db_connection()
		for table in (
			"trainer_assignments",
			"quiz_results",
			"quiz_answers",
			"quiz_questions",
			"matches",
			"users",
		):
			conn.execute(f"DELETE FROM {table}")
		conn.commit()
		conn.close()

	def test_public_pages_and_static_asset(self):
		for path in (
			"/",
			"/login",
			"/register",
			"/trainer/login",
			"/trainer/register",
			"/admin/login",
			"/about",
			"/contact",
			"/select",
			"/results",
			"/students",
			"/trainers",
			"/publishing",
			"/maintenance",
			"/users",
			"/static/css/styles.css",
		):
			with self.subTest(path=path):
				response = self.client.get(path)
				self.assertEqual(response.status_code, 200)
				response.close()

	def test_register_login_and_matching_routes(self):
		response = self.client.post(
			"/register",
			data={
				"name": "Student One",
				"email": "student@example.test",
				"password": "test-password-123",
				"role": "admin",
			},
		)
		self.assertEqual(response.status_code, 302)
		conn = get_db_connection()
		student = conn.execute(
			"SELECT id, role FROM users WHERE email = ?", ("student@example.test",)
		).fetchone()
		self.assertEqual(student["role"], "student")
		conn.close()

		response = self.client.post(
			"/login",
			data={"email": "student@example.test", "password": "test-password-123"},
		)
		self.assertEqual(response.status_code, 302)
		self.assertEqual(self.client.get("/matching").status_code, 200)

		conn = get_db_connection()
		conn.execute(
			"""
			INSERT INTO users (name, email, password_hash, role, subjects)
			VALUES (?, ?, ?, 'trainer', ?)
			""",
			(
				"Trainer One",
				"trainer@example.test",
				pbkdf2_sha256.hash("test-password-456"),
				"Mathematics",
			),
		)
		trainer = conn.execute(
			"SELECT id FROM users WHERE email = ?", ("trainer@example.test",)
		).fetchone()
		conn.commit()
		conn.close()

		response = self.client.post(f"/request-match/{trainer['id']}")
		self.assertEqual(response.status_code, 302)
		conn = get_db_connection()
		match_count = conn.execute("SELECT COUNT(*) AS count FROM matches").fetchone()[
			"count"
		]
		conn.close()
		self.assertEqual(match_count, 1)

	def test_admin_pages_render(self):
		conn = get_db_connection()
		conn.execute(
			"INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
			(
				"Admin User",
				"admin@example.test",
				pbkdf2_sha256.hash("test-admin-password"),
				"admin",
			),
		)
		admin = conn.execute(
			"SELECT id FROM users WHERE email = ?", ("admin@example.test",)
		).fetchone()
		conn.commit()
		conn.close()

		with self.client.session_transaction() as state:
			state["user_email"] = "admin@example.test"
			state["user_role"] = "admin"

		for path in (
			"/dashboard",
			"/admin",
			"/admin/users",
			f"/admin/users/edit/{admin['id']}",
			"/admin/assign-trainer",
			"/admin/quiz-results",
			"/admin/matches",
			"/admin/analytics",
		):
			with self.subTest(path=path):
				response = self.client.get(path)
				self.assertEqual(response.status_code, 200)
				response.close()


if __name__ == "__main__":
	unittest.main()
