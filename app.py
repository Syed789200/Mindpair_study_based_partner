import os
import secrets
from threading import Lock
from flask import (
	Flask,
	abort,
	flash,
	jsonify,
	redirect,
	render_template,
	request,
	session,
	url_for,
)
from dotenv import load_dotenv
from passlib.hash import pbkdf2_sha256

IS_PRODUCTION = bool(os.getenv("RENDER") or os.getenv("VERCEL"))
if not IS_PRODUCTION:
	load_dotenv()

secret_key = os.getenv("SECRET_KEY")
from db import DATABASE_URL, get_db_connection, IntegrityError, IS_POSTGRES

app = Flask(__name__)
app.secret_key = secret_key or secrets.token_hex(32)
app.config.update(
	SESSION_COOKIE_HTTPONLY=True,
	SESSION_COOKIE_SAMESITE="Lax",
	SESSION_COOKIE_SECURE=IS_PRODUCTION,
)

_database_initialized = False
_database_initialization_lock = Lock()

def init_db():
	conn = get_db_connection()
	try:
		initialize_database_schema(conn)
	finally:
		conn.close()

def initialize_database_schema(conn):
	if IS_POSTGRES:
		conn.execute("SELECT pg_advisory_xact_lock(734829105)")
	id_column = (
		"BIGSERIAL PRIMARY KEY"
		if IS_POSTGRES
		else "INTEGER PRIMARY KEY AUTOINCREMENT"
	)
	foreign_key_type = "BIGINT" if IS_POSTGRES else "INTEGER"
	conn.execute("""
		CREATE TABLE IF NOT EXISTS schema_migrations (
			version INTEGER PRIMARY KEY,
			applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
		)
	""")
	# Base tables
	conn.execute('''
		CREATE TABLE IF NOT EXISTS users (
			id {id_column},
			name TEXT NOT NULL,
			email TEXT UNIQUE NOT NULL,
			password_hash TEXT NOT NULL,
			role TEXT DEFAULT 'student',
			age INTEGER,
			course TEXT,
			semester TEXT,
			subjects TEXT,
			study_style TEXT,
			availability TEXT,
			preferred_daily_time_minutes INTEGER,
			duration_type TEXT,
			personality_score INTEGER DEFAULT 0,
			mbti_type TEXT,
			created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
		)
	'''.format(id_column=id_column))
	conn.execute('''
		CREATE TABLE IF NOT EXISTS matches (
			id {id_column},
			user1_id {foreign_key_type} NOT NULL,
			user2_id {foreign_key_type} NOT NULL,
			compatibility INTEGER NOT NULL,
			reason TEXT,
			created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
			FOREIGN KEY (user1_id) REFERENCES users(id),
			FOREIGN KEY (user2_id) REFERENCES users(id),
			UNIQUE(user1_id, user2_id)
		)
	'''.format(id_column=id_column, foreign_key_type=foreign_key_type))

	# Trainer-student assignments table
	conn.execute('''
		CREATE TABLE IF NOT EXISTS trainer_assignments (
			id {id_column},
			student_id {foreign_key_type} NOT NULL,
			trainer_id {foreign_key_type} NOT NULL,
			assigned_by TEXT DEFAULT 'student', -- 'student' or 'admin'
			assignment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
			status TEXT DEFAULT 'active', -- 'active', 'inactive'
			notes TEXT,
			FOREIGN KEY (student_id) REFERENCES users(id),
			FOREIGN KEY (trainer_id) REFERENCES users(id),
			UNIQUE(student_id, trainer_id)
		)
	'''.format(id_column=id_column, foreign_key_type=foreign_key_type))

	# Quiz system tables
	conn.execute('''
		CREATE TABLE IF NOT EXISTS quiz_questions (
			id {id_column},
			question_text TEXT NOT NULL,
			category TEXT NOT NULL,
			dimension TEXT NOT NULL,
			question_order INTEGER DEFAULT 0,
			created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
		)
	'''.format(id_column=id_column))

	conn.execute('''
		CREATE TABLE IF NOT EXISTS quiz_answers (
			id {id_column},
			question_id {foreign_key_type} NOT NULL,
			answer_text TEXT NOT NULL,
			score_value INTEGER NOT NULL,
			dimension TEXT NOT NULL,
			created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
			FOREIGN KEY (question_id) REFERENCES quiz_questions(id)
		)
	'''.format(id_column=id_column, foreign_key_type=foreign_key_type))

	conn.execute('''
		CREATE TABLE IF NOT EXISTS quiz_results (
			id {id_column},
			user_id {foreign_key_type} NOT NULL,
			mbti_e_score INTEGER DEFAULT 0,
			mbti_i_score INTEGER DEFAULT 0,
			mbti_s_score INTEGER DEFAULT 0,
			mbti_n_score INTEGER DEFAULT 0,
			mbti_t_score INTEGER DEFAULT 0,
			mbti_f_score INTEGER DEFAULT 0,
			mbti_j_score INTEGER DEFAULT 0,
			mbti_p_score INTEGER DEFAULT 0,
			mbti_type TEXT,
			total_score INTEGER DEFAULT 0,
			created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
			FOREIGN KEY (user_id) REFERENCES users(id)
		)
	'''.format(id_column=id_column, foreign_key_type=foreign_key_type))

	if not conn.execute("SELECT version FROM schema_migrations WHERE version = 1").fetchone():
		conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (1,))

	# Version 2 adds profile fields used by matching to older user tables.
	if not conn.execute("SELECT version FROM schema_migrations WHERE version = 2").fetchone():
		if IS_POSTGRES:
			columns = {
				row["column_name"]
				for row in conn.execute(
					"SELECT column_name FROM information_schema.columns "
					"WHERE table_schema = current_schema() AND table_name = ?",
					("users",),
				).fetchall()
			}
		else:
			columns = {
				row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
			}
		legacy_user_columns = {
			"role": "TEXT DEFAULT 'student'",
			"age": "INTEGER",
			"course": "TEXT",
			"semester": "TEXT",
			"subjects": "TEXT",
			"study_style": "TEXT",
			"availability": "TEXT",
			"preferred_daily_time_minutes": "INTEGER",
			"duration_type": "TEXT",
			"personality_score": "INTEGER DEFAULT 0",
			"mbti_type": "TEXT",
		}
		for column, definition in legacy_user_columns.items():
			if column not in columns:
				conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
		conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (2,))
	conn.commit()

