import sqlite3
from passlib.hash import pbkdf2_sha256

conn = sqlite3.connect('mindpair.db')
conn.row_factory = sqlite3.Row

# Check if admin exists
admin = conn.execute("SELECT * FROM users WHERE email = ? AND role = 'admin'", ('kiranc@gmail.com',)).fetchone()

if admin:
    print("✅ Admin user found:")
    print(f"   Name: {admin['name']}")
    print(f"   Email: {admin['email']}")
    print(f"   Role: {admin['role']}")

    # Test password verification
    test_password = 'kiru@123'
    if pbkdf2_sha256.verify(test_password, admin['password_hash']):
        print("✅ Password verification successful")
        print("\n🔐 Admin Login Credentials:")
        print("   Email: kiranc@gmail.com")
        print("   Password: kiru@123")
    else:
        print("❌ Password verification failed")
else:
    print("❌ Admin user not found")
    print("Creating admin user...")

    # Create admin if not exists
    password_hash = pbkdf2_sha256.hash('kiru@123')
    conn.execute(
        "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
        ('Admin', 'kiranc@gmail.com', password_hash, 'admin')
    )
    conn.commit()
    print("✅ Admin user created successfully")

conn.close()
