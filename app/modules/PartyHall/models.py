
from flask import url_for
from app.extensions import db
from datetime import datetime
from sqlalchemy import func, select


class PartyHall(db.Model):
    __tablename__ = 'party_halls'

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    hall_type = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    price_per_day = db.Column(db.Float, nullable=False)
    

    manual_status = db.Column(db.String(20), default='Disponible')
    
    amenities = db.Column(db.JSON, nullable=True)
    description = db.Column(db.Text, nullable=True)
    images = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)

    hotel = db.relationship('Hotel', backref='party_halls')

    def __init__(self, **kwargs):
        super(PartyHall, self).__init__(**kwargs)
        if not self.reference:
            self.generate_reference()

    def generate_reference(self):
        hotel_prefix = str(self.hotel_id).zfill(3)
        last_hall = PartyHall.query.filter_by(hotel_id=self.hotel_id).order_by(PartyHall.id.desc()).first()
        if last_hall:
            last_number = int(last_hall.reference[len(hotel_prefix) + 3:])
            new_number = last_number + 1
        else:
            new_number = 1
        self.reference = f"{hotel_prefix}HLL{str(new_number).zfill(3)}"

    @property
    def status(self):

        if self.manual_status in ['En préparation', 'En maintenance']:
            return self.manual_status


        from app.modules.pallyreservation.models import PartyHallReservation
        today = datetime.utcnow().date()

        reserved_today = db.session.scalar(
            select(1).where(
                PartyHallReservation.party_hall_id == self.id,
                PartyHallReservation.reservation_status == 'confirmed',
                func.date(PartyHallReservation.event_date) == today
            ).limit(1)
        )
        return "Réservée" if reserved_today else "Disponible"


    @status.setter
    def status(self, value):
     
        if value in ['En préparation', 'En maintenance']:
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
            "reference": self.reference,
            "name": self.name,
            "hall_type": self.hall_type,
            "capacity": self.capacity,
            "price_per_day": self.price_per_day,
            "status": self.status,           
            "manual_status": self.manual_status,
            "amenities": self.amenities or [],
            "description": self.description,
            "images": image_urls,
            "hotel_id": self.hotel_id,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }