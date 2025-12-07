from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.modules.auth.models import User
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import calendar

# Blueprint
user_bp = Blueprint('user', __name__)

@user_bp.route('/api/user-connections', methods=['GET'])
@jwt_required()
def get_user_connections():
    """
    📊 Statistiques de connexions utilisateurs
    ------------------------------------------------------
    Params :
      - granularity: jour|semaine|mois|annee (défaut: mois)
      - page: index de pagination (défaut: 0)
      - limit: nombre d’éléments (défaut: auto selon granularité)
    
    ⚙️  Conditions :
      - Accessible uniquement au superadmin.
      - Utilise created_at comme proxy d’activité si last_login non présent.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    # Vérification d’accès
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir les statistiques"}), 403

    granularity = request.args.get('granularity', 'mois')
    page = int(request.args.get('page', 0))
    limit = int(request.args.get('limit', 12 if granularity in ['mois', 'annee'] else 7 if granularity == 'semaine' else 30))

    if granularity not in ['jour', 'semaine', 'mois', 'annee']:
        return jsonify({"error": "Granularité invalide: choisir parmi jour, semaine, mois, annee"}), 400

    try:
        # Si pas de champ last_login, on prend created_at comme proxy
        users = User.query.filter(User.is_active == True).all()
        if not users:
            return jsonify({
                "valeur": 0,
                "variation_percent": 0.0,
                "granularite": granularity,
                "detail": []
            }), 200

        # Dates de référence
        reference_dates = [user.created_at for user in users if user.created_at]

        # Valeur globale
        total_users = len(reference_dates)

        # Comparaison avec la période précédente (approximative sur 30 jours)
        period_now = datetime.utcnow() - timedelta(days=30)
        period_before = datetime.utcnow() - timedelta(days=60)
        now_count = User.query.filter(User.created_at >= period_now).count()
        before_count = User.query.filter(User.created_at.between(period_before, period_now)).count()
        variation_percent = ((now_count - before_count) / before_count * 100) if before_count > 0 else 0.0

        detail = []
        today = datetime.utcnow().date()
        offset = page * limit

        # ----------------------------- JOUR -----------------------------
        if granularity == 'jour':
            start_date = today - timedelta(days=limit + offset)
            for i in range(limit):
                current_day = start_date + timedelta(days=i)
                count = sum(1 for d in reference_dates if d.date() == current_day)
                detail.append({
                    "periode": current_day.strftime("%Y-%m-%d"),
                    "count": count,
                    "debut": current_day.strftime("%Y-%m-%d"),
                    "fin": current_day.strftime("%Y-%m-%d")
                })

        # ----------------------------- SEMAINE -----------------------------
        elif granularity == 'semaine':
            start_week = today - timedelta(weeks=limit + offset)
            for i in range(limit):
                week_start = start_week + timedelta(weeks=i)
                week_end = week_start + timedelta(days=6)
                count = sum(1 for d in reference_dates if week_start <= d.date() <= week_end)
                detail.append({
                    "periode": f"{week_start.strftime('%Y')}-W{week_start.strftime('%U')}",
                    "count": count,
                    "debut": week_start.strftime("%Y-%m-%d"),
                    "fin": week_end.strftime("%Y-%m-%d")
                })

        # ----------------------------- MOIS -----------------------------
        elif granularity == 'mois':
            start_month = today.replace(day=1) - relativedelta(months=limit + offset)
            for i in range(limit):
                month_start = start_month + relativedelta(months=i)
                _, last_day = calendar.monthrange(month_start.year, month_start.month)
                month_end = month_start.replace(day=last_day)
                count = sum(1 for d in reference_dates if month_start <= d.date() <= month_end)
                detail.append({
                    "periode": month_start.strftime("%Y-%m"),
                    "count": count,
                    "debut": month_start.strftime("%Y-%m-%d"),
                    "fin": month_end.strftime("%Y-%m-%d")
                })

        # ----------------------------- ANNÉE -----------------------------
        elif granularity == 'annee':
            start_year = today.replace(month=1, day=1) - relativedelta(years=limit + offset)
            for i in range(limit):
                year_start = start_year + relativedelta(years=i)
                year_end = year_start.replace(month=12, day=31)
                count = sum(1 for d in reference_dates if year_start <= d.date() <= year_end)
                detail.append({
                    "periode": str(year_start.year),
                    "count": count,
                    "debut": year_start.strftime("%Y-%m-%d"),
                    "fin": year_end.strftime("%Y-%m-%d")
                })

        current_app.logger.info(f"📈 Statistiques calculées pour {granularity} ({len(detail)} périodes)")

        return jsonify({
            "valeur": total_users,
            "variation_percent": round(variation_percent, 1),
            "granularite": granularity,
            "detail": detail
        }), 200

    except Exception as e:
        current_app.logger.error(f"Erreur lors du calcul des stats connexions: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500
