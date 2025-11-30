import sqlite3
from passlib.hash import pbkdf2_sha256

conn = sqlite3.connect('mindpair.db')
conn.row_factory = sqlite3.Row

# First, remove all users except "sayed"
print("Removing all users except 'sayed'...")

# Get the user named "sayed" if exists
sayed_user = conn.execute("SELECT id FROM users WHERE name = 'sayed'").fetchone()

if sayed_user:
    print(f"Found user 'sayed' with ID: {sayed_user['id']}")

    # Delete all quiz results for users other than sayed
    conn.execute("DELETE FROM quiz_results WHERE user_id != ?", (sayed_user['id'],))

    # Delete all matches involving users other than sayed
    conn.execute("DELETE FROM matches WHERE user1_id != ? AND user2_id != ?", (sayed_user['id'], sayed_user['id']))

    # Delete all users except sayed
    conn.execute("DELETE FROM users WHERE id != ?", (sayed_user['id'],))

    print("Removed all users except 'sayed'")
else:
    print("User 'sayed' not found. Removing all users...")
    # If sayed doesn't exist, remove all users
    conn.execute("DELETE FROM quiz_results")
    conn.execute("DELETE FROM matches")
    conn.execute("DELETE FROM users")

conn.commit()

# List of 10 trainers to add
trainers = [
    {'name': 'Dr. Sarah Johnson', 'email': 'sarah.johnson@example.com', 'subjects': 'Mathematics,Physics', 'experience': '10 years', 'availability': 'Weekends'},
    {'name': 'Prof. Michael Chen', 'email': 'michael.chen@example.com', 'subjects': 'Computer Science,Programming', 'experience': '8 years', 'availability': 'Evenings'},
    {'name': 'Ms. Emily Rodriguez', 'email': 'emily.rodriguez@example.com', 'subjects': 'English Literature,Writing', 'experience': '6 years', 'availability': 'Weekdays'},
    {'name': 'Dr. David Kumar', 'email': 'david.kumar@example.com', 'subjects': 'Chemistry,Biology', 'experience': '12 years', 'availability': 'Mornings'},
    {'name': 'Prof. Lisa Wang', 'email': 'lisa.wang@example.com', 'subjects': 'History,Social Studies', 'experience': '9 years', 'availability': 'Afternoons'},
    {'name': 'Mr. James Wilson', 'email': 'james.wilson@example.com', 'subjects': 'Economics,Business', 'experience': '7 years', 'availability': 'Weekends'},
    {'name': 'Dr. Maria Garcia', 'email': 'maria.garcia@example.com', 'subjects': 'Psychology,Sociology', 'experience': '11 years', 'availability': 'Evenings'},
    {'name': 'Prof. Robert Taylor', 'email': 'robert.taylor@example.com', 'subjects': 'Engineering,Mechanics', 'experience': '15 years', 'availability': 'Weekdays'},
    {'name': 'Ms. Jennifer Lee', 'email': 'jennifer.lee@example.com', 'subjects': 'Art,Design', 'experience': '5 years', 'availability': 'Mornings'},
    {'name': 'Dr. Thomas Brown', 'email': 'thomas.brown@example.com', 'subjects': 'Statistics,Mathematics', 'experience': '13 years', 'availability': 'Afternoons'}
]

print("\nAdding 10 new trainers...")

# Add trainers to database
for trainer in trainers:
    password_hash = pbkdf2_sha256.hash('trainer123')
    try:
        conn.execute('''
            INSERT INTO users (name, email, password_hash, role, subjects, study_style, availability)
            VALUES (?, ?, ?, 'trainer', ?, ?, ?)
        ''', (
            trainer['name'],
            trainer['email'],
            password_hash,
            trainer['subjects'],
            trainer['experience'],
            trainer['availability']
        ))
        print(f'Added trainer: {trainer["name"]}')
    except sqlite3.IntegrityError as e:
        print(f'Error adding {trainer["name"]}: {e}')

conn.commit()

# Verify the changes
total_users = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()['count']
total_trainers = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'trainer'").fetchone()['count']
total_students = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'student'").fetchone()['count']
total_admins = conn.execute("SELECT COUNT(*) as count FROM users WHERE role = 'admin'").fetchone()['count']

print("\nDatabase summary:")
print(f"Total users: {total_users}")
print(f"Students: {total_students}")
print(f"Trainers: {total_trainers}")
print(f"Admins: {total_admins}")

# List all users
users_list = conn.execute("SELECT name, email, role FROM users ORDER BY role, name").fetchall()
print("\nAll users in database:")
for user in users_list:
    print(f"- {user['name']} ({user['email']}) - {user['role']}")

conn.close()
print("\nDatabase setup completed successfully!")
