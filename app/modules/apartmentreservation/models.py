from app.extensions import db
from datetime import datetime
from app.modules.auth.models import User, Hotel
from app.modules.appartement.models import Apartment

class ApartmentReservation(db.Model):
    __tablename__ = 'apartment_reservations'
    
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False)
    check_in_date = db.Column(db.DateTime, nullable=False)
    check_out_date = db.Column(db.DateTime, nullable=False)
    price = db.Column(db.Float, nullable=False)
    number_of_people = db.Column(db.Integer, nullable=False)
    payment_method = db.Column(db.String(20), nullable=False, default='cash')
    payment_status = db.Column(db.String(20), nullable=False, default='unpaid')  
    reservation_status = db.Column(db.String(20), nullable=False, default='pending')  
    apartment_id = db.Column(db.Integer, db.ForeignKey('apartments.id'), nullable=False)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    deposit_amount = db.Column(db.Float, nullable=True)
    
   
    apartment = db.relationship('Apartment', backref='reservations')
    hotel = db.relationship('Hotel', backref='apartment_reservations')
    user = db.relationship('User', backref='apartment_reservations')
    
    def to_dict(self):
       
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
            'apartment_id': self.apartment_id,
            'hotel_id': self.hotel_id,
            'user_id': self.user_id,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat(),
            'deposit_amount': self.deposit_amount
        }
        
        if remaining_amount is not None:
            reservation_dict['remaining_amount'] = remaining_amount
            
        return reservation_dict