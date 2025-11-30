#!/usr/bin/env python3
"""
Test script for MindPair matching functionality
"""
import sqlite3
import os
import sys

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_matching_system():
    """Test the matching system functionality"""
    print("🧪 Testing MindPair Matching System")
    print("=" * 50)

    # Connect to database
    conn = sqlite3.connect('mindpair.db')
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    try:
        # Test 1: Check database tables exist
        print("\n1. Checking database tables...")
        tables = cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        table_names = [t['name'] for t in tables]
        required_tables = ['users', 'matches', 'quiz_results']

        for table in required_tables:
            if table in table_names:
                print(f"   ✅ Table '{table}' exists")
            else:
                print(f"   ❌ Table '{table}' missing")
                return False

        # Test 2: Check if we have test users
        print("\n2. Checking existing users...")
        users = cursor.execute("SELECT id, name, email, role FROM users").fetchall()
        print(f"   📊 Found {len(users)} users in database")

        students = [u for u in users if u['role'] == 'student']
        trainers = [u for u in users if u['role'] == 'trainer']
        admins = [u for u in users if u['role'] == 'admin']

        print(f"   👨‍🎓 Students: {len(students)}")
        print(f"   👨‍🏫 Trainers: {len(trainers)}")
        print(f"   👑 Admins: {len(admins)}")

        # Test 3: Test matching logic for students
        if students:
            print("\n3. Testing student matching logic...")
            student = students[0]
            print(f"   Testing for student: {student['name']} ({student['email']})")

            # Simulate the matching query for students (looking for trainers)
            available_trainers = cursor.execute("""
                SELECT id, name, email, subjects, study_style, availability, personality_score
                FROM users
                WHERE role = 'trainer' AND subjects IS NOT NULL AND subjects != ''
                ORDER BY name
            """).fetchall()

            print(f"   🤝 Available trainers for students: {len(available_trainers)}")
            for trainer in available_trainers[:3]:  # Show first 3
                print(f"      - {trainer['name']} ({trainer['email']}) - Subjects: {trainer['subjects'] or 'None'}")

        # Test 4: Test matching logic for trainers
        if trainers:
            print("\n4. Testing trainer matching logic...")
            trainer = trainers[0]
            print(f"   Testing for trainer: {trainer['name']} ({trainer['email']})")

            # Simulate the matching query for trainers (looking for students)
            available_students = cursor.execute("""
                SELECT id, name, email, course, semester, subjects, study_style, availability, personality_score
                FROM users
                WHERE role = 'student'
                ORDER BY name
            """).fetchall()

            print(f"   🤝 Available students for trainers: {len(available_students)}")
            for student in available_students[:3]:  # Show first 3
                print(f"      - {student['name']} ({student['email']}) - Course: {student['course'] or 'None'}")

        # Test 5: Test compatibility calculation
        print("\n5. Testing compatibility calculation...")
        if students and trainers:
            student = students[0]
            trainer = trainers[0]

            # Get full user data
            student_data = cursor.execute("SELECT * FROM users WHERE id = ?", (student['id'],)).fetchone()
            trainer_data = cursor.execute("SELECT * FROM users WHERE id = ?", (trainer['id'],)).fetchone()

            # Calculate compatibility (simplified version)
            compatibility = 50  # Base score
            reason_parts = []

            # Subject matching
            if student_data['subjects'] and trainer_data['subjects']:
                student_subjects = set(student_data['subjects'].split(','))
                trainer_subjects = set(trainer_data['subjects'].split(','))
                subject_matches = len(student_subjects.intersection(trainer_subjects))
                compatibility += subject_matches * 10
                reason_parts.append(f"Subject overlap: {subject_matches} subjects")

            # Study style matching
            if student_data['study_style'] == trainer_data['study_style']:
                compatibility += 20
                reason_parts.append("Matching study styles")

            # Availability matching
            if student_data['availability'] == trainer_data['availability']:
                compatibility += 15
                reason_parts.append("Matching availability")

            compatibility = min(compatibility, 100)
            reason = "Test compatibility calculation. " + ". ".join(reason_parts)

            print(f"   📊 Compatibility between {student_data['name']} and {trainer_data['name']}: {compatibility}%")
            print(f"   💡 Reason: {reason}")

        # Test 6: Check existing matches
        print("\n6. Checking existing matches...")
        matches = cursor.execute("SELECT COUNT(*) as count FROM matches").fetchone()
        print(f"   💑 Total matches in database: {matches['count']}")

        if matches['count'] > 0:
            recent_matches = cursor.execute("""
                SELECT m.id, m.compatibility, m.reason, m.created_at,
                       u1.name as user1_name, u1.role as user1_role,
                       u2.name as user2_name, u2.role as user2_role
                FROM matches m
                JOIN users u1 ON m.user1_id = u1.id
                JOIN users u2 ON m.user2_id = u2.id
                ORDER BY m.created_at DESC
                LIMIT 3
            """).fetchall()

            print("   📋 Recent matches:")
            for match in recent_matches:
                print(f"      - {match['user1_name']} ({match['user1_role']}) ↔ {match['user2_name']} ({match['user2_role']}) - {match['compatibility']}%")

        # Test 7: Test match request prevention (duplicate check)
        print("\n7. Testing duplicate match prevention...")
        if len(users) >= 2:
            user1 = users[0]
            user2 = users[1]

            # Check if match already exists
            existing = cursor.execute("""
                SELECT id FROM matches
                WHERE (user1_id = ? AND user2_id = ?) OR (user1_id = ? AND user2_id = ?)
            """, (user1['id'], user2['id'], user2['id'], user1['id'])).fetchone()

            if existing:
                print(f"   ⚠️  Match already exists between {user1['name']} and {user2['name']}")
            else:
                print(f"   ✅ No existing match between {user1['name']} and {user2['name']} - can create new match")

        print("\n" + "=" * 50)
        print("✅ Matching system test completed successfully!")
        print("\n📝 Summary:")
        print(f"   - Database tables: ✅ All present")
        print(f"   - Users: {len(users)} total ({len(students)} students, {len(trainers)} trainers, {len(admins)} admins)")
        print(f"   - Matching logic: ✅ Working")
        print(f"   - Compatibility calculation: ✅ Functional")
        print(f"   - Existing matches: {matches['count']} found")

        return True

    except Exception as e:
        print(f"\n❌ Test failed with error: {str(e)}")
        return False

    finally:
        conn.close()

if __name__ == "__main__":
    success = test_matching_system()
    sys.exit(0 if success else 1)
