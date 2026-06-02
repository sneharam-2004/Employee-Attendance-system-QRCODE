# flake8: noqa
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, Response, send_file, abort
import csv
import os
from datetime import datetime, timedelta
from functools import wraps
import json
import qrcode
import io
import secrets
from urllib.parse import urljoin
import threading # Added for potential future cleanup task

# 1. CREATE THE FLASK APP INSTANCE FIRST
app = Flask(__name__)

# 2. SET CONFIGURATIONS AFTER CREATING THE APP
# IMPORTANT: Change this secret key! Make it long and random.
app.secret_key = 'replace_this_with_a_very_long_random_secret_key_now_again' # Needs to be consistent
app.config.update(
    SESSION_COOKIE_SECURE=False,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
)

# 3. DEFINE CONSTANTS
CSV_FILE = 'attendance.csv'
EMPLOYEES_FILE = 'employees.csv'
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'password' # CHANGE THIS
TOKEN_EXPIRY_MINUTES = 5

# 4. SERVER-SIDE STORAGE FOR ATTENDANCE TOKENS (Simple Dictionary)
#    Key: token (string), Value: {'id': employee_id, 'expiry': datetime_object}
#    NOTE: This is in-memory and will be lost on server restart.
#    NOTE: For multi-threaded servers (like production WSGI), dictionary access
#          needs locking for thread safety. Fine for Flask dev server.
valid_attendance_tokens = {}
token_lock = threading.Lock() # Lock for potential future thread safety

# 5. HELPER FUNCTIONS (check_csv_files, read_csv, get_employee_details, get_all_employees, write_attendance)
#    (Keep these functions exactly as provided in the "give full correct code app.py" response before this one)
#    Make sure they are correctly defined here. For brevity, I'll omit their full code again,
#    but assume they are present and correct.

def check_csv_files():
    """Creates CSV files with headers if they don't exist."""
    if not os.path.exists(CSV_FILE):
        try:
            with open(CSV_FILE, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['Timestamp', 'Date', 'EmployeeID', 'EmployeeName'])
            print(f"Created {CSV_FILE}")
        except IOError as e:
            print(f"FATAL ERROR: Could not create {CSV_FILE}: {e}")
    if not os.path.exists(EMPLOYEES_FILE):
        try:
            with open(EMPLOYEES_FILE, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['EmployeeID', 'EmployeeName'])
                writer.writerow(['EMP001', 'Alice Smith'])
                writer.writerow(['EMP002', 'Bob Johnson'])
            print(f"Created {EMPLOYEES_FILE} with example data.")
        except IOError as e:
             print(f"FATAL ERROR: Could not create {EMPLOYEES_FILE}: {e}")

