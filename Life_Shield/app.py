import os
from flask import Flask, render_template, request, url_for, redirect, session, flash, jsonify
from flask_mysqldb import MySQL
import MySQLdb.cursors
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json
import requests
import traceback
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Google OAuth imports
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests

# Try to import Twilio for SMS (optional)
try:
    from twilio.rest import Client
    TWILIO_AVAILABLE = True
except ImportError:
    TWILIO_AVAILABLE = False
    print("⚠️ Twilio not installed. SMS notifications will be logged only.")

base_dir = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__,
            template_folder=os.path.join(base_dir, 'templates'),
            static_folder=os.path.join(base_dir, 'static'),
            static_url_path='/static')

app.secret_key = "lifeshield_secret_key_123"

# --- Database Configuration ---
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = 'root'  # Change to your MySQL password
app.config['MYSQL_DB'] = 'lifeshield_db'

mysql = MySQL(app)

# Google OAuth Client ID
GOOGLE_CLIENT_ID = "1028925449315-rg08bg5k3ksashqco5a5jkt7m3d5h9ps.apps.googleusercontent.com"

# ==================== NOTIFICATION CONFIGURATION ====================
# Email configuration (for SMTP)
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USER = "your_email@gmail.com"  # Change this to your email
EMAIL_PASSWORD = "your_app_password"  # Change this (use App Password for Gmail)

