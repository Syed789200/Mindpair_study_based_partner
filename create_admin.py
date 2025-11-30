import sqlite3
from passlib.hash import pbkdf2_sha256

# Connect to the database
conn = sqlite3.connect('mindpair.db')
conn.row_factory = sqlite3.Row

# Check if admin user already exists
existing_admin = conn.execute("SELECT id FROM users WHERE email = ? AND role = 'admin'", ('kiranc@gmail.com',)).fetchone()

if existing_admin:
    print("Admin user with email kiranc@gmail.com already exists.")
else:
    # Hash the password
    password_hash = pbkdf2_sha256.hash('kiru@123')

    # Insert the admin user
    conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        ('Admin', 'kiranc@gmail.com', password_hash, 'admin')
    )
    conn.commit()
    print("Admin user created successfully with email: kiranc@gmail.com")

conn.close()