def read_csv(filename):
    """Reads a CSV file into a list of dictionaries, handling BOM and whitespace."""
    records = []
    try:
        with open(filename, 'r', newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                 print(f"Warning: CSV file '{filename}' might be empty or missing headers.")
                 return []
            required_headers = {'EmployeeID', 'EmployeeName'}
            if filename == EMPLOYEES_FILE and not required_headers.issubset(set(key.strip() for key in reader.fieldnames)):
                 print(f"Warning: '{filename}' is missing required headers (EmployeeID, EmployeeName).")

            line_num = 1
            for row in reader:
                line_num += 1
                cleaned_row = {k.strip(): v.strip() for k, v in row.items() if k and k.strip()}
                if filename == EMPLOYEES_FILE and cleaned_row and cleaned_row.get('EmployeeID'):
                     records.append(cleaned_row)
                elif filename == CSV_FILE and cleaned_row and cleaned_row.get('EmployeeID') and cleaned_row.get('Date'):
                     records.append(cleaned_row)
                elif cleaned_row and filename != EMPLOYEES_FILE and filename != CSV_FILE:
                     records.append(cleaned_row)
                elif not cleaned_row.get('EmployeeID') and filename == EMPLOYEES_FILE:
                     print(f"Warning: Skipped row {line_num} in '{filename}' due to missing EmployeeID.")
    except FileNotFoundError:
        print(f"Warning: {filename} not found. Attempting to create.")
        check_csv_files()
        return []
    except Exception as e:
        print(f"Error reading {filename}: {e}")
    return records

def get_employee_details(employee_id_to_find):
    """Fetches details for a specific employee, case-insensitive."""
    if not employee_id_to_find: return None
    employees = read_csv(EMPLOYEES_FILE)
    target_id_upper = employee_id_to_find.strip().upper()
    for emp in employees:
        current_id = emp.get('EmployeeID')
        if current_id and current_id.strip().upper() == target_id_upper:
            return emp
    return None

def get_all_employees():
    """Gets all valid employees from the CSV."""
    return read_csv(EMPLOYEES_FILE)

def write_attendance(employee_id):
    """Marks attendance for the given employee ID after validation."""
    if not employee_id:
         print("Write Attendance Error: No Employee ID provided internally.")
         return False, "Internal Error: Missing Employee ID."
    employee_id_stripped = employee_id.strip()
    employee_details = get_employee_details(employee_id_stripped)
    if not employee_details:
        print(f"Write Attendance Error: Could not find details for ID '{employee_id_stripped}'.")
        return False, f"Error: Invalid Employee ID provided."
    employee_name_from_master = employee_details.get('EmployeeName', 'N/A')
    employee_id_from_master = employee_details.get('EmployeeID')
    attendance_records = read_csv(CSV_FILE)
    today_date = datetime.now().strftime('%Y-%m-%d')
    for record in attendance_records:
        record_id = record.get('EmployeeID')
        if record.get('Date') == today_date and record_id and record_id.strip().upper() == employee_id_from_master.strip().upper():
            print(f"Duplicate found for {employee_id_from_master} on {today_date}")
            return False, f"Attendance already marked for {employee_id_from_master} ({employee_name_from_master}) today."
    try:
        with open(CSV_FILE, 'a', newline='', encoding='utf-8') as f:
            fieldnames = ['Timestamp', 'Date', 'EmployeeID', 'EmployeeName']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                 writer.writeheader()
                 print(f"Wrote header to {CSV_FILE}")
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            writer.writerow({'Timestamp': timestamp,'Date': today_date,'EmployeeID': employee_id_from_master,'EmployeeName': employee_name_from_master})
            print(f"Successfully wrote attendance for {employee_id_from_master} at {timestamp}")
        return True, f"Attendance successfully marked for {employee_id_from_master} ({employee_name_from_master}) at {datetime.now().strftime('%H:%M:%S')}."
    except IOError as e:
        print(f"FATAL ERROR writing to {CSV_FILE}: {e}")
        return False, "Error saving attendance (File I/O Issue)."
    except Exception as e:
        print(f"FATAL Unexpected error writing to {CSV_FILE}: {e}")
        return False, "An unexpected server error occurred while saving attendance."

# 6. DECORATORS & CONTEXT PROCESSORS (Unchanged)
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session: # Admin login still uses session
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated_function

@app.context_processor
def inject_now():
    return {'now': datetime.now}

# 7. ROUTES

# --- Employee Side (Modified to use server-side token dictionary) ---
@app.route('/', methods=['GET'])
def index():
    employee_id_param = request.args.get('employee_id', '').strip()
    employee_details = None
    qr_code_image_url = None
    print(f"--- Index Route --- Request Args: {request.args}") # DEBUG

    if employee_id_param:
        employee_details = get_employee_details(employee_id_param)
        if employee_details:
            token = secrets.token_urlsafe(16)
            expiry_time = datetime.now() + timedelta(minutes=TOKEN_EXPIRY_MINUTES)

            # Store token in the SERVER-SIDE dictionary
            with token_lock: # Use lock for safety (though less critical with dev server)
                valid_attendance_tokens[token] = {
                    'id': employee_details['EmployeeID'],
                    'expiry': expiry_time # Store actual datetime object
                }
            print(f"*** Token generated and stored server-side for {employee_details['EmployeeID']}: {token} ***") # DEBUG

            # URL for the image generation endpoint remains the same
            qr_code_image_url = url_for('generate_attendance_qrcode', employee_id=employee_details['EmployeeID'], token=token) # Pass token here!
        else:
             flash(f"Employee ID '{employee_id_param}' not found.", 'warning')

    # Render the main page
    return render_template('index.html',
                           employee=employee_details,
                           qr_code_image_url=qr_code_image_url)

# --- QR Code Image Generation (Modified to pass token in URL) ---
@app.route('/qrcode/attendance/<employee_id>/<token>') # Expect token in URL
def generate_attendance_qrcode(employee_id, token):
    print(f"--- Generate QR Route ---")
    print(f"Requesting QR for employee: {employee_id}, Token: {token}")

    # 1. Check if token is valid in our server-side store
    token_data = None
    with token_lock:
        token_data = valid_attendance_tokens.get(token)

    if not token_data or token_data.get('id') != employee_id:
         print(f"!!! QR Code generation DENIED: Invalid or mismatched token '{token}' for employee {employee_id}. Store: {valid_attendance_tokens}")
         abort(404) # Token not found or doesn't belong to this employee

    # 2. Check expiry from stored data (optional here, main check is in mark_attendance)
    if datetime.now() > token_data.get('expiry', datetime.min):
         print(f"!!! QR Code generation DENIED: Token '{token}' for employee {employee_id} has expired.")
         # Maybe remove expired token here?
         # with token_lock: valid_attendance_tokens.pop(token, None)
         abort(404) # Or return expired QR code image

    # 3. Construct the FULL attendance URL (this is what gets encoded)
    base_url = request.host_url
    attendance_path = url_for('mark_attendance',
                               employee_id=employee_id, # ID from the URL
                               token=token,             # Token from the URL
                               _external=False)
    full_attendance_url = urljoin(base_url, attendance_path)

    print(f"*** Encoding URL in QR: {full_attendance_url} ***") # DEBUG

    # 4. Generate QR code image
    try:
        img = qrcode.make(full_attendance_url)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)
        return send_file(buf, mimetype='image/png', as_attachment=False)
    except Exception as e:
        print(f"Error generating QR code image for {employee_id}: {e}")
        abort(500)