def ensure_database_initialized():
	global _database_initialized
	if _database_initialized:
		return
	with _database_initialization_lock:
		if not _database_initialized:
			init_db()
			_database_initialized = True

@app.before_request
def prepare_request():
	if request.endpoint == "health":
		return
	if IS_PRODUCTION and not secret_key:
		abort(503, description="SECRET_KEY must be configured for production deployments.")
	ensure_database_initialized()

@app.route('/healthz')
def health():
	checks = {
		"secret_key": "configured" if secret_key else "missing",
		"database_url": "configured" if DATABASE_URL else "missing",
		"database": "unchecked",
	}
	try:
		ensure_database_initialized()
		conn = get_db_connection()
		conn.execute("SELECT 1").fetchone()
		conn.close()
		checks["database"] = "connected"
	except Exception as exc:
		app.logger.exception("Health check failed")
		checks["database"] = "unavailable"
		checks["database_error"] = type(exc).__name__
		return jsonify(status="unhealthy", checks=checks), 503

	if IS_PRODUCTION and not secret_key:
		return jsonify(status="unhealthy", checks=checks), 503
	return jsonify(status="ok", checks=checks), 200

# Helpers

def calculate_quiz_scores(conn, answers):
	"""Calculate scores for each dimension based on quiz answers"""
	scores = {}

	for question_id, answer_id in answers.items():
		# Get the answer details
		answer = conn.execute(
			"SELECT score_value, dimension FROM quiz_answers WHERE id = ?",
			(answer_id,)
		).fetchone()

		if answer:
			dimension = answer['dimension']
			score_value = answer['score_value']

			# Add score to the appropriate dimension
			if dimension not in scores:
				scores[dimension] = 0
			scores[dimension] += score_value

	return scores

def determine_personality_type(scores):
	"""Determine MBTI type based on scores"""
	e_score = scores.get('extraversion', 0)
	i_score = scores.get('introversion', 0)
	s_score = scores.get('sensing', 0)
	n_score = scores.get('intuition', 0)
	t_score = scores.get('thinking', 0)
	f_score = scores.get('feeling', 0)
	j_score = scores.get('judging', 0)
	p_score = scores.get('perceiving', 0)

	# Determine each dimension
	e_i = 'E' if e_score >= i_score else 'I'
	s_n = 'S' if s_score >= n_score else 'N'
	t_f = 'T' if t_score >= f_score else 'F'
	j_p = 'J' if j_score >= p_score else 'P'

	return f"{e_i}{s_n}{t_f}{j_p}"

def get_current_user():
	email = session.get('user_email')
	if not email:
		return None
	conn = get_db_connection()
	user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
	conn.close()
	return user

# Routes
@app.route('/')
def index():
	return render_template('index.html', user=get_current_user())

@app.route('/register', methods=['GET', 'POST'])
def register():
	if request.method == 'POST':
		name = request.form.get('name')
		email = request.form.get('email')
		password = request.form.get('password')
		role = 'student'
		if not name or not email or not password:
			flash('Name, email, and password are required.', 'error')
			return render_template('register.html')
		if len(password) < 6:
			flash('Password must be at least 6 characters long.', 'error')
			return render_template('register.html')
		password_hash = pbkdf2_sha256.hash(password)
		try:
			conn = get_db_connection()
			conn.execute(
				"INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
				(name, email, password_hash, role),
			)
			conn.commit()
			conn.close()
			flash('Registration successful. You can log in now.', 'success')
			return redirect(url_for('login'))
		except IntegrityError:
			flash('Email address is already registered. Please use a different email or try logging in.', 'error')
		except Exception as exc:
			flash(f'Registration error: {exc}', 'error')
	return render_template('register.html')