# Twilio configuration (for SMS)
TWILIO_ACCOUNT_SID = os.environ.get('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN = os.environ.get('TWILIO_AUTH_TOKEN', '')
TWILIO_PHONE_NUMBER = os.environ.get('TWILIO_PHONE_NUMBER', '')

# Test mode - Set to True for testing (only logs, no real notifications)
# Set to False when you have real API keys configured
TEST_MODE = True  # Change to False for real notifications

# ==================== NOTIFICATION FUNCTIONS ====================

def send_sms(phone_number, message):
    """Send SMS notification to guardian"""
    if not phone_number:
        return False
    
    if TEST_MODE:
        print(f"📱 [TEST SMS] To: {phone_number}")
        print(f"📱 [TEST SMS] Message: {message[:200]}...")
        return True
    
    if not TWILIO_AVAILABLE:
        print(f"⚠️ Twilio not available. SMS would be sent to: {phone_number}")
        print(f"Message: {message[:200]}...")
        return False
    
    try:
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        message = client.messages.create(
            body=message[:1600],  # SMS limit
            from_=TWILIO_PHONE_NUMBER,
            to=phone_number
        )
        print(f"✅ SMS sent to {phone_number}: {message.sid}")
        return True
    except Exception as e:
        print(f"❌ SMS failed: {e}")
        return False

def send_email(to_email, subject, body):
    """Send Email notification to guardian"""
    if not to_email:
        return False
    
    if TEST_MODE:
        print(f"📧 [TEST EMAIL] To: {to_email}")
        print(f"📧 [TEST EMAIL] Subject: {subject}")
        print(f"📧 [TEST EMAIL] Body: {body[:200]}...")
        return True
    
    try:
        # Create message
        msg = MIMEMultipart()
        msg['From'] = EMAIL_USER
        msg['To'] = to_email
        msg['Subject'] = subject
        
        # Add HTML content
        html_body = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; background-color: #f4f4f4; padding: 20px; }}
                .alert-box {{ background-color: #ff4444; color: white; padding: 20px; border-radius: 10px; text-align: center; }}
                .info-box {{ background-color: #ffffff; padding: 20px; border-radius: 10px; margin-top: 20px; box-shadow: 0 2px 5px rgba(0,0,0,0.1); }}
                .vital {{ font-size: 24px; font-weight: bold; color: #28328c; }}
                .button {{ background-color: #28328c; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; display: inline-block; margin-top: 15px; }}
                hr {{ border: none; border-top: 1px solid #eee; margin: 20px 0; }}
                .footer {{ color: #888; font-size: 12px; text-align: center; margin-top: 20px; }}
            </style>
        </head>
        <body>
            <div class="alert-box">
                <h1>🚨 EMERGENCY ALERT</h1>
                <p>LifeShield Health Monitoring System</p>
            </div>
            <div class="info-box">
                {body}
            </div>
            <div style="text-align: center;">
                <a href="https://lifeshield.com/dashboard" class="button">View Dashboard</a>
            </div>
            <hr>
            <div class="footer">
                <p>This is an automated alert from LifeShield Health Monitoring System.</p>
                <p>If you are not the intended recipient, please ignore this message.</p>
            </div>
        </body>
        </html>
        """
        
        msg.attach(MIMEText(html_body, 'html'))
        
        # Send email
        server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        print(f"✅ Email sent to {to_email}")
        return True
    except Exception as e:
        print(f"❌ Email failed: {e}")
        return False

def send_whatsapp_message(phone_number, message):
    """Send WhatsApp notification (using Twilio WhatsApp API)"""
    if not phone_number:
        return False
    
    if TEST_MODE:
        print(f"💬 [TEST WHATSAPP] To: {phone_number}")
        print(f"💬 [TEST WHATSAPP] Message: {message[:200]}...")
        return True
    
    try:
        if TWILIO_AVAILABLE:
            client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
            message = client.messages.create(
                body=message[:1600],
                from_='whatsapp:' + TWILIO_PHONE_NUMBER,
                to='whatsapp:' + phone_number
            )
            print(f"✅ WhatsApp sent to {phone_number}: {message.sid}")
            return True
    except Exception as e:
        print(f"❌ WhatsApp failed: {e}")
    return False

def send_emergency_alerts(belt_id, message, alert_type="GENERAL"):
    """Send SMS/Email/WhatsApp to all guardians of this patient"""
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        # Get patient details
        cursor.execute('SELECT full_name, latitude, longitude, last_bpm, last_spo2, last_temperature FROM ls_patients WHERE belt_id = %s', (belt_id,))
        patient = cursor.fetchone()
        
        if not patient:
            print(f"❌ Patient not found: {belt_id}")
            return False
        
        # Prepare location URL
        location_url = f"https://maps.google.com/?q={patient['latitude']},{patient['longitude']}" if patient and patient.get('latitude') else "Location unavailable"
        
        # Prepare patient vitals info for email (HTML)
        vitals_html = f"""
        <h2>Patient Details:</h2>
        <table style="width: 100%; border-collapse: collapse;">
            <tr style="background-color: #f0f0f0;">
                <th style="padding: 10px; text-align: left;">Parameter</th>
                <th style="padding: 10px; text-align: left;">Value</th>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Patient Name</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;">{patient['full_name']}</td>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Heart Rate</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><span class="vital">{patient['last_bpm'] or '--'}</span> BPM</td>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Oxygen Level (SpO2)</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><span class="vital">{patient['last_spo2'] or '--'}</span> %</td>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Temperature</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><span class="vital">{patient['last_temperature'] or '--'}</span> °F</td>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Location</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><a href="{location_url}">View on Google Maps</a></td>
            </tr>
            <tr>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;"><strong>Time</strong></td>
                <td style="padding: 10px; border-bottom: 1px solid #ddd;">{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</td>
            </tr>
        </table>
        """
        
        # Prepare plain text message for SMS
        vitals_text = f"""
Patient: {patient['full_name']}
Heart Rate: {patient['last_bpm'] or '--'} BPM
Oxygen: {patient['last_spo2'] or '--'}%
Location: {location_url}
Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        """
        
        # Create alert message
        alert_header = f"🚨 LIFESHIELD EMERGENCY ALERT 🚨\n\n{message}\n\n"
        sms_message = alert_header + vitals_text + "\n\nPlease check on the patient immediately!"
        
        # WhatsApp message (shorter)
        whatsapp_message = f"🚨 LIFESHIELD ALERT: {message} for {patient['full_name']}. HR: {patient['last_bpm']} BPM, O2: {patient['last_spo2']}%. Location: {location_url[:60]}..."
        
        # Get all guardians linked to this patient
        cursor.execute('SELECT guardian_name, guardian_email, guardian_phone FROM ls_guardians WHERE linked_belt_id = %s', (belt_id,))
        guardians = cursor.fetchall()
        
        # Get emergency contacts
        cursor.execute('SELECT contact_name, contact_phone FROM ls_contacts WHERE belt_id_ref = %s', (belt_id,))
        emergency_contacts = cursor.fetchall()
        
        print(f"\n{'='*50}")
        print(f"🚨 EMERGENCY ALERT - {alert_type}")
        print(f"Patient: {patient['full_name']} (ID: {belt_id})")
        print(f"Message: {message}")
        print(f"{'='*50}")
        
        # Send to all guardians
        guardian_count = 0
        for guardian in guardians:
            guardian_count += 1
            print(f"\n📢 Sending to Guardian: {guardian['guardian_name']}")
            
            # Send SMS
            if guardian.get('guardian_phone'):
                send_sms(guardian['guardian_phone'], sms_message)
                send_whatsapp_message(guardian['guardian_phone'], whatsapp_message)
            
            # Send Email
            if guardian.get('guardian_email'):
                email_subject = f"🚨 EMERGENCY: {message[:50]} - {patient['full_name']}"
                email_body = f"""
                <div style="background-color: #ff4444; color: white; padding: 15px; border-radius: 10px; text-align: center;">
                    <h1 style="margin: 0;">🚨 EMERGENCY ALERT</h1>
                    <p style="margin: 5px 0 0 0; font-size: 18px;">{message}</p>
                </div>
                {vitals_html}
                <div style="background-color: #fff3cd; padding: 15px; border-radius: 10px; margin-top: 20px;">
                    <p style="margin: 0; color: #856404;"><strong>⚠️ Action Required:</strong> Please check on the patient immediately and take necessary action.</p>
                </div>
                """
                send_email(guardian['guardian_email'], email_subject, email_body)
        
        # Send to emergency contacts
        for contact in emergency_contacts:
            if contact.get('contact_phone'):
                print(f"📢 Sending to Emergency Contact: {contact['contact_name']}")
                send_sms(contact['contact_phone'], sms_message)
                send_whatsapp_message(contact['contact_phone'], whatsapp_message)
        
        print(f"\n✅ Alerts sent to {guardian_count} guardians and {len(emergency_contacts)} emergency contacts")
        print(f"{'='*50}\n")
        return True
        
    except Exception as e:
        print(f"❌ Alert sending error: {e}")
        print(traceback.format_exc())
        return False
    finally:
        cursor.close()

# ==================== DATABASE INITIALIZATION ====================
def init_db():
    """Create tables if they don't exist"""
    cursor = mysql.connection.cursor()
    
    # Create patients table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ls_patients (
            belt_id VARCHAR(50) PRIMARY KEY,
            full_name VARCHAR(100) NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            medical_condition TEXT,
            last_bpm INT DEFAULT 0,
            last_spo2 INT DEFAULT 0,
            last_temperature FLOAT DEFAULT 98.6,
            fall_status INT DEFAULT 0,
            is_emergency INT DEFAULT 0,
            latitude FLOAT DEFAULT NULL,
            longitude FLOAT DEFAULT NULL,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create guardians table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ls_guardians (
            id INT AUTO_INCREMENT PRIMARY KEY,
            guardian_name VARCHAR(100) NOT NULL,
            guardian_email VARCHAR(100) UNIQUE NOT NULL,
            guardian_password VARCHAR(255) NOT NULL,
            guardian_phone VARCHAR(20),
            linked_belt_id VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (linked_belt_id) REFERENCES ls_patients(belt_id) ON DELETE SET NULL
        )
    ''')
    
    # Create contacts table (emergency contacts for patients)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ls_contacts (
            contact_id INT AUTO_INCREMENT PRIMARY KEY,
            belt_id_ref VARCHAR(50) NOT NULL,
            contact_name VARCHAR(100) NOT NULL,
            contact_phone VARCHAR(20) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (belt_id_ref) REFERENCES ls_patients(belt_id) ON DELETE CASCADE
        )
    ''')
    
    # Create vitals history table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ls_vitals (
            id INT AUTO_INCREMENT PRIMARY KEY,
            belt_id_ref VARCHAR(50) NOT NULL,
            bpm INT,
            spo2 INT,
            temperature FLOAT,
            recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (belt_id_ref) REFERENCES ls_patients(belt_id) ON DELETE CASCADE
        )
    ''')
    
    # Create alerts table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ls_alerts (
            alert_id INT AUTO_INCREMENT PRIMARY KEY,
            belt_id_ref VARCHAR(50) NOT NULL,
            alert_type VARCHAR(50),
            message TEXT,
            latitude FLOAT,
            longitude FLOAT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (belt_id_ref) REFERENCES ls_patients(belt_id) ON DELETE CASCADE
        )
    ''')
    
    mysql.connection.commit()
    cursor.close()
    print("✅ Database tables created/verified")

# Call init_db when app starts
with app.app_context():
    try:
        init_db()
    except Exception as e:
        print(f"Database init warning: {e}")

# ==================== HOME ROUTE ====================
@app.route('/')
def index():
    return render_template('index.html')

# ==================== VITALS & SOS LOGIC ====================
@app.route('/update_vitals', methods=['POST'])
def update_vitals():
    """Receive real-time vitals from ESP32 hardware"""
    data = request.get_json()
    b_id = data.get('belt_id')
    bpm = data.get('bpm')
    spo2 = data.get('spo2')
    temperature = data.get('temperature', 98.6)
    is_fallen = data.get('fallen', 0)
    latitude = data.get('latitude')
    longitude = data.get('longitude')
    
    cursor = mysql.connection.cursor()
    alert_triggered = False
    alert_message = ""
    alert_type = ""
    
    try:
        # Update patient current vitals
        cursor.execute('''UPDATE ls_patients
                          SET last_bpm = %s, last_spo2 = %s, last_temperature = %s, 
                              fall_status = %s, latitude = %s, longitude = %s,
                              last_updated = CURRENT_TIMESTAMP
                          WHERE belt_id = %s''', 
                       (bpm, spo2, temperature, is_fallen, latitude, longitude, b_id))
        
        # Insert into vitals history
        cursor.execute('''INSERT INTO ls_vitals (belt_id_ref, bpm, spo2, temperature, recorded_at)
                          VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)''',
                       (b_id, bpm, spo2, temperature))
        
        mysql.connection.commit()
        
        print(f"📊 Vitals received for {b_id}: HR={bpm}, SpO2={spo2}, Fall={is_fallen}")
        
        # ==================== CHECK FOR EMERGENCIES ====================
        
        # 1. FALL DETECTION (Highest Priority)
        if is_fallen == 1:
            alert_message = f"⚠️ FALL DETECTED! Patient has experienced a fall. Immediate attention required!"
            alert_type = "FALL"
            send_emergency_alerts(b_id, alert_message, alert_type)
            alert_triggered = True
            
            # Log alert
            cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                              VALUES (%s, %s, %s, %s, %s)''',
                           (b_id, 'FALL', 'Fall detected by sensor', latitude, longitude))
            mysql.connection.commit()
            print(f"🚨 FALL ALERT triggered for {b_id}")
        
        # 2. CRITICAL OXYGEN (Below 85% - Highest Priority)
        elif spo2 and spo2 < 85 and spo2 > 0:
            alert_message = f"⚠️ CRITICAL OXYGEN ALERT! Oxygen level: {spo2}%. IMMEDIATE MEDICAL ATTENTION REQUIRED!"
            alert_type = "CRITICAL_OXYGEN"
            send_emergency_alerts(b_id, alert_message, alert_type)
            alert_triggered = True
            
            cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                              VALUES (%s, %s, %s, %s, %s)''',
                           (b_id, 'CRITICAL_OXYGEN', f'Oxygen level: {spo2}%', latitude, longitude))
            mysql.connection.commit()
            print(f"🚨 CRITICAL OXYGEN alert for {b_id}: {spo2}%")
        
        # 3. LOW OXYGEN (Below 90%)
        elif spo2 and spo2 < 90 and spo2 > 0:
            alert_message = f"⚠️ LOW OXYGEN ALERT! Oxygen level: {spo2}% (Normal: >94%). Medical attention required!"
            alert_type = "LOW_OXYGEN"
            send_emergency_alerts(b_id, alert_message, alert_type)
            alert_triggered = True
            
            cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                              VALUES (%s, %s, %s, %s, %s)''',
                           (b_id, 'LOW_OXYGEN', f'Oxygen level: {spo2}%', latitude, longitude))
            mysql.connection.commit()
            print(f"🚨 LOW OXYGEN alert for {b_id}: {spo2}%")
        
        # 4. HIGH HEART RATE (Above 100)
        elif bpm and bpm > 100:
            alert_message = f"⚠️ HIGH HEART RATE ALERT! Heart rate: {bpm} BPM (Normal: 60-100). Medical attention may be required."
            alert_type = "HIGH_HR"
            send_emergency_alerts(b_id, alert_message, alert_type)
            alert_triggered = True
            
            cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                              VALUES (%s, %s, %s, %s, %s)''',
                           (b_id, 'HIGH_HEART_RATE', f'Heart rate: {bpm} BPM', latitude, longitude))
            mysql.connection.commit()
            print(f"🚨 HIGH HEART RATE alert for {b_id}: {bpm} BPM")
        
        # 5. LOW HEART RATE (Below 60)
        elif bpm and bpm < 60 and bpm > 0:
            alert_message = f"⚠️ LOW HEART RATE ALERT! Heart rate: {bpm} BPM (Normal: 60-100). Medical attention may be required."
            alert_type = "LOW_HR"
            send_emergency_alerts(b_id, alert_message, alert_type)
            alert_triggered = True
            
            cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                              VALUES (%s, %s, %s, %s, %s)''',
                           (b_id, 'LOW_HEART_RATE', f'Heart rate: {bpm} BPM', latitude, longitude))
            mysql.connection.commit()
            print(f"🚨 LOW HEART RATE alert for {b_id}: {bpm} BPM")
        
        if not alert_triggered:
            print(f"✅ Vitals normal for {b_id}: HR={bpm}, SpO2={spo2}")
        
        return jsonify({
            "status": "success", 
            "message": "Vitals Updated", 
            "alert_triggered": alert_triggered,
            "alert_type": alert_type
        }), 200
        
    except Exception as e:
        print(f"Update Vitals Error: {e}")
        print(traceback.format_exc())
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/trigger_sos', methods=['POST'])
def trigger_sos():
    """Manual SOS trigger from dashboard or hardware button"""
    data = request.get_json()
    b_id = data.get('belt_id')
    reason = data.get('reason', 'Manual SOS Triggered')
    
    cursor = mysql.connection.cursor()
    try:
        # Get current location and patient info
        cursor.execute('SELECT latitude, longitude, full_name FROM ls_patients WHERE belt_id = %s', (b_id,))
        patient_info = cursor.fetchone()
        lat = patient_info[0] if patient_info else None
        lng = patient_info[1] if patient_info else None
        patient_name = patient_info[2] if patient_info else "Patient"
        
        cursor.execute('UPDATE ls_patients SET is_emergency = 1 WHERE belt_id = %s', (b_id,))
        
        # Log alert
        cursor.execute('''INSERT INTO ls_alerts (belt_id_ref, alert_type, message, latitude, longitude)
                          VALUES (%s, %s, %s, %s, %s)''',
                       (b_id, 'MANUAL_SOS', reason, lat, lng))
        mysql.connection.commit()
        
        # Send IMMEDIATE alerts to guardians
        alert_message = f"🚨 MANUAL SOS ALERT from {patient_name}! Reason: {reason}. Immediate attention required!"
        send_emergency_alerts(b_id, alert_message, "MANUAL_SOS")
        
        print(f"🚨 MANUAL SOS triggered for {b_id}: {reason}")
        
        return jsonify({"status": "SOS_SENT", "message": "Emergency alerts sent to all guardians"}), 200
    except Exception as e:
        print(f"SOS Error: {e}")
        print(traceback.format_exc())
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

# ==================== GET VITALS API ====================
@app.route('/get_vitals/<belt_id>', methods=['GET'])
def get_vitals(belt_id):
    """Get current vitals for a patient - used by dashboard for real-time updates"""
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cursor.execute('''SELECT last_bpm as bpm, last_spo2 as spo2, last_temperature as temperature,
                                 fall_status as fallen, is_emergency, latitude, longitude, last_updated,
                                 full_name as patient_name
                          FROM ls_patients WHERE belt_id = %s''', (belt_id,))
        patient = cursor.fetchone()
        
        if patient:
            if patient['bpm'] is None:
                patient['bpm'] = 0
            if patient['spo2'] is None:
                patient['spo2'] = 0
            return jsonify(patient), 200
        else:
            return jsonify({"error": "Patient not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/get_vitals_history/<belt_id>', methods=['GET'])
def get_vitals_history(belt_id):
    """Get vitals history for charts"""
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cursor.execute('''SELECT bpm, spo2, temperature, recorded_at 
                          FROM ls_vitals 
                          WHERE belt_id_ref = %s 
                          ORDER BY recorded_at DESC 
                          LIMIT 100''', (belt_id,))
        history = cursor.fetchall()
        return jsonify(history), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/get_guardians/<belt_id>', methods=['GET'])
def get_guardians(belt_id):
    """Get all guardians/emergency contacts for a patient"""
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cursor.execute('SELECT contact_id, contact_name, contact_phone FROM ls_contacts WHERE belt_id_ref = %s', (belt_id,))
        guardians = cursor.fetchall()
        return jsonify(guardians), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/get_guardian_patients', methods=['GET'])
def get_guardian_patients():
    """Get all patients linked to this guardian"""
    if 'user_id' not in session or session.get('user_type') != 'guardian':
        return jsonify({"error": "Unauthorized"}), 401
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cursor.execute('''SELECT p.belt_id, p.full_name, p.last_bpm, p.last_spo2, 
                                 p.fall_status, p.latitude, p.longitude, p.last_updated
                          FROM ls_patients p
                          WHERE p.belt_id IN (
                              SELECT linked_belt_id FROM ls_guardians 
                              WHERE id = %s AND linked_belt_id IS NOT NULL
                          )''', (session.get('user_id'),))
        patients = cursor.fetchall()
        return jsonify(patients), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

# ==================== REGISTRATION ====================
@app.route('/register/patient', methods=['GET', 'POST'])
def register_patient():
    if request.method == 'POST':
        b_id = request.form.get('patient_id')
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        password = request.form.get('password')
        medical_condition = request.form.get('medical_condition')
        lat = request.form.get('latitude') or 0.0
        long = request.form.get('longitude') or 0.0
        
        print("=" * 50)
        print("PATIENT REGISTRATION")
        print(f"Belt ID: {b_id}")
        print(f"Name: {full_name}")
        print(f"Email: {email}")
        print("=" * 50)
        
        cursor = mysql.connection.cursor()
        try:
            cursor.execute('SELECT belt_id FROM ls_patients WHERE belt_id = %s', (b_id,))
            if cursor.fetchone():
                flash("Belt ID already registered. Please use a different ID.", "danger")
                return redirect(url_for('register_patient'))
            
            cursor.execute('SELECT email FROM ls_patients WHERE email = %s', (email,))
            if cursor.fetchone():
                flash("Email already registered. Please login.", "danger")
                return redirect(url_for('login'))
            
            hashed_pw = generate_password_hash(password)
            
            cursor.execute('''INSERT INTO ls_patients
                           (belt_id, full_name, email, password_hash, medical_condition, latitude, longitude)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)''',
                           (b_id, full_name, email, hashed_pw, medical_condition, lat, long))
            
            rel_names = request.form.getlist('rel_name[]')
            rel_phones = request.form.getlist('rel_phone[]')
            for name, phone in zip(rel_names, rel_phones):
                if name and phone:
                    cursor.execute('''INSERT INTO ls_contacts (belt_id_ref, contact_name, contact_phone)
                                   VALUES (%s, %s, %s)''', (b_id, name, phone))
            
            mysql.connection.commit()
            print("✅ Patient registered successfully!")
            flash("Registration Successful! Please login.", "success")
            return redirect(url_for('login'))
            
        except Exception as e:
            mysql.connection.rollback()
            print(f"❌ PATIENT REGISTRATION ERROR: {e}")
            flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('register_patient'))
        finally:
            cursor.close()
    
    return render_template('register.html')

@app.route('/register/guardian', methods=['GET', 'POST'])
def register_guardian():
    if request.method == 'POST':
        g_name = request.form.get('g_full_name')
        email = request.form.get('g_email')
        password = request.form.get('g_password')
        linked_b_id = request.form.get('g_patient_id')
        phone = request.form.get('g_phone', '')
        
        print("=" * 50)
        print("GUARDIAN REGISTRATION")
        print(f"Name: {g_name}")
        print(f"Email: {email}")
        print(f"Phone: {phone}")
        print(f"Linked Patient ID: {linked_b_id}")
        print("=" * 50)
        
        if not g_name or not email or not password or not phone:
            flash("All fields are required!", "danger")
            return redirect(url_for('register_guardian'))
        
        if len(password) < 6:
            flash("Password must be at least 6 characters long!", "danger")
            return redirect(url_for('register_guardian'))
        
        cursor = mysql.connection.cursor()
        try:
            cursor.execute('SELECT guardian_email FROM ls_guardians WHERE guardian_email = %s', (email,))
            if cursor.fetchone():
                flash("Email already registered. Please login.", "danger")
                return redirect(url_for('login'))
            
            hashed_pw = generate_password_hash(password)
            
            cursor.execute('''INSERT INTO ls_guardians
                           (guardian_name, guardian_email, guardian_password, guardian_phone, linked_belt_id)
                           VALUES (%s, %s, %s, %s, %s)''',
                           (g_name, email, hashed_pw, phone, linked_b_id if linked_b_id else None))
            mysql.connection.commit()
            print("✅ Guardian registered successfully!")
            flash("Guardian Registered Successfully!", "success")
            return redirect(url_for('login'))
        except Exception as e:
            mysql.connection.rollback()
            print(f"❌ GUARDIAN REGISTRATION ERROR: {e}")
            flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('register_guardian'))
        finally:
            cursor.close()
    
    return render_template('register.html')

# ==================== LOGIN & DASHBOARD ====================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        latitude = request.form.get('latitude')
        longitude = request.form.get('longitude')
        
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        
        cursor.execute('SELECT * FROM ls_patients WHERE email = %s', (email,))
        user = cursor.fetchone()
        u_type = 'patient'
        
        if not user:
            cursor.execute('SELECT * FROM ls_guardians WHERE guardian_email = %s', (email,))
            user = cursor.fetchone()
            u_type = 'guardian'
        
        if user:
            stored_pw = user['password_hash'] if u_type == 'patient' else user['guardian_password']
            if check_password_hash(stored_pw, password):
                session['user_type'] = u_type
                session['user_id'] = user['belt_id'] if u_type == 'patient' else user['id']
                session['user_name'] = user['full_name'] if u_type == 'patient' else user['guardian_name']
                session['user_email'] = email
                
                if latitude and longitude and u_type == 'patient':
                    cursor.execute('UPDATE ls_patients SET latitude = %s, longitude = %s WHERE belt_id = %s',
                                 (latitude, longitude, user['belt_id']))
                    mysql.connection.commit()
                
                if u_type == 'guardian':
                    session['linked_belt_id'] = user.get('linked_belt_id')
                
                cursor.close()
                flash(f"Welcome back, {session['user_name']}!", "success")
                return redirect(url_for('dashboard'))
            else:
                flash("Incorrect password.", "danger")
        else:
            flash("User not found. Please register.", "warning")
        
        cursor.close()
    
    return render_template('login.html')

@app.route('/login/google', methods=['POST'])
def google_login():
    data = request.get_json()
    id_token_str = data.get('id_token')
    latitude = data.get('latitude')
    longitude = data.get('longitude')
    
    try:
        google_info = id_token.verify_oauth2_token(
            id_token_str, 
            google_requests.Request(), 
            GOOGLE_CLIENT_ID
        )
        
        email = google_info.get('email')
        name = google_info.get('name')
        
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        
        cursor.execute('SELECT * FROM ls_patients WHERE email = %s', (email,))
        user = cursor.fetchone()
        u_type = 'patient'
        
        if not user:
            cursor.execute('SELECT * FROM ls_guardians WHERE guardian_email = %s', (email,))
            user = cursor.fetchone()
            u_type = 'guardian'
        
        if user:
            session['user_type'] = u_type
            session['user_id'] = user['belt_id'] if u_type == 'patient' else user['id']
            session['user_name'] = user['full_name'] if u_type == 'patient' else user['guardian_name']
            session['user_email'] = email
            
            if latitude and longitude and u_type == 'patient':
                cursor.execute('UPDATE ls_patients SET latitude = %s, longitude = %s WHERE belt_id = %s',
                             (latitude, longitude, user['belt_id']))
                mysql.connection.commit()
            
            if u_type == 'guardian':
                session['linked_belt_id'] = user.get('linked_belt_id')
            
            cursor.close()
            return jsonify({"status": "success", "redirect": url_for('dashboard')}), 200
        else:
            cursor.close()
            return jsonify({"status": "error", "message": "No account found with this Google email. Please register first."}), 404
            
    except Exception as e:
        print(f"Google login error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        flash("Please login to continue.", "warning")
        return redirect(url_for('login'))
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    if session.get('user_type') == 'patient':
        cursor.execute('SELECT * FROM ls_patients WHERE belt_id = %s', (session.get('user_id'),))
        patient_info = cursor.fetchone()
        
        cursor.execute('SELECT contact_id, contact_name, contact_phone FROM ls_contacts WHERE belt_id_ref = %s', (session.get('user_id'),))
        contacts = cursor.fetchall()
        
        cursor.close()
        return render_template('patient_dashboard.html', patient=patient_info, contacts=contacts)
    
    else:
        linked_belt_id = session.get('linked_belt_id')
        if linked_belt_id:
            cursor.execute('SELECT * FROM ls_patients WHERE belt_id = %s', (linked_belt_id,))
            patient_info = cursor.fetchone()
        else:
            patient_info = None
        
        cursor.close()
        return render_template('relative_dashboard.html', patient=patient_info)

@app.route('/add_guardian', methods=['POST'])
def add_guardian():
    if 'user_id' not in session or session.get('user_type') != 'patient':
        return jsonify({"error": "Unauthorized"}), 401
    
    data = request.get_json()
    name = data.get('name')
    phone = data.get('phone')
    
    cursor = mysql.connection.cursor()
    try:
        cursor.execute('''INSERT INTO ls_contacts (belt_id_ref, contact_name, contact_phone)
                       VALUES (%s, %s, %s)''', (session.get('user_id'), name, phone))
        mysql.connection.commit()
        return jsonify({"status": "success"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/remove_guardian/<int:contact_id>', methods=['DELETE'])
def remove_guardian(contact_id):
    if 'user_id' not in session:
        return jsonify({"error": "Unauthorized"}), 401
    
    cursor = mysql.connection.cursor()
    try:
        cursor.execute('DELETE FROM ls_contacts WHERE contact_id = %s AND belt_id_ref = %s', 
                      (contact_id, session.get('user_id')))
        mysql.connection.commit()
        return jsonify({"status": "success"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route('/link_patient', methods=['POST'])
def link_patient():
    if 'user_id' not in session or session.get('user_type') != 'guardian':
        return jsonify({"error": "Unauthorized"}), 401
    
    data = request.get_json()
    belt_id = data.get('belt_id')
    patient_name = data.get('patient_name')
    relation = data.get('relation')
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cursor.execute('SELECT belt_id, full_name FROM ls_patients WHERE belt_id = %s', (belt_id,))
        patient = cursor.fetchone()
        
        if not patient:
            return jsonify({"status": "error", "message": "Patient not found with this Belt ID"}), 404
        
        cursor.execute('UPDATE ls_guardians SET linked_belt_id = %s WHERE id = %s', 
                      (belt_id, session.get('user_id')))
        mysql.connection.commit()
        
        session['linked_belt_id'] = belt_id
        
        return jsonify({"status": "success", "message": f"Successfully linked to {patient['full_name']}"}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        cursor.close()

@app.route('/settings', methods=['GET', 'POST'])
def settings():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    if request.method == 'POST':
        try:
            if session.get('user_type') == 'patient':
                medical_condition = request.form.get('medical_condition')
                cursor.execute('UPDATE ls_patients SET medical_condition = %s WHERE belt_id = %s',
                             (medical_condition, session.get('user_id')))
                flash("Medical condition updated successfully!", "success")
            else:
                phone = request.form.get('phone')
                cursor.execute('UPDATE ls_guardians SET guardian_phone = %s WHERE id = %s',
                             (phone, session.get('user_id')))
                flash("Phone number updated successfully!", "success")
            
            mysql.connection.commit()
        except Exception as e:
            flash(f"Error: {str(e)}", "danger")
        finally:
            cursor.close()
    
    if session.get('user_type') == 'patient':
        cursor.execute('SELECT belt_id, full_name, email, medical_condition FROM ls_patients WHERE belt_id = %s', (session.get('user_id'),))
        user_data = cursor.fetchone()
        
        cursor.execute('SELECT contact_id, contact_name, contact_phone FROM ls_contacts WHERE belt_id_ref = %s', (session.get('user_id'),))
        contacts = cursor.fetchall()
    else:
        cursor.execute('SELECT id, guardian_name, guardian_email, guardian_phone, linked_belt_id FROM ls_guardians WHERE id = %s', (session.get('user_id'),))
        user_data = cursor.fetchone()
        contacts = []
    
    cursor.close()
    return render_template('settings.html', user_data=user_data, contacts=contacts, user_type=session.get('user_type'))

@app.route('/logout')
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for('login'))

# ==================== ERROR HANDLERS ====================
@app.errorhandler(404)
def not_found(error):
    return "Page not found", 404

@app.errorhandler(500)
def internal_error(error):
    return "Internal server error", 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)