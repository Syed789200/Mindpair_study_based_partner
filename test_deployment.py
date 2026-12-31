import os
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch


os.environ.pop("DATABASE_URL", None)
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ.setdefault("SECRET_KEY", "test-only-session-key")
_database_file = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_database_file.close()
os.environ["MINDPAIR_DB_PATH"] = _database_file.name

import app as mindpair
from db import get_db_connection
import manage_admin
from migrate_sqlite_to_postgres import verify_password_hashes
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
		mindpair.ensure_database_initialized()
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

	def test_vercel_requires_production_database(self):
		env = os.environ.copy()
		env.pop("DATABASE_URL", None)
		env.pop("RENDER", None)
		env["VERCEL"] = "1"
		env["SECRET_KEY"] = "test-only-session-key"
		result = subprocess.run(
			[
				sys.executable,
				"-c",
				"from db import get_db_connection; get_db_connection()",
			],
			cwd=os.path.dirname(__file__),
			env=env,
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertNotEqual(result.returncode, 0)
		self.assertIn("DATABASE_URL must be configured", result.stderr)

	def test_vercel_requires_production_secret_key(self):
		env = os.environ.copy()
		env.pop("DATABASE_URL", None)
		env.pop("RENDER", None)
		env.pop("SECRET_KEY", None)
		env["VERCEL"] = "1"
		env["PYTHONPATH"] = os.path.dirname(__file__)
		result = subprocess.run(
			[
				sys.executable,
				"-c",
				"import app; client = app.app.test_client(); "
				"health = client.get('/healthz'); homepage = client.get('/'); "
				"assert health.status_code == 503; "
				"assert health.json['checks']['secret_key'] == 'missing'; "
				"assert health.json['checks']['database_url'] == 'missing'; "
				"assert homepage.status_code == 503",
			],
			cwd=os.path.dirname(__file__),
			env=env,
			capture_output=True,
			text=True,
			check=False,
		)
		self.assertEqual(result.returncode, 0, result.stderr)

	def test_vercel_config_routes_flask_and_includes_frontend_files(self):
		config_path = os.path.join(os.path.dirname(__file__), "vercel.json")
		with open(config_path, encoding="utf-8") as config_file:
			config = json.load(config_file)

		self.assertEqual(config["builds"][0]["src"], "app.py")
		self.assertEqual(config["builds"][0]["use"], "@vercel/python")
		self.assertEqual(
			set(config["builds"][0]["config"]["includeFiles"]),
			{"templates/**", "static/**"},
		)
		self.assertEqual(config["routes"][0]["dest"], "app.py")

	def test_render_blueprint_uses_free_web_service_and_external_database(self):
		config_path = os.path.join(os.path.dirname(__file__), "render.yaml")
		with open(config_path, encoding="utf-8") as config_file:
			config = config_file.read()

		self.assertIn("plan: free", config)
		self.assertIn(
			"startCommand: gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120",
			config,
		)
		self.assertIn("healthCheckPath: /healthz", config)
		self.assertIn("key: SECRET_KEY\n        generateValue: true", config)
		self.assertIn("key: DATABASE_URL\n        sync: false", config)
		self.assertNotIn("\ndatabases:", config)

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
				if path == "/static/css/styles.css":
					self.assertIn("text/css", response.content_type)
					self.assertTrue(response.get_data())
				response.close()

	def test_health_endpoint_checks_database_and_configuration(self):
		response = self.client.get("/healthz")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(
			response.get_json(),
			{
				"status": "ok",
				"checks": {
					"secret_key": "configured",
					"database_url": "missing",
					"database": "connected",
				},
			},
		)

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

		response = self.client.post(
			"/select",
			data={
				"course": "Biology",
				"semester": "2",
				"subjects": "Biology,Chemistry",
				"daily_time": "90",
				"duration_type": "months",
			},
		)
		self.assertEqual(response.status_code, 302)
		conn = get_db_connection()
		profile = conn.execute(
			"SELECT course, semester, subjects, preferred_daily_time_minutes "
			"FROM users WHERE email = ?",
			("student@example.test",),
		).fetchone()
		conn.close()
		self.assertEqual(profile["course"], "Biology")
		self.assertEqual(profile["semester"], "2")
		self.assertEqual(profile["subjects"], "Biology,Chemistry")
		self.assertEqual(profile["preferred_daily_time_minutes"], 90)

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

	def test_admin_password_rotation_updates_existing_admin_only(self):
		class FakeConnection:
			def __init__(self):
				self.connection = self
				self.updated_hash = None
				self.committed = False
				self.closed = False

			def execute(self, query, parameters=()):
				if query.startswith("SELECT id FROM users"):
					return self
				if query.startswith("UPDATE users SET password_hash"):
					self.updated_hash = parameters[0]
				return self

			def fetchone(self):
				return {"id": 42}

			def commit(self):
				self.committed = True

			def close(self):
				self.closed = True

			def rollback(self):
				raise AssertionError("Unexpected rollback")

		password = "test-only-admin-password-2026"
		connection = FakeConnection()
		output = StringIO()
		with (
			patch.dict(
				os.environ,
				{"ADMIN_EMAIL": "admin@example.test", "ADMIN_PASSWORD": password},
			),
			patch.object(manage_admin, "DATABASE_URL", "postgresql://test"),
			patch.object(manage_admin, "IS_POSTGRES", True),
			patch.object(manage_admin, "get_db_connection", return_value=connection),
			redirect_stdout(output),
		):
			manage_admin.main()

		self.assertTrue(pbkdf2_sha256.verify(password, connection.updated_hash))
		self.assertTrue(connection.committed)
		self.assertTrue(connection.closed)
		self.assertNotIn(password, output.getvalue())

	def test_admin_password_rotation_requires_explicit_postgres_target(self):
		with (
			patch.dict(os.environ, {}, clear=True),
			patch.object(manage_admin, "DATABASE_URL", None),
			patch.object(manage_admin, "IS_POSTGRES", False),
			patch.object(manage_admin, "get_db_connection") as connect,
		):
			with self.assertRaisesRegex(SystemExit, "production PostgreSQL"):
				manage_admin.main()
		connect.assert_not_called()

	def test_admin_password_rotation_does_not_create_missing_admin(self):
		class EmptyConnection:
			connection = None

			def execute(self, query, parameters=()):
				return self

			def fetchone(self):
				return None

			def close(self):
				self.closed = True

		connection = EmptyConnection()
		with (
			patch.dict(
				os.environ,
				{
					"ADMIN_EMAIL": "missing@example.test",
					"ADMIN_PASSWORD": "test-only-admin-password-2026",
				},
			),
			patch.object(manage_admin, "DATABASE_URL", "postgresql://test"),
			patch.object(manage_admin, "IS_POSTGRES", True),
			patch.object(manage_admin, "get_db_connection", return_value=connection),
		):
			with self.assertRaisesRegex(SystemExit, "No existing administrator"):
				manage_admin.main()
		self.assertTrue(connection.closed)

	def test_migration_verifies_password_hashes_without_displaying_them(self):
		password_hash = pbkdf2_sha256.hash("test-only-user-password")

		class FakeTarget:
			def execute(self, query, parameters):
				self.user_id = parameters[0]
				return self

			def fetchone(self):
				return {"password_hash": password_hash}

		verify_password_hashes(
			[{"id": 7, "password_hash": password_hash}], FakeTarget()
		)

		with self.assertRaisesRegex(RuntimeError, "user id 7"):
			verify_password_hashes(
				[{"id": 7, "password_hash": "different-hash"}], FakeTarget()
			)


if __name__ == "__main__":
	unittest.main()
