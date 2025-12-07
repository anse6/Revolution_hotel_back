from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.chambre.models import Room
from app.modules.appartement.models import Apartment
from app.modules.PartyHall.models import PartyHall
from app.modules.roomreservation.models import Reservation
from app.modules.apartmentreservation.models import ApartmentReservation  # Assumant le nom correct du module
from app.modules.pallyreservation.models import PartyHallReservation   # Adjust module name if needed
from datetime import date, timedelta, datetime
import calendar
import logging
from sqlalchemy import and_, func

# Assuming this is added to reservations_bp or a new blueprint
# For example, in reservations.py or a new dashboard.py

def get_periods(granularity: str, num_periods: int, page: int):
    """
    Generate periods list (oldest to newest) based on granularity and page.
    page=0: most recent periods, positive page: future, negative: past.
    """
    periods = []
    today = date.today()
    if granularity == 'jour':
        for i in range(num_periods):
            days_back = num_periods - 1 - i
            d = today - timedelta(days=days_back) + timedelta(days=page * num_periods)
            periods.append({
                'periode': d.isoformat(),
                'debut': d.isoformat(),
                'fin': d.isoformat()
            })
    elif granularity == 'semaine':
        for i in range(num_periods):
            weeks_back = num_periods - 1 - i + page * num_periods
            days_back = weeks_back * 7 + today.weekday()  # To Monday
            week_start = today - timedelta(days=days_back)
            week_end = week_start + timedelta(days=6)
            week_num = week_start.isocalendar().week
            year = week_start.year
            periode = f"{year}-W{week_num:02d}"
            periods.append({
                'periode': periode,
                'debut': week_start.isoformat(),
                'fin': week_end.isoformat()
            })
    elif granularity == 'mois':
        for i in range(num_periods):
            months_back = num_periods - 1 - i + page * num_periods
            y = today.year
            m = today.month - months_back
            while m <= 0:
                m += 12
                y -= 1
            while m > 12:
                m -= 12
                y += 1
            _, last_day = calendar.monthrange(y, m)
            debut = date(y, m, 1)
            fin = date(y, m, last_day)
            periode = f"{y}-{m:02d}"
            periods.append({
                'periode': periode,
                'debut': debut.isoformat(),
                'fin': fin.isoformat()
            })
    elif granularity == 'annee':
        for i in range(num_periods):
            years_back = num_periods - 1 - i + page * num_periods
            y = today.year - years_back
            debut = date(y, 1, 1)
            fin = date(y, 12, 31)
            periode = str(y)
            periods.append({
                'periode': periode,
                'debut': debut.isoformat(),
                'fin': fin.isoformat()
            })
    return periods

def subtract_year(d_str: str) -> str:
    """Subtract one year from date string, adjusting for month length."""
    d = date.fromisoformat(d_str)
    y = d.year - 1
    m = d.month
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day).isoformat()

def get_sum_for_period(model, date_field, hotel_id: int, debut_str: str, fin_str: str):
    """Get sum of prices for reservations in the period."""
    debut = date.fromisoformat(debut_str)
    fin = date.fromisoformat(fin_str)
    end_of_period = fin + timedelta(days=1)
    return db.session.query(func.sum(model.price)).filter(
        and_(
            model.hotel_id == hotel_id,
            model.reservation_status == 'confirmed',
            model.payment_status == 'paid',
            date_field >= debut,
            date_field < end_of_period
        )
    ).scalar() or 0
    

revenu_bp = Blueprint('revenu', __name__)    

