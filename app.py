from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import json
import os
from math import radians, sin, cos, sqrt, atan2

app = Flask(__name__)
app.secret_key = 'your-secret-key-123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///medicine.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    address = db.Column(db.String(200))
    lat = db.Column(db.Float, default=0)
    lng = db.Column(db.Float, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Medicine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    quantity = db.Column(db.Integer, default=1)
    description = db.Column(db.String(200))
    for_donation = db.Column(db.Boolean, default=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='medicines')

class Request(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(db.Integer, db.ForeignKey('medicine.id'))
    requester_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    medicine = db.relationship('Medicine', backref='requests')
    requester = db.relationship('User', foreign_keys=[requester_id])
    owner = db.relationship('User', foreign_keys=[owner_id])

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    title = db.Column(db.String(100))
    message = db.Column(db.String(200))
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# Create tables
with app.app_context():
    db.create_all()

# Helper Functions
def calculate_distance(lat1, lng1, lat2, lng2):
    if not all([lat1, lng1, lat2, lng2]):
        return float('inf')
    R = 6371
    lat1, lng1, lat2, lng2 = map(radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlng/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))
    return R * c

def get_expiry_status(days):
    if days < 0:
        return 'expired', 'danger'
    elif days <= 7:
        return 'critical', 'danger'
    elif days <= 30:
        return 'warning', 'warning'
    else:
        return 'good', 'success'

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = generate_password_hash(request.form['password'])
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered!', 'danger')
            return redirect(url_for('register'))
        
        user = User(username=username, email=email, password=password)
        db.session.add(user)
        db.session.commit()
        
        # Get location if provided
        if request.form.get('lat') and request.form.get('lng'):
            user.lat = float(request.form['lat'])
            user.lng = float(request.form['lng'])
            db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form['email']).first()
        if user and check_password_hash(user.password, request.form['password']):
            session['user_id'] = user.id
            session['username'] = user.username
            flash(f'Welcome back, {user.username}!', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid credentials!', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully!', 'info')
    return redirect(url_for('index'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    medicines = Medicine.query.filter_by(user_id=user.id).order_by(Medicine.expiry_date).all()
    
    # Process medicines with expiry info
    for med in medicines:
        days_left = (med.expiry_date - datetime.now().date()).days
        med.status, med.badge = get_expiry_status(days_left)
        med.days_left = days_left
    
    # Get pending requests
    pending_requests = Request.query.filter_by(owner_id=user.id, status='pending').all()
    
    # Check for expiry alerts
    expiring_meds = [m for m in medicines if m.days_left <= 30 and m.days_left > 0]
    
    # Get unread notifications
    notifications = Notification.query.filter_by(user_id=user.id, is_read=False).all()
    
    return render_template('dashboard.html', 
                         user=user, 
                         medicines=medicines,
                         pending_requests=pending_requests,
                         expiring_meds=expiring_meds,
                         notifications=notifications)

@app.route('/add_medicine', methods=['GET', 'POST'])
def add_medicine():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        medicine = Medicine(
            name=request.form['name'],
            expiry_date=datetime.strptime(request.form['expiry_date'], '%Y-%m-%d').date(),
            quantity=int(request.form['quantity']),
            description=request.form.get('description', ''),
            for_donation=bool(request.form.get('for_donation')),
            user_id=session['user_id']
        )
        db.session.add(medicine)
        db.session.commit()
        
        # Create notification if expiring soon
        days_left = (medicine.expiry_date - datetime.now().date()).days
        if days_left <= 30:
            notif = Notification(
                user_id=session['user_id'],
                title='⚠️ Expiry Alert',
                message=f'"{medicine.name}" will expire in {days_left} days!'
            )
            db.session.add(notif)
            db.session.commit()
        
        flash('Medicine added successfully!', 'success')
        return redirect(url_for('dashboard'))
    
    return render_template('add_medicine.html')

@app.route('/medicine/<int:id>/delete')
def delete_medicine(id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    medicine = Medicine.query.get_or_404(id)
    if medicine.user_id == session['user_id']:
        db.session.delete(medicine)
        db.session.commit()
        flash('Medicine deleted!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/medicine/<int:id>/toggle_donation')
def toggle_donation(id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    medicine = Medicine.query.get_or_404(id)
    if medicine.user_id == session['user_id']:
        medicine.for_donation = not medicine.for_donation
        db.session.commit()
        status = 'listed for donation' if medicine.for_donation else 'removed from donation list'
        flash(f'Medicine {status}!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/donations')
def donations():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    # Get all medicines listed for donation, not expired, not owned by current user
    available = Medicine.query.filter(
        Medicine.for_donation == True,
        Medicine.expiry_date > datetime.now().date(),
        Medicine.user_id != user.id
    ).all()
    
    # Calculate distances
    for med in available:
        med.days_left = (med.expiry_date - datetime.now().date()).days
        med.distance = round(calculate_distance(user.lat, user.lng, med.user.lat, med.user.lng), 1)
        med.status, _ = get_expiry_status(med.days_left)
    
    # Sort by distance
    available.sort(key=lambda x: x.distance)
    
    return render_template('donations.html', medicines=available, user=user)

@app.route('/request_medicine/<int:medicine_id>', methods=['POST'])
def request_medicine(medicine_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Please login first'}), 401
    
    medicine = Medicine.query.get_or_404(medicine_id)
    
    # Check if already requested
    existing = Request.query.filter_by(
        medicine_id=medicine_id,
        requester_id=session['user_id'],
        status='pending'
    ).first()
    
    if existing:
        return jsonify({'error': 'Request already sent!'}), 400
    
    request_obj = Request(
        medicine_id=medicine_id,
        requester_id=session['user_id'],
        owner_id=medicine.user_id,
        status='pending'
    )
    db.session.add(request_obj)
    db.session.commit()
    
    # Notify owner
    notif = Notification(
        user_id=medicine.user_id,
        title='📦 New Donation Request',
        message=f'{session["username"]} wants your medicine "{medicine.name}"'
    )
    db.session.add(notif)
    db.session.commit()
    
    return jsonify({'success': 'Request sent successfully!'})

@app.route('/requests')
def requests():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    received = Request.query.filter_by(owner_id=user.id).order_by(Request.created_at.desc()).all()
    sent = Request.query.filter_by(requester_id=user.id).order_by(Request.created_at.desc()).all()
    
    return render_template('requests.html', received=received, sent=sent)

@app.route('/request/<int:id>/<action>')
def handle_request(id, action):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    request_obj = Request.query.get_or_404(id)
    if request_obj.owner_id != session['user_id']:
        flash('Unauthorized!', 'danger')
        return redirect(url_for('requests'))
    
    if action == 'accept':
        request_obj.status = 'accepted'
        medicine = Medicine.query.get(request_obj.medicine_id)
        medicine.for_donation = False  # Remove from listing
        flash('Request accepted! The medicine is now reserved.', 'success')
    elif action == 'reject':
        request_obj.status = 'rejected'
        flash('Request rejected.', 'info')
    
    db.session.commit()
    
    # Notify requester
    notif = Notification(
        user_id=request_obj.requester_id,
        title=f'Request {action}ed',
        message=f'Your request for "{request_obj.medicine.name}" was {action}ed'
    )
    db.session.add(notif)
    db.session.commit()
    
    return redirect(url_for('requests'))

@app.route('/alerts')
def alerts():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    notifications = Notification.query.filter_by(user_id=session['user_id']).order_by(Notification.created_at.desc()).all()
    for notif in notifications:
        notif.is_read = True
    db.session.commit()
    
    return render_template('alerts.html', notifications=notifications)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get(session['user_id'])
    
    if request.method == 'POST':
        user.address = request.form.get('address', '')
        if request.form.get('lat') and request.form.get('lng'):
            user.lat = float(request.form['lat'])
            user.lng = float(request.form['lng'])
        db.session.commit()
        flash('Profile updated!', 'success')
    
    return render_template('profile.html', user=user)

if __name__ == '__main__':
    app.run(debug=True)