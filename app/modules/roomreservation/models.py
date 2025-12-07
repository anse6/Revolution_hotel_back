from app.extensions import db
from datetime import datetime
from app.modules.auth.models import User  # Import User model for user_id reference
from app.modules.auth.models import Hotel  # Import Hotel model for hotel_id reference
from app.modules.chambre.models import Room  # Import Room model for room_id reference

class Reservation(db.Model):
    __tablename__ = 'reservations'
    
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False)
    check_in_date = db.Column(db.DateTime, nullable=False)
    check_out_date = db.Column(db.DateTime, nullable=False)
    price = db.Column(db.Float, nullable=False)
    number_of_people = db.Column(db.Integer, nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)  # always 'cash'
    payment_status = db.Column(db.String(20), nullable=False, default='unpaid')  # paid, unpaid, deposit
    reservation_status = db.Column(db.String(20), nullable=False, default='pending')  # confirmed, pending, canceled
    room_id = db.Column(db.Integer, db.ForeignKey('rooms.id'), nullable=False)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  # Nullable for unauthenticated clients
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    deposit_amount = db.Column(db.Float, nullable=True)
    
    # Relationships
    room = db.relationship('Room', backref='reservations')
    hotel = db.relationship('Hotel', backref='reservations')
    user = db.relationship('User', backref='reservations')
    
    def to_dict(self):
        # Calculer le montant restant si le payment_status est 'deposit'
        remaining_amount = None
        if self.payment_status == 'deposit' and self.deposit_amount is not None:
            remaining_amount = self.price - self.deposit_amount
        
        reservation_dict = {
            'id': self.id,
            'full_name': self.full_name,
            'email': self.email,
            'check_in_date': self.check_in_date.isoformat(),
            'check_out_date': self.check_out_date.isoformat(),
            'price': self.price,
            'number_of_people': self.number_of_people,
            'payment_method': self.payment_method,
            'payment_status': self.payment_status,
            'reservation_status': self.reservation_status,
            'room_id': self.room_id,
            'hotel_id': self.hotel_id,
            'user_id': self.user_id,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'deposit_amount': self.deposit_amount
        }
        
        # Ajouter le montant restant seulement si il y a un dépôt
        if remaining_amount is not None:
            reservation_dict['remaining_amount'] = remaining_amount
            
        return reservation_dict

class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(50), nullable=False)  # e.g., 'reservation', 'payment'
    reservation_id = db.Column(db.Integer, db.ForeignKey('reservations.id'), nullable=True)
    read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    recipient = db.relationship('User', backref='notifications')
    
    def to_dict(self):
        return {
            'id': self.id,
            'recipient_id': self.recipient_id,
            'message': self.message,
            'notification_type': self.notification_type,
            'reservation_id': self.reservation_id,
            'read': self.read,
            'created_at': self.created_at.isoformat()
        }