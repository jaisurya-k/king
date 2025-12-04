import os
import sys
from flask import Flask, render_template, request, redirect, url_for, flash
import psycopg2
from datetime import datetime, date
from urllib.parse import urlparse
from dotenv import load_dotenv

# Print Python version for debugging
print(f"🚀 Python Version: {sys.version}")

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "440f32f0a951ccc15f45628ce3c06b500d75dae5fe2274ada9439b607f9186a0")


# Database configuration - FIXED FOR RENDER
def get_db_config():
    if 'DATABASE_URL' in os.environ:
        # Render provides DATABASE_URL
        db_url = os.environ['DATABASE_URL']
        print(f"📦 Using DATABASE_URL: {db_url[:50]}...")  # Print first 50 chars

        # Parse the database URL
        result = urlparse(db_url)

        # Convert postgres:// to postgresql:// (newer versions)
        if result.scheme == 'postgres':
            db_url = db_url.replace('postgres://', 'postgresql://', 1)
            result = urlparse(db_url)

        return {
            'host': result.hostname,
            'database': result.path[1:],  # Remove leading '/'
            'user': result.username,
            'password': result.password,
            'port': result.port
        }
    else:
        # Local development
        print("💻 Using local database config")
        return {
            'host': os.environ.get("DB_HOST", "localhost"),
            'database': os.environ.get("DB_NAME", "stud"),
            'user': os.environ.get("DB_USER", "postgres"),
            'password': os.environ.get("DB_PASSWORD", "@jk3"),
            'port': os.environ.get("DB_PORT", "5432")
        }


DB_CONFIG = get_db_config()
print(f"🔧 Database Config: Host={DB_CONFIG['host']}, DB={DB_CONFIG['database']}")


def get_db_connection():
    """Create database connection"""
    try:
        conn = psycopg2.connect(
            host=DB_CONFIG['host'],
            database=DB_CONFIG['database'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password'],
            port=DB_CONFIG['port']
        )
        print("✅ Database connected successfully")
        return conn
    except Exception as e:
        print(f"❌ Database connection error: {str(e)}")
        return None


def init_db():
    """Initialize database tables"""
    print("🔨 Initializing database...")
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()

            # Create students table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS students (
                    id SERIAL PRIMARY KEY,
                    student_id VARCHAR(20) UNIQUE NOT NULL,
                    name VARCHAR(100) NOT NULL,
                    class VARCHAR(50) NOT NULL,
                    email VARCHAR(100),
                    phone VARCHAR(20),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Create attendance table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS attendance (
                    id SERIAL PRIMARY KEY,
                    student_id VARCHAR(20) NOT NULL,
                    date DATE NOT NULL,
                    status VARCHAR(10) NOT NULL CHECK (status IN ('Present', 'Absent', 'Late')),
                    subject VARCHAR(100),
                    remarks TEXT,
                    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Remove foreign key constraint for now (to avoid issues)
            # We'll add it later after tables are created

            conn.commit()
            print("✅ Database tables created successfully")

            # Now add foreign key constraint if it doesn't exist
            try:
                cursor.execute('''
                    ALTER TABLE attendance 
                    ADD CONSTRAINT fk_student 
                    FOREIGN KEY (student_id) 
                    REFERENCES students(student_id) 
                    ON DELETE CASCADE
                ''')
                conn.commit()
                print("✅ Foreign key constraint added")
            except Exception as e:
                print(f"⚠️ Could not add foreign key (may already exist): {e}")

            cursor.close()
            conn.close()
            return True

        except Exception as e:
            print(f"❌ Error creating tables: {str(e)}")
            try:
                cursor.close()
                conn.close()
            except:
                pass
            return False
    return False


@app.route('/')
def index():
    """Home page - Show today's attendance"""
    try:
        today = date.today()
        conn = get_db_connection()

        if not conn:
            flash("⚠️ Database connection failed. Please try again later.", "error")
            return render_template('index.html', today=today)

        cursor = conn.cursor()

        # Get total students count
        cursor.execute('SELECT COUNT(*) FROM students')
        total_result = cursor.fetchone()
        total_students = total_result[0] if total_result else 0

        # Get today's attendance summary
        cursor.execute('''
            SELECT 
                COUNT(DISTINCT student_id) as attended_today,
                SUM(CASE WHEN status = 'Present' THEN 1 ELSE 0 END) as present,
                SUM(CASE WHEN status = 'Absent' THEN 1 ELSE 0 END) as absent,
                SUM(CASE WHEN status = 'Late' THEN 1 ELSE 0 END) as late
            FROM attendance 
            WHERE date = %s
        ''', (today,))

        summary = cursor.fetchone()

        # Get today's attendance details
        cursor.execute('''
            SELECT 
                s.name, s.student_id, s.class, 
                COALESCE(a.status, 'Not Marked') as status,
                COALESCE(a.remarks, '') as remarks,
                COALESCE(a.subject, '') as subject
            FROM students s
            LEFT JOIN attendance a ON s.student_id = a.student_id AND a.date = %s
            ORDER BY s.class, s.name
        ''', (today,))

        attendance_list = cursor.fetchall()

        # Get recent attendance records
        cursor.execute('''
            SELECT s.name, a.date, a.status, a.subject
            FROM attendance a
            JOIN students s ON a.student_id = s.student_id
            ORDER BY a.date DESC, s.name
            LIMIT 10
        ''')

        recent_records = cursor.fetchall()

        cursor.close()
        conn.close()

        # Prepare summary data
        if summary:
            summary_data = [
                total_students,
                summary[0] if summary[0] is not None else 0,
                summary[1] if summary[1] is not None else 0,
                summary[2] if summary[2] is not None else 0,
                summary[3] if summary[3] is not None else 0
            ]
        else:
            summary_data = [total_students, 0, 0, 0, 0]

        return render_template('index.html',
                               summary=summary_data,
                               attendance_list=attendance_list,
                               recent_records=recent_records,
                               today=today)

    except Exception as e:
        print(f"❌ Error in index route: {str(e)}")
        return render_template('index.html', today=date.today(),
                               error=f"System error: {str(e)}")


@app.route('/add_student', methods=['POST'])
def add_student():
    """Add a new student"""
    try:
        student_id = request.form.get('student_id', '').strip()
        name = request.form.get('name', '').strip()
        student_class = request.form.get('class', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()

        if not student_id or not name or not student_class:
            flash('❌ Student ID, Name, and Class are required!', 'error')
            return redirect(url_for('index'))

        conn = get_db_connection()
        if not conn:
            flash('❌ Database connection failed!', 'error')
            return redirect(url_for('index'))

        try:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO students (student_id, name, class, email, phone)
                VALUES (%s, %s, %s, %s, %s)
            ''', (student_id, name, student_class, email, phone))

            conn.commit()
            flash(f'✅ Student {name} added successfully!', 'success')

        except psycopg2.IntegrityError:
            flash('❌ Student ID already exists!', 'error')
        except Exception as e:
            flash(f'❌ Error adding student: {str(e)}', 'error')
        finally:
            cursor.close()
            conn.close()

    except Exception as e:
        flash(f'❌ System error: {str(e)}', 'error')

    return redirect(url_for('index'))


@app.route('/mark_attendance', methods=['POST'])
def mark_attendance():
    """Mark attendance for students"""
    try:
        today = date.today()
        student_ids = request.form.getlist('student_id')
        statuses = request.form.getlist('status')
        remarks_list = request.form.getlist('remarks')
        subject = request.form.get('subject', 'General').strip()

        if not student_ids:
            flash('❌ No students selected!', 'error')
            return redirect(url_for('index'))

        conn = get_db_connection()
        if not conn:
            flash('❌ Database connection failed!', 'error')
            return redirect(url_for('index'))

        try:
            cursor = conn.cursor()

            # First, delete existing attendance for today
            cursor.execute('DELETE FROM attendance WHERE date = %s', (today,))

            # Insert new attendance records
            count = 0
            for student_id, status in zip(student_ids, statuses):
                if student_id and status and status != 'Not Marked':
                    remarks = remarks_list[count] if count < len(remarks_list) else ''
                    cursor.execute('''
                        INSERT INTO attendance (student_id, date, status, subject, remarks)
                        VALUES (%s, %s, %s, %s, %s)
                    ''', (student_id, today, status, subject, remarks))
                    count += 1

            conn.commit()
            flash(f'✅ Attendance marked successfully for {count} students!', 'success')

        except Exception as e:
            flash(f'❌ Error marking attendance: {str(e)}', 'error')
        finally:
            cursor.close()
            conn.close()

    except Exception as e:
        flash(f'❌ System error: {str(e)}', 'error')

    return redirect(url_for('index'))


@app.route('/view_students')
def view_students():
    """View all students"""
    try:
        conn = get_db_connection()
        if not conn:
            flash('❌ Database connection failed!', 'error')
            return render_template('index.html', show_students=True)

        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, student_id, name, class, email, phone, 
                   TO_CHAR(created_at, 'DD Mon YYYY') as created_date
            FROM students 
            ORDER BY class, name
        ''')
        students = cursor.fetchall()

        cursor.close()
        conn.close()

        return render_template('index.html', students=students, show_students=True)

    except Exception as e:
        print(f"❌ Error viewing students: {str(e)}")
        flash(f'❌ Error loading students: {str(e)}', 'error')
        return render_template('index.html', show_students=True)


@app.route('/attendance_report')
def attendance_report():
    """Generate attendance report"""
    try:
        # Default to current month
        start_date = request.args.get('start_date', '') or date.today().replace(day=1).strftime('%Y-%m-%d')
        end_date = request.args.get('end_date', '') or date.today().strftime('%Y-%m-%d')
        student_class = request.args.get('class', '')

        conn = get_db_connection()
        if not conn:
            flash('❌ Database connection failed!', 'error')
            return render_template('index.html', show_report=True)

        cursor = conn.cursor()

        # Build query
        query = '''
            SELECT 
                s.student_id, s.name, s.class,
                COUNT(CASE WHEN a.status = 'Present' THEN 1 END) as present_days,
                COUNT(CASE WHEN a.status = 'Absent' THEN 1 END) as absent_days,
                COUNT(CASE WHEN a.status = 'Late' THEN 1 END) as late_days,
                COUNT(*) as total_days,
                ROUND((COUNT(CASE WHEN a.status = 'Present' THEN 1 END) * 100.0 / 
                      NULLIF(COUNT(*), 0)), 2) as attendance_percentage
            FROM students s
            LEFT JOIN attendance a ON s.student_id = a.student_id 
                AND a.date BETWEEN %s AND %s
        '''

        params = [start_date, end_date]

        if student_class:
            query += ' WHERE s.class = %s'
            params.append(student_class)

        query += ' GROUP BY s.student_id, s.name, s.class ORDER BY s.class, s.name'

        cursor.execute(query, params)
        report_data = cursor.fetchall()

        # Get summary
        summary_query = '''
            SELECT 
                COUNT(DISTINCT s.student_id) as total_students,
                COUNT(DISTINCT CASE WHEN a.status = 'Present' THEN s.student_id END) as students_present,
                ROUND(AVG(CASE WHEN a.status = 'Present' THEN 1.0 ELSE 0 END) * 100, 2) as avg_attendance
            FROM students s
            LEFT JOIN attendance a ON s.student_id = a.student_id 
                AND a.date BETWEEN %s AND %s
        '''
        summary_params = [start_date, end_date]

        if student_class:
            summary_query += ' WHERE s.class = %s'
            summary_params.append(student_class)

        cursor.execute(summary_query, summary_params)
        summary = cursor.fetchone()

        cursor.close()
        conn.close()

        return render_template('index.html',
                               report_data=report_data,
                               summary=summary,
                               start_date=start_date,
                               end_date=end_date,
                               selected_class=student_class,
                               show_report=True)

    except Exception as e:
        print(f"❌ Error generating report: {str(e)}")
        flash(f'❌ Error generating report: {str(e)}', 'error')
        return render_template('index.html', show_report=True)


@app.route('/delete_student/<student_id>')
def delete_student(student_id):
    """Delete a student"""
    try:
        conn = get_db_connection()
        if not conn:
            flash('❌ Database connection failed!', 'error')
            return redirect(url_for('view_students'))

        cursor = conn.cursor()
        cursor.execute('DELETE FROM students WHERE student_id = %s', (student_id,))
        conn.commit()

        flash(f'✅ Student {student_id} deleted successfully!', 'success')

        cursor.close()
        conn.close()

    except Exception as e:
        flash(f'❌ Error deleting student: {str(e)}', 'error')

    return redirect(url_for('view_students'))


@app.route('/health')
def health_check():
    """Health check endpoint"""
    try:
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1')
            cursor.close()
            conn.close()
            return {'status': 'healthy', 'database': 'connected', 'timestamp': datetime.now().isoformat()}
        return {'status': 'unhealthy', 'database': 'disconnected'}, 500
    except Exception as e:
        return {'status': 'error', 'message': str(e)}, 500


if __name__ == '__main__':
    # Initialize database
    print("🔨 Initializing application...")
    if init_db():
        print("✅ Application initialized successfully")
    else:
        print("⚠️ Application initialization completed with warnings")

    # Get port from environment or default
    port = int(os.environ.get("PORT", 5000))
    print(f"📡 Starting server on port {port}")

    # Start the app
    app.run(host='0.0.0.0', port=port, debug=False)