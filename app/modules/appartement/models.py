
from flask import url_for
from app.extensions import db
from datetime import datetime
from sqlalchemy import select


class Apartment(db.Model):
    __tablename__ = 'apartments'
    
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True, nullable=False)
    title = db.Column(db.String(100), nullable=False)
    apartment_type = db.Column(db.String(50), nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    price_per_night = db.Column(db.Float, nullable=False)
    

    manual_status = db.Column(db.String(20), default='Disponible')
    
    amenities = db.Column(db.JSON, nullable=True)
    description = db.Column(db.Text, nullable=True)
    images = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    hotel_id = db.Column(db.Integer, db.ForeignKey('hotels.id'), nullable=False)

    hotel = db.relationship('Hotel', backref='apartments')

    def __init__(self, **kwargs):
        super(Apartment, self).__init__(**kwargs)
        if not self.reference:
            self.generate_reference()

    def generate_reference(self):
        hotel_prefix = str(self.hotel_id).zfill(3)
        last = Apartment.query.filter_by(hotel_id=self.hotel_id).order_by(Apartment.id.desc()).first()
        next_id = (int(last.reference[len(hotel_prefix) + 3:]) + 1) if last else 1
        self.reference = f"{hotel_prefix}APT{str(next_id).zfill(3)}"

    @property
    def status(self):
   
        if self.manual_status in ['En maintenance', 'Hors service']:
            return self.manual_status


        from app.modules.apartmentreservation.models import ApartmentReservation
        now = datetime.utcnow()

        occupied = db.session.scalar(
            select(1).where(
                ApartmentReservation.apartment_id == self.id,
                ApartmentReservation.reservation_status == 'confirmed',
                ApartmentReservation.check_in_date <= now,
                ApartmentReservation.check_out_date > now
            ).limit(1)
        )
        return "Occupé" if occupied else "Disponible"

 
    @status.setter
    def status(self, value):
 
        if value in ['En maintenance', 'Hors service']:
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
            "title": self.title,
            "apartment_type": self.apartment_type,
            "capacity": self.capacity,
            "price_per_night": self.price_per_night,
            "status": self.status,           
            "manual_status": self.manual_status,  
            "amenities": self.amenities or [],
            "description": self.description,
            "images": image_urls,
            "hotel_id": self.hotel_id,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }