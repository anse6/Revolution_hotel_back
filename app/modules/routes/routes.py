from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.chambre.models import Room
from app.modules.appartement.models import Apartment
from app.modules.PartyHall.models import PartyHall
from app.modules.roomreservation.models import Reservation
from app.modules.apartmentreservation.models import ApartmentReservation  # Assumant le nom correct du module
from app.modules.pallyreservation.models import PartyHallReservation  # Assumant le nom correct du module
from datetime import datetime, date
import logging


dashboard_bp = Blueprint('dashboard', __name__)

@dashboard_bp.route('/api/hotel-dashboard', methods=['GET'])
@jwt_required()
def get_hotel_dashboard():
    """
    Récupère les statistiques du dashboard pour l'hôtel de l'utilisateur :
    - Revenu d'aujourd'hui
    - Nombre d'arrivées aujourd'hui
    - Nombre de départs aujourd'hui
    - Taux de remplissage global
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les statistiques du dashboard"}), 403

    try:
        hotel_id = None

        # Identifier l'hôtel de l'utilisateur
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        elif current_user.role == 'receptionist':
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id

        today = date.today()

        # 1. Revenu d'aujourd'hui (F CFA)
        today_revenue = db.session.query(
            db.func.sum(Reservation.price) + db.func.sum(ApartmentReservation.price)
        ).filter(
            db.or_(
                db.and_(
                    Reservation.hotel_id == hotel_id,
                    Reservation.check_in_date == today,
                    Reservation.reservation_status == 'confirmed',
                    Reservation.payment_status == 'paid'
                ),
                db.and_(
                    ApartmentReservation.hotel_id == hotel_id,
                    ApartmentReservation.check_in_date == today,
                    ApartmentReservation.reservation_status == 'confirmed',
                    ApartmentReservation.payment_status == 'paid'
                )
            )
        ).scalar() or 0

        # 2. Arrivées du jour
        arrivals_today = db.session.query(
            db.func.count(Reservation.id) + db.func.count(ApartmentReservation.id)
        ).filter(
            db.or_(
                db.and_(
                    Reservation.hotel_id == hotel_id,
                    Reservation.check_in_date == today,
                    Reservation.reservation_status == 'confirmed'
                ),
                db.and_(
                    ApartmentReservation.hotel_id == hotel_id,
                    ApartmentReservation.check_in_date == today,
                    ApartmentReservation.reservation_status == 'confirmed'
                )
            )
        ).scalar() or 0

        # 3. Départs du jour
        departures_today = db.session.query(
            db.func.count(Reservation.id) + db.func.count(ApartmentReservation.id)
        ).filter(
            db.or_(
                db.and_(
                    Reservation.hotel_id == hotel_id,
                    Reservation.check_out_date == today,
                    Reservation.reservation_status == 'confirmed'
                ),
                db.and_(
                    ApartmentReservation.hotel_id == hotel_id,
                    ApartmentReservation.check_out_date == today,
                    ApartmentReservation.reservation_status == 'confirmed'
                )
            )
        ).scalar() or 0

        # 4. Taux de remplissage
        total_rooms_apartments = (
            Room.query.filter_by(hotel_id=hotel_id).count()
            + Apartment.query.filter_by(hotel_id=hotel_id).count()
        )

        if total_rooms_apartments == 0:
            occupancy_rate = 0.0
        else:
            occupied_rooms_apartments = db.session.query(
                db.func.count(Room.id.distinct()) + db.func.count(Apartment.id.distinct())
            ).filter(
                db.or_(
                    db.and_(
                        Room.id == Reservation.room_id,
                        Reservation.hotel_id == hotel_id,
                        Reservation.reservation_status == 'confirmed',
                        Reservation.check_in_date <= today,
                        Reservation.check_out_date > today
                    ),
                    db.and_(
                        Apartment.id == ApartmentReservation.apartment_id,
                        ApartmentReservation.hotel_id == hotel_id,
                        ApartmentReservation.reservation_status == 'confirmed',
                        ApartmentReservation.check_in_date <= today,
                        ApartmentReservation.check_out_date > today
                    )
                )
            ).scalar() or 0

            occupancy_rate = (occupied_rooms_apartments / total_rooms_apartments) * 100

        logging.info(
            f"Dashboard hôtel récupéré par {current_user.email} ({current_user.role}) "
            f"=> Revenu: {today_revenue} F CFA | Arrivées: {arrivals_today} | "
            f"Départs: {departures_today} | Taux: {occupancy_rate:.2f}%"
        )

        return jsonify({
            "message": "Statistiques du dashboard récupérées avec succès",
            "today_revenue_cfa": int(today_revenue),
            "arrivals_today": arrivals_today,
            "departures_today": departures_today,
            "occupancy_rate": round(occupancy_rate, 2),
            "occupancy_percentage": f"{occupancy_rate:.2f}%"
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération dashboard hôtel: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des statistiques du dashboard"}), 500
