from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.roomreservation.models import Reservation
from app.modules.apartmentreservation.models import ApartmentReservation  # Assumant le nom correct du module
from app.modules.pallyreservation.models import PartyHallReservation   # Adjust if needed
from sqlalchemy import and_, func
import logging

# Assuming added to reservations_bp

paiement_bp = Blueprint('paiement', __name__) 

@paiement_bp.route('/api/payment-stats', methods=['GET'])
@jwt_required()
def get_payment_stats():
    """
    Get payment statistics for the hotel: percentage of fully paid vs partially paid (deposit)
    among confirmed reservations with some payment (paid or deposit).
    Aggregates rooms, apartments, and party halls.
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

        # Query counts for confirmed reservations with payment (paid or deposit)
        # Rooms
        room_paid = db.session.query(func.count(Reservation.id)).filter(
            and_(
                Reservation.hotel_id == hotel_id,
                Reservation.reservation_status == 'confirmed',
                Reservation.payment_status == 'paid'
            )
        ).scalar() or 0

        room_deposit = db.session.query(func.count(Reservation.id)).filter(
            and_(
                Reservation.hotel_id == hotel_id,
                Reservation.reservation_status == 'confirmed',
                Reservation.payment_status == 'deposit'
            )
        ).scalar() or 0

        # Apartments
        apt_paid = db.session.query(func.count(ApartmentReservation.id)).filter(
            and_(
                ApartmentReservation.hotel_id == hotel_id,
                ApartmentReservation.reservation_status == 'confirmed',
                ApartmentReservation.payment_status == 'paid'
            )
        ).scalar() or 0

        apt_deposite = db.session.query(func.count(ApartmentReservation.id)).filter(
            and_(
                ApartmentReservation.hotel_id == hotel_id,
                ApartmentReservation.reservation_status == 'confirmed',
                ApartmentReservation.payment_status == 'deposit'
            )
        ).scalar() or 0

        # Party Halls
        party_paid = db.session.query(func.count(PartyHallReservation.id)).filter(
            and_(
                PartyHallReservation.hotel_id == hotel_id,
                PartyHallReservation.reservation_status == 'confirmed',
                PartyHallReservation.payment_status == 'paid'
            )
        ).scalar() or 0

        party_deposit = db.session.query(func.count(PartyHallReservation.id)).filter(
            and_(
                PartyHallReservation.hotel_id == hotel_id,
                PartyHallReservation.reservation_status == 'confirmed',
                PartyHallReservation.payment_status == 'deposit'
            )
        ).scalar() or 0

        # Totals
        total_paid = room_paid + apt_paid + party_paid
        total_deposit = room_deposit + apt_deposite + party_deposit
        grand_total = total_paid + total_deposit

        if grand_total == 0:
            paid_percent = 0
            deposit_percent = 0
        else:
            paid_percent = round((total_paid / grand_total) * 100, 1)
            deposit_percent = round((total_deposit / grand_total) * 100, 1)

        payment_stats = [
            {
                "label": "Payé",
                "value": paid_percent,
                "color": "bg-purple-400"
            },
            {
                "label": "Partiellement payé",
                "value": deposit_percent,
                "color": "bg-yellow-200"
            }
        ]

        logging.info(
            f"Payment stats récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"Payé: {paid_percent}%, Partiellement: {deposit_percent}% (Total: {grand_total})"
        )

        return jsonify({
            "message": "Statistiques de paiements récupérées avec succès",
            "payment_stats": payment_stats
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération payment stats: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des statistiques de paiements"}), 500