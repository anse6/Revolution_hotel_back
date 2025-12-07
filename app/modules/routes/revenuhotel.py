from flask import Blueprint, current_app, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.roomreservation.models import Reservation
from app.modules.apartmentreservation.models import ApartmentReservation
from app.modules.pallyreservation.models import PartyHallReservation  # Assumant que c'est le bon import pour PartyHallReservation
from datetime import datetime

# Ajouter cette route à auth_bp (ou créer un nouveau blueprint admin si préféré)

revenuhotel_bp = Blueprint('revenuhotel', __name__)  

@revenuhotel_bp.route('/hotels/revenues', methods=['GET'])
@jwt_required()
def get_hotels_revenues():
    """
    Endpoint pour récupérer la liste de tous les hôtels avec leurs revenus totaux.
    Les revenus sont calculés en sommant les prix des réservations confirmées et payées
    (statut 'confirmed' et payment_status 'paid' ou 'deposit' pour inclure les acomptes).
    Accessible uniquement au superadmin.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir les revenus des hôtels"}), 403

    try:
        # Récupérer tous les hôtels
        hotels = Hotel.query.all()
        if not hotels:
            return jsonify({"message": "Aucun hôtel trouvé", "hotels": []}), 200

        hotels_with_revenues = []
        for hotel in hotels:
            # Somme des revenus des réservations de chambres
            room_revenue = db.session.query(db.func.sum(Reservation.price)).filter(
                Reservation.hotel_id == hotel.id,
                Reservation.reservation_status == 'confirmed',
                Reservation.payment_status.in_(['paid', 'deposit'])
            ).scalar() or 0

            # Somme des revenus des réservations d'appartements
            apartment_revenue = db.session.query(db.func.sum(ApartmentReservation.price)).filter(
                ApartmentReservation.hotel_id == hotel.id,
                ApartmentReservation.reservation_status == 'confirmed',
                ApartmentReservation.payment_status.in_(['paid', 'deposit'])
            ).scalar() or 0

            # Somme des revenus des réservations de salles de fête
            party_hall_revenue = db.session.query(db.func.sum(PartyHallReservation.price)).filter(
                PartyHallReservation.hotel_id == hotel.id,
                PartyHallReservation.reservation_status == 'confirmed',
                PartyHallReservation.payment_status.in_(['paid', 'deposit'])
            ).scalar() or 0

            # Total des revenus pour cet hôtel
            total_revenue = room_revenue + apartment_revenue + party_hall_revenue

            # Préparer les infos de l'hôtel (similaire à get_hotels)
            logo_url = None
            if hotel.logo:
                from urllib.parse import urlparse
                from flask import url_for
                parsed_url = urlparse(hotel.logo)
                if parsed_url.scheme in ('http', 'https'):
                    logo_url = hotel.logo
                else:
                    filename = hotel.logo
                    if filename.startswith('static/uploads/'):
                        filename = filename[len('static/uploads/'):]
                    logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

            hotels_with_revenues.append({
                "id": hotel.id,
                "name": hotel.name,
                "logo": logo_url,
                "description": hotel.description,
                "country": hotel.country,
                "city": hotel.city,
                "website": hotel.website,
                "address": hotel.address,
                "phone": hotel.phone,
                "number_of_stars": hotel.number_of_stars,
                "admin_id": hotel.admin_id,
                "created_at": hotel.created_at.isoformat() if hotel.created_at else None,
                "admin_name": hotel.admin.name if hotel.admin else None,
                "is_active": getattr(hotel, 'is_active', True),
                "total_revenue": float(total_revenue),  # Convertir en float pour JSON
                "revenue_breakdown": {
                    "rooms": float(room_revenue),
                    "apartments": float(apartment_revenue),
                    "party_halls": float(party_hall_revenue)
                }
            })

        return jsonify({
            "message": "Revenus des hôtels récupérés avec succès",
            "hotels": hotels_with_revenues
        }), 200

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la récupération des revenus des hôtels: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500