# --- Attendance Marking Route (Modified to use server-side token dictionary) ---
@app.route('/mark_attendance/<string:employee_id>/<string:token>')
def mark_attendance(employee_id, token):
    print(f"--- Mark Attendance Route ---")
    print(f"URL Params Received: employee_id='{employee_id}', token='{token}'")

    token_data = None
    error_message = None
    success_message = None

    # Use lock when accessing shared dictionary
    with token_lock:
        # 1. Check if token exists in our server-side store
        if token in valid_attendance_tokens:
            token_data = valid_attendance_tokens[token]
            print(f"Token '{token}' found in server store: {token_data}")

            # 2. Validate ID Match and Expiry
            stored_id = token_data.get('id')
            stored_expiry = token_data.get('expiry')

            if stored_id != employee_id:
                 error_message = f"Attendance link error (ID Mismatch). Expected {stored_id}, got {employee_id}. Please generate a new QR code."
                 print("Validation Fail: ID mismatch.")
            elif not stored_expiry or datetime.now() > stored_expiry:
                 error_message = f"Attendance link has expired. Please generate a new QR code. (Expired at {stored_expiry.strftime('%H:%M:%S') if stored_expiry else 'N/A'})"
                 print("Validation Fail: Token expired.")
            else:
                 # Token is valid! Proceed.
                 print("Token validation successful.")
                 pass # No error message set

            # 3. IMPORTANT: Remove the token *after* validation check to prevent reuse/replay
            print(f"Removing token '{token}' from server store.")
            valid_attendance_tokens.pop(token, None) # Remove used/expired token

        else:
            # Token was not found in the dictionary at all
            error_message = "Attendance link is invalid or has already been used. Please generate a new QR code. (Reason: Token not found)"
            print(f"Validation Fail: Token '{token}' not found in {valid_attendance_tokens.keys()}")

    # 4. If Valid (no error message set), Mark Attendance
    if not error_message:
        print(f"Attempting to write attendance for '{employee_id}'")
        success, message = write_attendance(employee_id)
        if success:
            success_message = message
            print("Attendance Write Success.")
        else:
            error_message = message # Use message from write_attendance (e.g., already marked)
            print(f"Attendance Write Failed: {message}")
    else:
        print(f"Skipping attendance write due to validation error: {error_message}")


    # 5. Render result page
    return render_template('attendance_result.html',
                           success_message=success_message,
                           error_message=error_message)


# --- Admin Routes (Login, Logout, Dashboard, Views, Chart - Unchanged from previous version) ---
#     (Keep these routes exactly as provided in the "give full correct code app.py" response)
#     For brevity, I'll omit their full code again, but assume they are present and correct.

