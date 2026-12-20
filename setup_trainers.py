import os
from passlib.hash import pbkdf2_sha256

from db import get_db_connection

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


def main():
    if os.getenv("ALLOW_TRAINER_SEEDING") != "1":
        raise SystemExit("Set ALLOW_TRAINER_SEEDING=1 to add the sample trainers.")
    password = os.getenv("TRAINER_SEED_PASSWORD")
    if not password or len(password) < 12:
        raise SystemExit("Set a unique TRAINER_SEED_PASSWORD of at least 12 characters.")

    conn = get_db_connection()
    added = 0
    try:
        for trainer in trainers:
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?", (trainer["email"],)
            ).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO users
                    (name, email, password_hash, role, subjects, study_style, availability)
                VALUES (?, ?, ?, 'trainer', ?, ?, ?)
                """,
                (
                    trainer["name"],
                    trainer["email"],
                    pbkdf2_sha256.hash(password),
                    trainer["subjects"],
                    trainer["experience"],
                    trainer["availability"],
                ),
            )
            added += 1
        conn.commit()
        totals = {
            role: conn.execute(
                "SELECT COUNT(*) AS count FROM users WHERE role = ?", (role,)
            ).fetchone()["count"]
            for role in ("student", "trainer", "admin")
        }
        total_users = conn.execute(
            "SELECT COUNT(*) AS count FROM users"
        ).fetchone()["count"]
    except Exception:
        conn.connection.rollback()
        raise
    finally:
        conn.close()

    print(f"Added {added} trainer accounts; no existing accounts were removed.")
    print(
        f"Users: {total_users} total, {totals['student']} students, "
        f"{totals['trainer']} trainers, {totals['admin']} admins."
    )


if __name__ == "__main__":
    main()