@app.route('/trainer/register', methods=['GET', 'POST'])
def trainer_register():
	if request.method == 'POST':
		name = request.form.get('name')
		email = request.form.get('email')
		password = request.form.get('password')
		subjects = request.form.getlist('subjects')
		experience = request.form.get('experience')
		availability = request.form.get('availability')
		bio = request.form.get('bio', '')

		# Validation
		if not name or not email or not password:
			flash('All fields are required.', 'error')
			return render_template('trainer_register.html')

		if len(password) < 6:
			flash('Password must be at least 6 characters long.', 'error')
			return render_template('trainer_register.html')

		if not subjects:
			flash('Please select at least one subject.', 'error')
			return render_template('trainer_register.html')

		password_hash = pbkdf2_sha256.hash(password)
		subjects_str = ','.join(subjects) if subjects else ''

		try:
			conn = get_db_connection()
			conn.execute(
				"INSERT INTO users (name, email, password_hash, role, subjects, study_style, availability) VALUES (?, ?, ?, 'trainer', ?, ?, ?)",
				(name, email, password_hash, subjects_str, experience, availability),
			)
			conn.commit()
			conn.close()
			flash('Trainer registration successful! Please login to take the trainer quiz.', 'success')
			return redirect(url_for('trainer_login'))
		except IntegrityError as exc:
			if 'users.email' in str(exc) or 'users_email_key' in str(exc):
				flash('Email address is already registered. Please use a different email or try logging in.', 'error')
			else:
				flash(f'Registration error: {str(exc)}', 'error')
		except Exception as exc:
			flash(f'Registration error: {str(exc)}', 'error')
	return render_template('trainer_register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
	if request.method == 'POST':
		email = request.form.get('email')
		password = request.form.get('password')

		# Validation
		if not email or not password:
			flash('Email and password are required.', 'error')
			return render_template('login.html')

		try:
			conn = get_db_connection()
			user = conn.execute("SELECT * FROM users WHERE email=? AND role='student'", (email,)).fetchone()
			conn.close()

			if user and pbkdf2_sha256.verify(password, user['password_hash']):
				session['user_email'] = user['email']
				session['user_role'] = user['role']
				flash('Logged in successfully.', 'success')
				return redirect(url_for('dashboard'))
			else:
				flash('Invalid email or password.', 'error')
		except Exception as exc:
			flash(f'Login error: {str(exc)}', 'error')
	return render_template('login.html')

@app.route('/trainer/login', methods=['GET', 'POST'])
def trainer_login():
	if request.method == 'POST':
		email = request.form.get('email')
		password = request.form.get('password')
		conn = get_db_connection()
		user = conn.execute("SELECT * FROM users WHERE email=? AND role='trainer'", (email,)).fetchone()
		conn.close()
		if user and pbkdf2_sha256.verify(password, user['password_hash']):
			session['user_email'] = user['email']
			session['user_role'] = user['role']
			flash('Logged in successfully.', 'success')
			return redirect(url_for('dashboard'))
		flash('Invalid credentials.', 'error')
	return render_template('trainer_login.html')

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
	if request.method == 'POST':
		email = request.form.get('email')
		password = request.form.get('password')

		# Validation
		if not email or not password:
			flash('Email and password are required.', 'error')
			return render_template('admin_login.html')

		try:
			conn = get_db_connection()
			user = conn.execute("SELECT * FROM users WHERE email=? AND role='admin'", (email,)).fetchone()
			conn.close()

			if user and pbkdf2_sha256.verify(password, user['password_hash']):
				session['user_email'] = user['email']
				session['user_role'] = user['role']
				flash('Logged in successfully.', 'success')
				return redirect(url_for('admin'))
			else:
				flash('Invalid email or password.', 'error')
		except Exception as exc:
			flash(f'Login error: {str(exc)}', 'error')
	return render_template('admin_login.html')

@app.route('/logout')
def logout():
	session.clear()
	flash('Logged out.', 'success')
	return redirect(url_for('index'))

@app.route('/quiz', methods=['GET', 'POST'])
def quiz():
	user = get_current_user()
	if not user or user['role'] != 'student':
		flash('This quiz is for students only.', 'error')
		return redirect(url_for('login'))

	if request.method == 'POST':
		try:
			conn = get_db_connection()

			# Get all quiz answers from form
			answers = {}
			for key, value in request.form.items():
				if key.startswith('question_'):
					question_id = key.replace('question_', '')
					answers[int(question_id)] = int(value)

			# Calculate scores for each dimension
			scores = calculate_quiz_scores(conn, answers)

			# Determine MBTI type
			mbti_type = determine_personality_type(scores)

			# Calculate total score
			total_score = sum(scores.values())

			# Save quiz results
			conn.execute('''
				INSERT OR REPLACE INTO quiz_results
				(user_id, mbti_e_score, mbti_i_score, mbti_s_score, mbti_n_score,
				 mbti_t_score, mbti_f_score, mbti_j_score, mbti_p_score,
				 mbti_type, total_score)
				VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
			''', (
				user['id'],
				scores.get('extraversion', 0),
				scores.get('introversion', 0),
				scores.get('sensing', 0),
				scores.get('intuition', 0),
				scores.get('thinking', 0),
				scores.get('feeling', 0),
				scores.get('judging', 0),
				scores.get('perceiving', 0),
				mbti_type,
				total_score
			))

			# Update user's personality score and MBTI type
			conn.execute(
				"UPDATE users SET personality_score=?, mbti_type=? WHERE id=?",
				(total_score, mbti_type, user['id'])
			)

			conn.commit()
			conn.close()

			flash('Quiz completed successfully! View your detailed results.', 'success')
			return redirect(url_for('quiz_results', user_id=user['id']))

		except Exception as exc:
			flash(f'Quiz save error: {exc}', 'error')

	# GET request - show quiz questions
	conn = get_db_connection()
	questions = conn.execute('''
		SELECT q.id, q.question_text, q.category, q.dimension, q.question_order,
			   a.id as answer_id, a.answer_text, a.score_value, a.dimension as answer_dimension
		FROM quiz_questions q
		LEFT JOIN quiz_answers a ON q.id = a.question_id
		ORDER BY q.question_order, a.id
	''').fetchall()
	conn.close()

	# Group questions with their answers
	quiz_data = {}
	for row in questions:
		if row['id'] not in quiz_data:
			quiz_data[row['id']] = {
				'question_text': row['question_text'],
				'category': row['category'],
				'dimension': row['dimension'],
				'question_order': row['question_order'],
				'answers': []
			}
		if row['answer_id']:
			quiz_data[row['id']]['answers'].append({
				'id': row['answer_id'],
				'text': row['answer_text'],
				'score_value': row['score_value'],
				'dimension': row['answer_dimension']
			})

	return render_template('quiz.html', quiz_data=quiz_data, user=user)

@app.route('/trainer/quiz', methods=['GET', 'POST'])
def trainer_quiz():
	user = get_current_user()
	if not user or user['role'] != 'trainer':
		flash('This quiz is for trainers only.', 'error')
		return redirect(url_for('trainer_login'))

	if request.method == 'POST':
		selected_subjects = request.form.getlist('subjects')
		if not selected_subjects:
			flash('Please select at least one subject to teach.', 'error')
			return redirect(url_for('trainer_quiz'))

		try:
			conn = get_db_connection()
			# Update trainer's subjects
			conn.execute(
				"UPDATE users SET subjects=? WHERE id=?",
				(','.join(selected_subjects), user['id'])
			)
			conn.commit()
			conn.close()

			flash('Subject selection completed! You can now access your trainer dashboard.', 'success')
			return redirect(url_for('dashboard'))

		except Exception as exc:
			flash(f'Save error: {exc}', 'error')

	# GET request - show subject selection
	return render_template('trainer_quiz.html', user=user)

@app.route('/select', methods=['GET', 'POST'])
def select():
	user = get_current_user()
	if request.method == 'POST':
		course = request.form.get('course')
		semester = request.form.get('semester')
		subjects = request.form.get('subjects')
		preferred_daily_time_minutes = int(request.form.get('daily_time', '60'))
		duration_type = request.form.get('duration_type')
		try:
			conn = get_db_connection()
			conn.execute(
				"UPDATE users SET course=?, semester=?, subjects=?, preferred_daily_time_minutes=?, duration_type=? WHERE email=?",
				(course, semester, subjects, preferred_daily_time_minutes, duration_type, user['email'] if user else request.form.get('email')),
			)
			conn.commit()
			conn.close()
			flash('Selection saved.', 'success')
			return redirect(url_for('dashboard'))
		except Exception as exc:
			flash(f'Save error: {exc}', 'error')
	return render_template('select.html', user=user)

@app.route('/quiz-results/<int:user_id>')
def quiz_results(user_id):
	"""Display detailed quiz results for a user"""
	conn = get_db_connection()

	# Get user info
	user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

	# Get latest quiz results
	quiz_result = conn.execute(
		"SELECT * FROM quiz_results WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
		(user_id,)
	).fetchone()

	conn.close()

	if not user or not quiz_result:
		flash('Quiz results not found.', 'error')
		return redirect(url_for('quiz'))

	return render_template('quiz_results.html', user=user, quiz_result=quiz_result)

@app.route('/results')
def results():
	email = request.args.get('email')
	user = None
	matches = []
	try:
		conn = get_db_connection()
		user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
		if user:
			matches = conn.execute(
				"""
				SELECT name, study_style, availability,
				(CASE WHEN study_style = ? THEN 40 ELSE 0 END) +
				(CASE WHEN availability = ? THEN 30 ELSE 0 END) +
				(100 - ABS(personality_score - ?)) AS compatibility
				FROM users WHERE email <> ? ORDER BY compatibility DESC LIMIT 10
				""",
				(user['study_style'], user['availability'], user['personality_score'], email),
			).fetchall()
		conn.close()
	except Exception as exc:
		flash(f'Results error: {exc}', 'error')
	return render_template('results.html', user=user, matches=matches)

@app.route('/dashboard')
def dashboard():
	user = get_current_user()
	if not user:
		flash('Please login to access dashboard.', 'error')
		return redirect(url_for('index'))

	# For trainers, get count of incoming match requests
	incoming_requests_count = 0
	if user['role'] == 'trainer':
		conn = get_db_connection()
		incoming_requests_count = conn.execute("""
			SELECT COUNT(*) as count
			FROM matches m
			JOIN users u ON m.user1_id = u.id
			WHERE m.user2_id = ? AND u.role = 'student'
		""", (user['id'],)).fetchone()['count']
		conn.close()

	return render_template('dashboard.html', user=user, incoming_requests_count=incoming_requests_count)

@app.route('/matching')
def matching():
	user = get_current_user()
	if not user:
		flash('Please login to access matching.', 'error')
		return redirect(url_for('login'))

	conn = get_db_connection()

	if user['role'] == 'student':
		# Students see available trainers
		available_trainers = conn.execute("""
			SELECT id, name, email, subjects, study_style, availability, personality_score
			FROM users
			WHERE role = 'trainer' AND subjects IS NOT NULL AND subjects != ''
			ORDER BY name
		""").fetchall()

		# Get incoming match requests for this student (trainers who requested to match with this student)
		incoming_requests = conn.execute("""
			SELECT u.id, u.name, u.email, u.course, u.semester, u.subjects, u.study_style, u.availability, u.personality_score,
				   m.compatibility, m.reason, m.created_at
			FROM matches m
			JOIN users u ON m.user1_id = u.id
			WHERE m.user2_id = ? AND u.role = 'trainer'
			ORDER BY m.created_at DESC
		""", (user['id'],)).fetchall()

		# Get existing matches for this student
		existing_matches = conn.execute("""
			SELECT u.name, u.email, u.subjects, m.compatibility, m.reason, m.created_at
			FROM matches m
			JOIN users u ON (m.user2_id = u.id AND m.user1_id = ?) OR (m.user1_id = u.id AND m.user2_id = ?)
			WHERE u.role = 'trainer'
		""", (user['id'], user['id'])).fetchall()

		conn.close()
		return render_template('matching.html', user=user, partners=available_trainers, incoming_requests=incoming_requests, existing_matches=existing_matches, partner_type='trainer')

	elif user['role'] == 'trainer':
		# Trainers see available students
		available_students = conn.execute("""
			SELECT id, name, email, course, semester, subjects, study_style, availability, personality_score
			FROM users
			WHERE role = 'student'
			ORDER BY name
		""").fetchall()

		# Get incoming match requests for this trainer (students who requested to match with this trainer)
		incoming_requests = conn.execute("""
			SELECT u.id, u.name, u.email, u.course, u.semester, u.subjects, u.study_style, u.availability, u.personality_score,
				   m.id as match_id, m.compatibility, m.reason, m.created_at
			FROM matches m
			JOIN users u ON m.user1_id = u.id
			WHERE m.user2_id = ? AND u.role = 'student'
			ORDER BY m.created_at DESC
		""", (user['id'],)).fetchall()

		# Get existing matches for this trainer
		existing_matches = conn.execute("""
			SELECT u.name, u.email, u.course, u.semester, m.compatibility, m.reason, m.created_at
			FROM matches m
			JOIN users u ON (m.user2_id = u.id AND m.user1_id = ?) OR (m.user1_id = u.id AND m.user2_id = ?)
			WHERE u.role = 'student'
		""", (user['id'], user['id'])).fetchall()

		conn.close()
		return render_template('matching.html', user=user, partners=available_students, incoming_requests=incoming_requests, existing_matches=existing_matches, partner_type='student')

	else:
		# Admin sees all potential matches
		conn.close()
		flash('Admin matching interface coming soon.', 'info')
		return redirect(url_for('dashboard'))

@app.route('/request-match/<int:partner_id>', methods=['POST'])
def request_match(partner_id):
	user = get_current_user()
	if not user:
		flash('Please login to request matches.', 'error')
		return redirect(url_for('login'))

	conn = get_db_connection()

	# Get partner info
	partner = conn.execute("SELECT * FROM users WHERE id = ?", (partner_id,)).fetchone()

	if not partner:
		conn.close()
		flash('Partner not found.', 'error')
		return redirect(url_for('matching'))

	# Check if match already exists
	existing_match = conn.execute("""
		SELECT id FROM matches
		WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
	""", (user['id'], partner_id, partner_id, user['id'])).fetchone()

	if existing_match:
		conn.close()
		flash('You are already matched with this partner.', 'info')
		return redirect(url_for('matching'))

	# Calculate compatibility (simple version)
	compatibility = 50  # Default compatibility
	reason = f"Match requested by {user['name']} ({user['role']})"

	if user['role'] == 'student' and partner['role'] == 'trainer':
		# Student-trainer matching logic
		if user['subjects'] and partner['subjects']:
			user_subjects = set(user['subjects'].split(','))
			trainer_subjects = set(partner['subjects'].split(','))
			subject_match = len(user_subjects.intersection(trainer_subjects))
			compatibility += subject_match * 10
			reason += f". Subject overlap: {subject_match} subjects"

		if user['study_style'] == partner['study_style']:
			compatibility += 20
			reason += ". Matching study styles"

		if user['availability'] == partner['availability']:
			compatibility += 15
			reason += ". Matching availability"

	elif user['role'] == 'trainer' and partner['role'] == 'student':
		# Trainer-student matching logic (similar)
		if user['subjects'] and partner['subjects']:
			trainer_subjects = set(user['subjects'].split(','))
			student_subjects = set(partner['subjects'].split(','))
			subject_match = len(trainer_subjects.intersection(student_subjects))
			compatibility += subject_match * 10
			reason += f". Subject expertise match: {subject_match} subjects"

		if user['study_style'] == partner['study_style']:
			compatibility += 20
			reason += ". Compatible teaching styles"

		if user['availability'] == partner['availability']:
			compatibility += 15
			reason += ". Matching availability"

	# Ensure compatibility doesn't exceed 100
	compatibility = min(compatibility, 100)

	# Create the match
	conn.execute("""
		INSERT INTO matches (user1_id, user2_id, compatibility, reason)
		VALUES (?, ?, ?, ?)
	""", (user['id'], partner_id, compatibility, reason))

	conn.commit()
	conn.close()

	flash(f'Match request sent to {partner["name"]}! Compatibility: {compatibility}%', 'success')
	return redirect(url_for('matching'))

@app.route('/accept-match/<int:match_id>', methods=['POST'])
def accept_match(match_id):
	user = get_current_user()
	if not user:
		flash('Please login to accept matches.', 'error')
		return redirect(url_for('login'))

	conn = get_db_connection()

	# Verify the match exists and user is the recipient
	match = conn.execute("""
		SELECT m.*, u1.name as requester_name, u2.name as recipient_name
		FROM matches m
		JOIN users u1 ON m.user1_id = u1.id
		JOIN users u2 ON m.user2_id = u2.id
		WHERE m.id = ? AND m.user2_id = ?
	""", (match_id, user['id'])).fetchone()

	if not match:
		conn.close()
		flash('Match request not found or access denied.', 'error')
		return redirect(url_for('matching'))

	# Update the match reason to indicate acceptance
	new_reason = f"{match['reason']} - Accepted by {user['name']} ({user['role']})"
	conn.execute("""
		UPDATE matches
		SET reason = ?
		WHERE id = ?
	""", (new_reason, match_id))

	conn.commit()
	conn.close()

	flash(f'Match request from {match["requester_name"]} has been accepted!', 'success')
	return redirect(url_for('matching'))

@app.route('/reject-match/<int:match_id>', methods=['POST'])
def reject_match(match_id):
	user = get_current_user()
	if not user:
		flash('Please login to reject matches.', 'error')
		return redirect(url_for('login'))

	conn = get_db_connection()

	# Verify the match exists and user is the recipient
	match = conn.execute("""
		SELECT m.*, u1.name as requester_name
		FROM matches m
		JOIN users u1 ON m.user1_id = u1.id
		WHERE m.id = ? AND m.user2_id = ?
	""", (match_id, user['id'])).fetchone()

	if not match:
		conn.close()
		flash('Match request not found or access denied.', 'error')
		return redirect(url_for('matching'))

	# Delete the match request
	conn.execute("DELETE FROM matches WHERE id = ?", (match_id,))

	conn.commit()
	conn.close()

	flash(f'Match request from {match["requester_name"]} has been rejected.', 'info')
	return redirect(url_for('matching'))

@app.route('/about')
def about():
	return render_template('about.html')

@app.route('/contact')
def contact():
	return render_template('contact.html')

@app.route('/students')
def students_page():
	return render_template('students.html')

@app.route('/users')
def users_page():
	# Basic directory of users
	conn = get_db_connection()
	rows = conn.execute(
		"SELECT id, name, email, course, semester FROM users "
		"WHERE role <> 'archived' ORDER BY created_at DESC"
	).fetchall()
	conn.close()
	return render_template('users.html', users=rows)

@app.route('/trainers')
def trainers_page():
	return render_template('trainers.html')

@app.route('/publishing')
def publishing_page():
	return render_template('publishing.html')

@app.route('/maintenance')
def maintenance():
	return render_template('maintenance.html')

@app.route('/admin')
def admin():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	# Get statistics
	total_users = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()['count']
	total_students = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'student'").fetchone()['count']
	total_admins = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'").fetchone()['count']
	total_quiz_results = conn.execute("SELECT COUNT(*) as count FROM quiz_results").fetchone()['count']
	total_matches = conn.execute("SELECT COUNT(*) as count FROM matches").fetchone()['count']

	# Recent users (last 7 days)
	recent_users = conn.execute("""
		SELECT id, name, email, role, course, semester, personality_score, created_at
		FROM users
		WHERE created_at >= datetime('now', '-7 days')
		ORDER BY created_at DESC
		LIMIT 10
	""").fetchall()

	conn.close()

	stats = {
		'total_users': total_users,
		'total_students': total_students,
		'total_admins': total_admins,
		'total_quiz_results': total_quiz_results,
		'total_matches': total_matches,
		'recent_users': len(recent_users)
	}

	return render_template('admin.html', user=user, stats=stats, recent_users=recent_users)

@app.route('/admin/users')
def admin_users():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	page = int(request.args.get('page', 1))
	per_page = 20
	offset = (page - 1) * per_page

	conn = get_db_connection()

	# Get total users count
	total_users = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()['count']
	total_pages = (total_users + per_page - 1) // per_page

	# Get users for current page
	users = conn.execute("""
		SELECT id, name, email, role, course, semester, study_style, availability, personality_score, created_at
		FROM users
		ORDER BY created_at DESC
		LIMIT ? OFFSET ?
	""", (per_page, offset)).fetchall()

	conn.close()

	return render_template('admin_users.html', user=user, users=users, page=page, total_pages=total_pages, total_users=total_users)

@app.route('/admin/users/edit/<int:user_id>', methods=['GET', 'POST'])
def admin_edit_user(user_id):
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()
	user_to_edit = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
	conn.close()

	if not user_to_edit:
		flash('User not found.', 'error')
		return redirect(url_for('admin_users'))

	if request.method == 'POST':
		# Get form data
		name = request.form.get('name')
		email = request.form.get('email')
		role = request.form.get('role')
		course = request.form.get('course')
		semester = request.form.get('semester')
		age = request.form.get('age')
		subjects = request.form.get('subjects')
		study_style = request.form.get('study_style')
		availability = request.form.get('availability')
		preferred_daily_time_minutes = request.form.get('preferred_daily_time_minutes')
		duration_type = request.form.get('duration_type')
		personality_score = request.form.get('personality_score')

		# Validation
		if not name or not email:
			flash('Name and email are required.', 'error')
			return redirect(url_for('admin_edit_user', user_id=user_id))

		# Prevent admin from demoting themselves
		if user_id == user['id'] and role != 'admin':
			flash('You cannot change your own admin role.', 'error')
			return redirect(url_for('admin_edit_user', user_id=user_id))

		try:
			conn = get_db_connection()

			# Check if email is already taken by another user
			existing_user = conn.execute("SELECT id FROM users WHERE email = ? AND id != ?", (email, user_id)).fetchone()
			if existing_user:
				flash('Email address is already in use by another user.', 'error')
				conn.close()
				return redirect(url_for('admin_edit_user', user_id=user_id))

			# Update user
			conn.execute('''
				UPDATE users SET
					name = ?, email = ?, role = ?, course = ?, semester = ?,
					age = ?, subjects = ?, study_style = ?, availability = ?,
					preferred_daily_time_minutes = ?, duration_type = ?, personality_score = ?
				WHERE id = ?
			''', (
				name, email, role, course or None, semester or None,
				int(age) if age else None, subjects or None, study_style or None, availability or None,
				int(preferred_daily_time_minutes) if preferred_daily_time_minutes else None,
				duration_type or None, int(personality_score) if personality_score else 0,
				user_id
			))

			conn.commit()
			conn.close()

			flash(f'User {name} has been updated successfully.', 'success')
			return redirect(url_for('admin_users'))

		except Exception as e:
			flash(f'Error updating user: {str(e)}', 'error')
			return redirect(url_for('admin_edit_user', user_id=user_id))

	return render_template('admin_edit_user.html', user_data=user_to_edit, user=user)

@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
def admin_delete_user(user_id):
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	# Prevent admin from deleting themselves
	if user_id == user['id']:
		flash('You cannot delete your own account.', 'error')
		return redirect(url_for('admin_users'))

	try:
		conn = get_db_connection()

		# Get user info for confirmation message
		user_to_delete = conn.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()

		if not user_to_delete:
			flash('User not found.', 'error')
			conn.close()
			return redirect(url_for('admin_users'))

		# Delete associated trainer assignments
		conn.execute("DELETE FROM trainer_assignments WHERE student_id = ? OR trainer_id = ?", (user_id, user_id))

		# Delete associated quiz results first (due to foreign key constraint)
		conn.execute("DELETE FROM quiz_results WHERE user_id = ?", (user_id,))

		# Delete associated matches
		conn.execute("DELETE FROM matches WHERE user1_id = ? OR user2_id = ?", (user_id, user_id))

		# Delete the user
		conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

		conn.commit()
		conn.close()

		flash(f'User {user_to_delete["name"]} ({user_to_delete["email"]}) has been deleted successfully.', 'success')

	except Exception as e:
		flash(f'Error deleting user: {str(e)}', 'error')

	return redirect(url_for('admin_users'))

@app.route('/admin/assign-trainer', methods=['GET', 'POST'])
def admin_assign_trainer():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	if request.method == 'POST':
		student_id = request.form.get('student_id')
		trainer_id = request.form.get('trainer_id')
		notes = request.form.get('notes', '')

		if not student_id or not trainer_id:
			flash('Please select both a student and a trainer.', 'error')
		else:
			try:
				# Check if assignment already exists
				existing = conn.execute("""
					SELECT id FROM trainer_assignments
					WHERE student_id = ? AND trainer_id = ? AND status = 'active'
				""", (student_id, trainer_id)).fetchone()

				if existing:
					flash('This student is already assigned to this trainer.', 'warning')
				else:
					# Create the assignment
					conn.execute("""
						INSERT INTO trainer_assignments (student_id, trainer_id, assigned_by, notes)
						VALUES (?, ?, 'admin', ?)
					""", (student_id, trainer_id, notes))

					conn.commit()
					flash('Trainer assigned successfully!', 'success')

			except Exception as e:
				flash(f'Error assigning trainer: {str(e)}', 'error')

	# Get all students and trainers for the form
	students = conn.execute("SELECT id, name, email FROM users WHERE role = 'student' ORDER BY name").fetchall()
	trainers = conn.execute("SELECT id, name, email, subjects FROM users WHERE role = 'trainer' ORDER BY name").fetchall()

	# Get current assignments
	assignments = conn.execute("""
		SELECT ta.id, ta.assignment_date, ta.notes, ta.assigned_by,
			   s.name as student_name, s.email as student_email,
			   t.name as trainer_name, t.email as trainer_email, t.subjects
		FROM trainer_assignments ta
		JOIN users s ON ta.student_id = s.id
		JOIN users t ON ta.trainer_id = t.id
		WHERE ta.status = 'active'
		ORDER BY ta.assignment_date DESC
	""").fetchall()

	conn.close()

	return render_template('admin_assign_trainer.html', students=students, trainers=trainers, assignments=assignments, user=user)

@app.route('/admin/remove-assignment/<int:assignment_id>', methods=['POST'])
def admin_remove_assignment(assignment_id):
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	try:
		conn = get_db_connection()
		conn.execute("UPDATE trainer_assignments SET status = 'inactive' WHERE id = ?", (assignment_id,))
		conn.commit()
		conn.close()
		flash('Trainer assignment removed successfully.', 'success')
	except Exception as e:
		flash(f'Error removing assignment: {str(e)}', 'error')

	return redirect(url_for('admin_assign_trainer'))

@app.route('/admin/quiz-results')
def admin_quiz_results():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	# Get all quiz results with user information
	quiz_results = conn.execute("""
		SELECT qr.*, u.name, u.email, u.role, u.course, u.semester
		FROM quiz_results qr
		JOIN users u ON qr.user_id = u.id
		ORDER BY qr.created_at DESC
	""").fetchall()

	# Get quiz statistics
	total_quiz_results = len(quiz_results)
	total_students = conn.execute(
		"SELECT COUNT(*) AS count FROM users WHERE role = 'student'"
	).fetchone()['count']
	avg_personality_score = 0
	if quiz_results:
		avg_personality_score = sum(result['total_score'] for result in quiz_results) / len(quiz_results)

	conn.close()

	stats = {'total_students': total_students}
	return render_template('admin_quiz_results.html', user=user, quiz_results=quiz_results,
						 total_quiz_results=total_quiz_results, avg_personality_score=round(avg_personality_score, 1),
						 stats=stats)

@app.route('/admin/matches')
def admin_matches():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	# Get all matches with user information
	matches = conn.execute("""
		SELECT m.*, u1.name as user1_name, u1.email as user1_email, u1.role as user1_role,
			   u2.name as user2_name, u2.email as user2_email, u2.role as user2_role
		FROM matches m
		JOIN users u1 ON m.user1_id = u1.id
		JOIN users u2 ON m.user2_id = u2.id
		ORDER BY m.created_at DESC
	""").fetchall()

	# Get match statistics
	total_matches = len(matches)
	compatibility_ranges = {'high': 0, 'medium': 0, 'low': 0}
	for match in matches:
		if match['compatibility'] >= 80:
			compatibility_ranges['high'] += 1
		elif match['compatibility'] >= 60:
			compatibility_ranges['medium'] += 1
		else:
			compatibility_ranges['low'] += 1

	conn.close()

	return render_template('admin_matches.html', user=user, matches=matches,
						 total_matches=total_matches, compatibility_ranges=compatibility_ranges)

@app.route('/admin/analytics')
def admin_analytics():
	user = get_current_user()
	if not user or user['role'] != 'admin':
		flash('Access denied. Admin privileges required.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	# Get comprehensive analytics data
	analytics = {}

	# User statistics
	analytics['total_users'] = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()['count']
	analytics['total_students'] = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'student'").fetchone()['count']
	analytics['total_trainers'] = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'trainer'").fetchone()['count']
	analytics['total_admins'] = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'").fetchone()['count']

	# Quiz statistics
	analytics['total_quiz_results'] = conn.execute("SELECT COUNT(*) as count FROM quiz_results").fetchone()['count']
	quiz_scores = conn.execute("SELECT total_score FROM quiz_results").fetchall()
	if quiz_scores:
		analytics['avg_quiz_score'] = round(sum(score['total_score'] for score in quiz_scores) / len(quiz_scores), 1)
		analytics['max_quiz_score'] = max(score['total_score'] for score in quiz_scores)
		analytics['min_quiz_score'] = min(score['total_score'] for score in quiz_scores)
	else:
		analytics['avg_quiz_score'] = 0
		analytics['max_quiz_score'] = 0
		analytics['min_quiz_score'] = 0

	# Match statistics
	analytics['total_matches'] = conn.execute("SELECT COUNT(*) as count FROM matches").fetchone()['count']
	match_compatibilities = conn.execute("SELECT compatibility FROM matches").fetchall()
	if match_compatibilities:
		analytics['avg_compatibility'] = round(sum(match['compatibility'] for match in match_compatibilities) / len(match_compatibilities), 1)
	else:
		analytics['avg_compatibility'] = 0

	# Trainer assignment statistics
	analytics['total_assignments'] = conn.execute("SELECT COUNT(*) as count FROM trainer_assignments").fetchone()['count']
	analytics['active_assignments'] = conn.execute("SELECT COUNT(*) as count FROM trainer_assignments WHERE status = 'active'").fetchone()['count']

	# Recent activity (last 30 days)
	thirty_days_ago = conn.execute(
		"SELECT datetime('now', '-30 days') AS thirty_days_ago"
	).fetchone()["thirty_days_ago"]
	analytics['recent_users'] = conn.execute("SELECT COUNT(*) as count FROM users WHERE created_at >= ?", (thirty_days_ago,)).fetchone()['count']
	analytics['recent_quiz_results'] = conn.execute("SELECT COUNT(*) as count FROM quiz_results WHERE created_at >= ?", (thirty_days_ago,)).fetchone()['count']
	analytics['recent_matches'] = conn.execute("SELECT COUNT(*) as count FROM matches WHERE created_at >= ?", (thirty_days_ago,)).fetchone()['count']

	# Popular subjects
	popular_subjects = conn.execute("""
		SELECT subjects, COUNT(*) as count
		FROM users
		WHERE subjects IS NOT NULL AND subjects != ''
		GROUP BY subjects
		ORDER BY count DESC
		LIMIT 10
	""").fetchall()
	analytics['popular_subjects'] = popular_subjects

	# Study style distribution
	study_styles = conn.execute("""
		SELECT study_style, COUNT(*) as count
		FROM users
		WHERE study_style IS NOT NULL AND study_style != ''
		GROUP BY study_style
		ORDER BY count DESC
	""").fetchall()
	analytics['study_styles'] = study_styles

	conn.close()

	return render_template('admin_analytics.html', user=user, analytics=analytics)

@app.route('/select-trainer/<int:trainer_id>', methods=['POST'])
def select_trainer(trainer_id):
	user = get_current_user()
	if not user or user['role'] != 'student':
		flash('Access denied. Only students can select trainers.', 'error')
		return redirect(url_for('dashboard'))

	conn = get_db_connection()

	# Check if trainer exists and is actually a trainer
	trainer = conn.execute("SELECT id, name, email FROM users WHERE id = ? AND role = 'trainer'", (trainer_id,)).fetchone()

	if not trainer:
		flash('Trainer not found.', 'error')
		conn.close()
		return redirect(url_for('matching'))

	# Check if student already has an active assignment with this trainer
	existing = conn.execute("""
		SELECT id FROM trainer_assignments
		WHERE student_id = ? AND trainer_id = ? AND status = 'active'
	""", (user['id'], trainer_id)).fetchone()

	if existing:
		flash(f'You are already assigned to {trainer["name"]}.', 'warning')
		conn.close()
		return redirect(url_for('matching'))

	# Check if student already has any active trainer assignments
	current_assignments = conn.execute("""
		SELECT COUNT(*) as count FROM trainer_assignments
		WHERE student_id = ? AND status = 'active'
	""", (user['id'],)).fetchone()

	if current_assignments['count'] > 0:
		flash('You already have an active trainer assignment. Please contact an admin to change assignments.', 'warning')
		conn.close()
		return redirect(url_for('matching'))

	# Create the assignment
	try:
		conn.execute("""
			INSERT INTO trainer_assignments (student_id, trainer_id, assigned_by, notes)
			VALUES (?, ?, 'student', 'Selected by student from matching page')
		""", (user['id'], trainer_id))

		conn.commit()
		flash(f'Successfully selected {trainer["name"]} as your trainer!', 'success')

	except Exception as e:
		flash(f'Error selecting trainer: {str(e)}', 'error')

	conn.close()
	return redirect(url_for('matching'))

if __name__ == '__main__':
	host = os.getenv("HOST", "0.0.0.0")
	port = int(os.getenv("PORT", "5000"))
	app.run(host=host, port=port, debug=os.getenv("FLASK_DEBUG") == "1", use_reloader=False, threaded=True)