@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['logged_in'] = True
            session.permanent = True
            flash('Login successful!', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials. Please try again.', 'danger')
    return render_template('admin_login.html')

@app.route('/admin/logout')
def admin_logout():
    session.pop('logged_in', None)
    # No need to pop attendance_token from session anymore
    flash('You have been logged out.', 'info')
    return redirect(url_for('admin_login'))

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    summary_data = None
    today_date_str = datetime.now().strftime('%Y-%m-%d')
    try:
        all_employees = get_all_employees()
        all_records = read_csv(CSV_FILE)
        total_employees = len([emp for emp in all_employees if emp.get('EmployeeID','').strip()])
        if total_employees > 0:
            present_ids = {r['EmployeeID'].strip().upper() for r in all_records if r.get('Date') == today_date_str and r.get('EmployeeID')}
            present_count = len(present_ids)
            absent_count = max(0, total_employees - present_count)
            summary_data = {'date': today_date_str,'present': present_count,'absent': absent_count,'total': total_employees}
        else:
             summary_data = {'date': today_date_str,'present': 0,'absent': 0,'total': 0}
    except Exception as e:
        print(f"Error calculating dashboard summary: {e}")
        flash("Could not calculate today's attendance summary.", "warning")
        summary_data = None
    return render_template('admin_dashboard.html', summary=summary_data)

@app.route('/admin/view_records')
@login_required
def view_records():
    filter_date_str = request.args.get('date')
    records = read_csv(CSV_FILE)
    filtered_records = records
    if filter_date_str:
        try:
            datetime.strptime(filter_date_str, '%Y-%m-%d')
            filtered_records = [r for r in records if r.get('Date') == filter_date_str]
        except ValueError:
            flash('Invalid date format. Please use YYYY-MM-DD.', 'warning')
            filtered_records = []
    return render_template('view_records.html', records=filtered_records, filter_date=filter_date_str)

@app.route('/admin/present')
@login_required
def present_records():
    filter_date_str = request.args.get('date')
    if not filter_date_str:
        flash('Please select a date first.', 'warning')
        return redirect(url_for('admin_dashboard'))
    try:
        datetime.strptime(filter_date_str, '%Y-%m-%d')
        all_records = read_csv(CSV_FILE)
        present_records = [r for r in all_records if r.get('Date') == filter_date_str]
        return render_template('present_records.html', records=present_records, filter_date=filter_date_str)
    except ValueError:
        flash('Invalid date format. Please use YYYY-MM-DD.', 'danger')
        return redirect(url_for('admin_dashboard'))
    except Exception as e:
        print(f"Error fetching present records for {filter_date_str}: {e}")
        flash("An error occurred while fetching present records.", "danger")
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/absent')
@login_required
def absent_records():
    filter_date_str = request.args.get('date')
    if not filter_date_str:
        flash('Please select a date first.', 'warning')
        return redirect(url_for('admin_dashboard'))
    try:
        datetime.strptime(filter_date_str, '%Y-%m-%d')
        all_employees = get_all_employees()
        all_records = read_csv(CSV_FILE)
        present_ids = {r['EmployeeID'].strip().upper() for r in all_records if r.get('Date') == filter_date_str and r.get('EmployeeID')}
        all_employee_ids = {emp['EmployeeID'].strip().upper() for emp in all_employees if emp.get('EmployeeID')}
        absent_ids_upper = all_employee_ids - present_ids
        absent_employees = [emp for emp in all_employees if emp.get('EmployeeID') and emp.get('EmployeeID').strip().upper() in absent_ids_upper]
        return render_template('absent_records.html', records=absent_employees, filter_date=filter_date_str)
    except ValueError:
        flash('Invalid date format. Please use YYYY-MM-DD.', 'danger')
        return redirect(url_for('admin_dashboard'))
    except Exception as e:
        flash(f'Error calculating absentees: {e}', 'danger')
        print(f"Error calculating absentees for {filter_date_str}: {e}")
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/generate_chart')
@login_required
def generate_chart():
    filter_date_str = request.args.get('date')
    if not filter_date_str:
        flash('Please select a date to generate the chart.', 'warning')
        return redirect(url_for('admin_dashboard'))
    try:
        datetime.strptime(filter_date_str, '%Y-%m-%d')
        return render_template('pie_chart.html', filter_date=filter_date_str)
    except ValueError:
        flash('Invalid date format. Please use YYYY-MM-DD.', 'danger')
        return redirect(url_for('admin_dashboard'))

@app.route('/admin/chart_data')
@login_required
def chart_data():
    filter_date_str = request.args.get('date')
    if not filter_date_str:
        return jsonify({"error": "Date parameter is required"}), 400
    try:
        datetime.strptime(filter_date_str, '%Y-%m-%d')
        all_employees = get_all_employees()
        all_records = read_csv(CSV_FILE)
        total_employees = len([emp for emp in all_employees if emp.get('EmployeeID','').strip()])
        if total_employees == 0:
             return jsonify({'labels': ['Present', 'Absent'], 'data': [0, 0], 'date': filter_date_str, 'message': 'No employees found in the master list.'})
        present_ids = {r['EmployeeID'].strip().upper() for r in all_records if r.get('Date') == filter_date_str and r.get('EmployeeID')}
        present_count = len(present_ids)
        absent_count = max(0, total_employees - present_count)
        chart_data_response = {'labels': ['Present', 'Absent'], 'data': [present_count, absent_count], 'date': filter_date_str}
        return jsonify(chart_data_response)
    except ValueError:
         return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    except Exception as e:
        print(f"Error generating chart data for date {filter_date_str}: {e}")
        return jsonify({"error": "Could not generate chart data due to a server error."}), 500


# 8. RUN APPLICATION
if __name__ == '__main__':
    print("Starting Flask application...")
    check_csv_files() # Ensure CSVs exist before starting
    print("---------------------------------------------------------------------")
    print("Access the app via:")
    print(f"  - Local Computer: http://127.0.0.1:5000")
    print(f"  - Other devices on network: http://<your-local-ip>:5000")
    print("   (Find your IP using 'ipconfig' on Windows or 'ip addr' on Linux/Mac)")
    print("---------------------------------------------------------------------")
    app.run(debug=True, host='0.0.0.0', port=5000) # Run on network, enable debug