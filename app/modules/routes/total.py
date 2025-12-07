from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.roomreservation.models import Reservation
from app.modules.apartmentreservation.models import ApartmentReservation  # Assumant le nom correct du module
from app.modules.pallyreservation.models import PartyHallReservation  # Adjust module name if needed
from datetime import date, datetime
from sqlalchemy import and_, func
import logging

# Assuming added to reservations_bp
count_bp = Blueprint('count', __name__)

@count_bp.route('/daily-reservation-counts', methods=['GET'])
@jwt_required()
def get_daily_reservation_counts():
    """
    Get the number of confirmed reservations for a specific day, broken down by type:
    - room_reservations: Count of room reservations with check_in_date == date and status 'confirmed'
    - apartment_reservations: Count of apartment reservations with check_in_date == date and status 'confirmed'
    - party_hall_reservations: Count of party hall reservations with event_date == date and status 'confirmed'
    - total_reservations: Sum of the above
    
    Query param: date (YYYY-MM-DD, default today)
    Accessible by admins and receptionists.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les statistiques"}), 403

    try:
        # Get hotel_id
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        elif current_user.role == 'receptionist':
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id

        # Get date from query param, default today
        date_str = request.args.get('date', date.today().isoformat())
        try:
            target_date = date.fromisoformat(date_str)
        except ValueError:
            return jsonify({"error": "Format de date invalide: YYYY-MM-DD"}), 400

        # Count room reservations (check_in_date == target_date, confirmed)
        room_count = db.session.query(func.count(Reservation.id)).filter(
            and_(
                Reservation.hotel_id == hotel_id,
                Reservation.check_in_date == target_date,
                Reservation.reservation_status == 'confirmed'
            )
        ).scalar() or 0

        # Count apartment reservations (check_in_date == target_date, confirmed)
        apartment_count = db.session.query(func.count(ApartmentReservation.id)).filter(
            and_(
                ApartmentReservation.hotel_id == hotel_id,
                ApartmentReservation.check_in_date == target_date,
                ApartmentReservation.reservation_status == 'confirmed'
            )
        ).scalar() or 0

        # Count party hall reservations (event_date == target_date, confirmed)
        party_hall_count = db.session.query(func.count(PartyHallReservation.id)).filter(
            and_(
                PartyHallReservation.hotel_id == hotel_id,
                PartyHallReservation.event_date == target_date,
                PartyHallReservation.reservation_status == 'confirmed'
            )
        ).scalar() or 0

        total_count = room_count + apartment_count + party_hall_count

        logging.info(
            f"Daily reservation counts récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"Date: {target_date}, Chambres: {room_count}, Appartements: {apartment_count}, "
            f"Salles de fête: {party_hall_count}, Total: {total_count}"
        )

        return jsonify({
            "message": "Comptes des réservations quotidiennes récupérées avec succès",
            "date": target_date.isoformat(),
            "room_reservations": room_count,
            "apartment_reservations": apartment_count,
            "party_hall_reservations": party_hall_count,
            "total_reservations": total_count
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération daily reservation counts: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des comptes des réservations quotidiennes"}), 500