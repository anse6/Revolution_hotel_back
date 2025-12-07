# app/modules/chambre/models.py
from flask import url_for
from app.extensions import db
from datetime import datetime
from sqlalchemy import select

class Room(db.Model):
    __tablename__ = 'rooms'
    
    id = db.Column(db.Integer, primary_key=True)
    room_number = db.Column(db.String(10), unique=True, nullable=False)
    room_type = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    price_per_night = db.Column(db.Float, nullable=False)
    
    manual_status = db.Column(db.String(20), default='Disponible')
    
    amenities = db.Column(db.JSON, nullable=True)
    description = db.Column(db.Text, nullable=True)
    images = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)
    surface = db.Column(db.Float, nullable=True)
    bedType = db.Column(db.String(50), nullable=True)
    
    hotel = db.relationship('Hotel', backref='rooms')

    def __init__(self, **kwargs):
        super(Room, self).__init__(**kwargs)
        if not self.room_number:
            self.generate_room_number()

    def generate_room_number(self):
        hotel_prefix = str(self.hotel_id).zfill(3)
        last_room = Room.query.filter_by(hotel_id=self.hotel_id).order_by(Room.id.desc()).first()
        if last_room:
            last_number = int(last_room.room_number[len(hotel_prefix):])
            new_number = last_number + 1
        else:
            new_number = 1
        self.room_number = f"{hotel_prefix}{str(new_number).zfill(3)}"

    @property
    def status(self):
        if self.manual_status in ['En nettoyage', 'En maintenance']:
            return self.manual_status

        from app.modules.roomreservation.models import Reservation
        now = datetime.utcnow()

        occupied = db.session.scalar(
            select(1).where(
                Reservation.room_id == self.id,
                Reservation.reservation_status == 'confirmed',
                Reservation.check_in_date <= now,
                Reservation.check_out_date > now
            ).limit(1)
        )
        return "Occupée" if occupied else "Disponible"

    @status.setter
    def status(self, value):
        if value in ['En nettoyage', 'En maintenance']:
            self.manual_status = value

    def to_dict(self):
        image_urls = []
        if self.images:
            for image in self.images:
                if image.startswith('http'):
                    image_urls.append(image)
                else:
                    filename = image.split('/')[-1] if '/' in image else image
                    image_urls.append(url_for('static', filename=f'uploads/{filename}', _external=True))

        return {
            "id": self.id,
            "room_number": self.room_number,
            "room_type": self.room_type,
            "capacity": self.capacity,
            "price_per_night": self.price_per_night,
            "status": self.status,           
            "manual_status": self.manual_status,
            "amenities": self.amenities or [],
            "description": self.description,
            "images": image_urls,
            "hotel_id": self.hotel_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "surface": self.surface,
            "bedType": self.bedType
        }