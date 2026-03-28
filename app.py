import os
import json
import logging
from datetime import datetime
from flask import Flask, jsonify, request, render_template, redirect, url_for
import redis

# ─────────────────────────────────────────
# APP SETUP
# ─────────────────────────────────────────
app = Flask(__name__)

# configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────
# REDIS CONNECTION
# reads host from environment variable
# falls back to localhost if not set
# ─────────────────────────────────────────
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', 6379))
APP_VERSION = os.environ.get('APP_VERSION', '1.0.0')

try:
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    r.ping()
    logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
except Exception as e:
    logger.error(f"Redis connection failed: {e}")
    r = None

# ─────────────────────────────────────────
# HELPER FUNCTIONS
# ─────────────────────────────────────────
def get_all_students():
    if r is None:
        return []
    try:
        keys = r.keys("student:*")
        students = []
        for key in keys:
            data = r.hgetall(key)
            if data:
                students.append(data)
        return sorted(students, key=lambda x: x.get('name', ''))
    except Exception as e:
        logger.error(f"Error fetching students: {e}")
        return []

def get_student_by_id(student_id):
    if r is None:
        return None
    try:
        data = r.hgetall(f"student:{student_id}")
        return data if data else None
    except Exception as e:
        logger.error(f"Error fetching student {student_id}: {e}")
        return None

def save_student(student_id, name, age, department, email, grade):
    if r is None:
        return False
    try:
        r.hset(f"student:{student_id}", mapping={
            'id': student_id,
            'name': name,
            'age': age,
            'department': department,
            'email': email,
            'grade': grade,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        })
        # increment student count
        r.incr('total_students')
        logger.info(f"Student {name} saved successfully")
        return True
    except Exception as e:
        logger.error(f"Error saving student: {e}")
        return False

def delete_student(student_id):
    if r is None:
        return False
    try:
        result = r.delete(f"student:{student_id}")
        if result:
            r.decr('total_students')
            logger.info(f"Student {student_id} deleted")
            return True
        return False
    except Exception as e:
        logger.error(f"Error deleting student: {e}")
        return False

def get_stats():
    if r is None:
        return {}
    try:
        total = r.get('total_students') or 0
        departments = {}
        grades = {}
        students = get_all_students()
        for s in students:
            dept = s.get('department', 'Unknown')
            grade = s.get('grade', 'Unknown')
            departments[dept] = departments.get(dept, 0) + 1
            grades[grade] = grades.get(grade, 0) + 1
        return {
            'total_students': int(total),
            'departments': departments,
            'grades': grades
        }
    except Exception as e:
        logger.error(f"Error getting stats: {e}")
        return {}

# ─────────────────────────────────────────
# ROUTES — PAGES
# ─────────────────────────────────────────

@app.route('/')
def index():
    students = get_all_students()
    stats = get_stats()
    logger.info(f"Home page accessed — {len(students)} students loaded")
    return render_template('index.html',
                           students=students,
                           stats=stats,
                           version=APP_VERSION)

@app.route('/add', methods=['GET', 'POST'])
def add_student():
    if request.method == 'POST':
        student_id  = f"STU{datetime.now().strftime('%Y%m%d%H%M%S')}"
        name        = request.form.get('name')
        age         = request.form.get('age')
        department  = request.form.get('department')
        email       = request.form.get('email')
        grade       = request.form.get('grade')

        if not all([name, age, department, email, grade]):
            return render_template('add_student.html',
                                   error="All fields are required")

        success = save_student(student_id, name, age, department, email, grade)
        if success:
            logger.info(f"New student added: {name}")
            return redirect(url_for('index'))
        else:
            return render_template('add_student.html',
                                   error="Failed to save student. Redis error.")

    return render_template('add_student.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').lower()
    results = []
    if query:
        all_students = get_all_students()
        results = [
            s for s in all_students
            if query in s.get('name', '').lower()
            or query in s.get('department', '').lower()
            or query in s.get('email', '').lower()
        ]
        logger.info(f"Search for '{query}' returned {len(results)} results")
    return render_template('search.html', results=results, query=query)

@app.route('/delete/<student_id>', methods=['POST'])
def delete(student_id):
    success = delete_student(student_id)
    if success:
        logger.info(f"Student {student_id} deleted via web")
    return redirect(url_for('index'))

# ─────────────────────────────────────────
# ROUTES — API ENDPOINTS
# ─────────────────────────────────────────

@app.route('/health')
def health():
    redis_status = "connected"
    try:
        r.ping()
    except Exception:
        redis_status = "disconnected"

    return jsonify({
        "status": "ok",
        "version": APP_VERSION,
        "redis": redis_status,
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/students', methods=['GET'])
def api_get_students():
    students = get_all_students()
    return jsonify({
        "total": len(students),
        "students": students
    })

@app.route('/api/students/<student_id>', methods=['GET'])
def api_get_student(student_id):
    student = get_student_by_id(student_id)
    if student:
        return jsonify(student)
    return jsonify({"error": "Student not found"}), 404

@app.route('/api/stats', methods=['GET'])
def api_stats():
    stats = get_stats()
    return jsonify(stats)

# ─────────────────────────────────────────
# RUN
# ─────────────────────────────────────────
if __name__ == '__main__':
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=os.environ.get('FLASK_DEBUG', '0') == '1'
    )