@revenu_bp.route('/api/revenue', methods=['GET'])
@jwt_required()
def get_revenue_stats():
    """
    Get revenue statistics filtered by granularity, hebergement type, and page.
    Granularity: jour|semaine|mois|annee
    Hebergement: Tous|chambre|appartement|salle de fete
    Page: int (default 0)
    Returns: RevenusData structure
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les statistiques"}), 403

    # Get hotel_id
    try:
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        elif current_user.role == 'receptionist':
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id
    except Exception as e:
        logging.error(f"Erreur récupération hôtel: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération de l'hôtel"}), 500

    granularity = request.args.get('granularity')
    if granularity not in ['jour', 'semaine', 'mois', 'annee']:
        return jsonify({"error": "Granularité invalide: jour, semaine, mois, annee"}), 400

    hebergement_type = request.args.get('hebergement', 'Tous')
    if hebergement_type not in ['Tous', 'chambre', 'appartement', 'salle de fete']:
        return jsonify({"error": "Type d'hébergement invalide: Tous, chambre, appartement, salle de fete"}), 400

    try:
        page = int(request.args.get('page', 0))
    except ValueError:
        return jsonify({"error": "Page doit être un entier"}), 400

    num_periods = {'jour': 7, 'semaine': 4, 'mois': 12, 'annee': 5}[granularity]
    periods = get_periods(granularity, num_periods, page)

    # Compute montants for current periods
    montants = []
    total = 0
    for p in periods:
        debut_str = p['debut']
        fin_str = p['fin']
        if hebergement_type == 'Tous':
            room_sum = get_sum_for_period(Reservation, Reservation.check_in_date, hotel_id, debut_str, fin_str)
            apt_sum = get_sum_for_period(ApartmentReservation, ApartmentReservation.check_in_date, hotel_id, debut_str, fin_str)
            party_sum = get_sum_for_period(PartyHallReservation, PartyHallReservation.event_date, hotel_id, debut_str, fin_str)
            sum_p = room_sum + apt_sum + party_sum
        elif hebergement_type == 'chambre':
            sum_p = get_sum_for_period(Reservation, Reservation.check_in_date, hotel_id, debut_str, fin_str)
        elif hebergement_type == 'appartement':
            sum_p = get_sum_for_period(ApartmentReservation, ApartmentReservation.check_in_date, hotel_id, debut_str, fin_str)
        elif hebergement_type == 'salle de fete':
            sum_p = get_sum_for_period(PartyHallReservation, PartyHallReservation.event_date, hotel_id, debut_str, fin_str)
        montants.append(sum_p)
        total += sum_p

    # Compute previous total (same periods last year)
    total_prev = 0
    for p in periods:
        prev_debut = subtract_year(p['debut'])
        prev_fin = subtract_year(p['fin'])
        if hebergement_type == 'Tous':
            room_sum = get_sum_for_period(Reservation, Reservation.check_in_date, hotel_id, prev_debut, prev_fin)
            apt_sum = get_sum_for_period(ApartmentReservation, ApartmentReservation.check_in_date, hotel_id, prev_debut, prev_fin)
            party_sum = get_sum_for_period(PartyHallReservation, PartyHallReservation.event_date, hotel_id, prev_debut, prev_fin)
            sum_p = room_sum + apt_sum + party_sum
        elif hebergement_type == 'chambre':
            sum_p = get_sum_for_period(Reservation, Reservation.check_in_date, hotel_id, prev_debut, prev_fin)
        elif hebergement_type == 'appartement':
            sum_p = get_sum_for_period(ApartmentReservation, ApartmentReservation.check_in_date, hotel_id, prev_debut, prev_fin)
        elif hebergement_type == 'salle de fete':
            sum_p = get_sum_for_period(PartyHallReservation, PartyHallReservation.event_date, hotel_id, prev_debut, prev_fin)
        total_prev += sum_p

    variation = round(((total - total_prev) / total_prev * 100) if total_prev > 0 else 0, 1)

    # Build detail
    detail = []
    include_dates = granularity in ['jour', 'semaine']
    for idx, p in enumerate(periods):
        item = {
            'periode': p['periode'],
            'montant_total': int(montants[idx])
        }
        if include_dates:
            item['debut'] = p['debut']
            item['fin'] = p['fin']
        detail.append(item)

    logging.info(
        f"Revenus stats récupérées par {current_user.email} (rôle: {current_user.role}): "
        f"Granularité: {granularity}, Type: {hebergement_type}, Page: {page}, Total: {total}"
    )

    return jsonify({
        "valeur": int(total),
        "variation_percent": variation,
        "granularite": granularity,
        "detail": detail
    }), 200

   