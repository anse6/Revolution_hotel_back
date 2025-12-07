from app import create_app
from app.extensions import db
from app.modules.chambre.models import Room
from app.modules.auth.models import User, Hotel
import uuid

app = create_app()

with app.app_context():
    # Find an admin user with a hotel
    admin = User.query.filter_by(role='admin').join(Hotel).first()
    if not admin:
        print("No admin with hotel found.")
        exit(1)
    
    hotel_id = admin.hotel.id
    print(f"Using Admin: {admin.email}, Hotel ID: {hotel_id}")
    
    # Test Manual Room Number
    manual_number = f"TEST-{uuid.uuid4().hex[:4]}"
    print(f"Attempting to create room with number: {manual_number}")
    
    room = Room(
        room_number=manual_number,
        room_type="Simple",
        capacity=2,
        price_per_night=100.0,
        hotel_id=hotel_id
    )
    
    try:
        db.session.add(room)
        db.session.commit()
        print(f"Successfully created room with number: {room.room_number}")
        
        # Verify
        fetched_room = Room.query.filter_by(room_number=manual_number).first()
        if fetched_room and fetched_room.room_number == manual_number:
            print("Verification Successful: Room found in DB with correct number.")
        else:
            print("Verification Failed: Room not found or number mismatch.")
            
        # Cleanup
        db.session.delete(room)
        db.session.commit()
        print("Cleanup successful.")
        
    except Exception as e:
        print(f"Error: {e}")
        db.session.rollback()
