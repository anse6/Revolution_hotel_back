from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.appartement.models import Apartment
from .models import ApartmentReservation
from app.modules.roomreservation.models import Notification  
from datetime import datetime
import logging

apartment_reservations_bp = Blueprint('apartment_reservations', __name__, url_prefix='/api/apartment-reservations')

def create_notification(recipient_id, message, notification_type, reservation_id=None):
    """Create an internal notification for a user."""
    try:
        notification = Notification(
            recipient_id=recipient_id,
            message=message,
            notification_type=notification_type,
            reservation_id=reservation_id
        )
        db.session.add(notification)
        db.session.commit()
        logging.info(f"Notification créée pour utilisateur {recipient_id}: {message}")
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création notification: {str(e)}")

def check_apartment_availability(apartment_id, check_in_date, check_out_date):
    """Check if an apartment is available for the given dates."""
    conflicting_reservations = ApartmentReservation.query.filter(
        ApartmentReservation.apartment_id == apartment_id,
        ApartmentReservation.reservation_status != 'canceled',
        ApartmentReservation.check_in_date < check_out_date,
        ApartmentReservation.check_out_date > check_in_date
    ).count()
    return conflicting_reservations == 0

# Dans ton fichier apartment_reservations_bp
def update_apartment_status_on_reservation(apartment, new_reservation_status=None, action='none'):
    """
    FONCTION CONSERVÉE POUR COMPATIBILITÉ
    → On ne touche plus au statut ici car il est calculé automatiquement
    """
    # On ne fait plus rien → le @property status s’occupe de tout
    pass

@apartment_reservations_bp.route('/create', methods=['POST'])
@jwt_required()
def create_apartment_reservation():
    """Allow authenticated clients, receptionists, or admins to create an apartment reservation."""
    data = request.get_json()
    
    # Required fields
    required_fields = ['full_name', 'email', 'check_in_date', 'check_out_date', 
                       'number_of_people', 'apartment_id']
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Champs manquants: full_name, email, check_in_date, check_out_date, number_of_people, apartment_id requis"}), 400

    # Validate data
    try:
        check_in_date = datetime.fromisoformat(data['check_in_date'])
        check_out_date = datetime.fromisoformat(data['check_out_date'])
        number_of_people = int(data['number_of_people'])
        apartment_id = int(data['apartment_id'])
    except ValueError:
        return jsonify({"error": "Format invalide pour les dates ou number_of_people"}), 400

    # Check if apartment exists and get hotel
    apartment = Apartment.query.get_or_404(apartment_id)
    hotel = Hotel.query.get_or_404(apartment.hotel_id)

    # Check apartment availability
    if not check_apartment_availability(apartment_id, check_in_date, check_out_date):
        return jsonify({"error": "L'appartement n'est pas disponible pour les dates demandées"}), 400

    # Calculate price (price_per_night * number of nights)
    delta = (check_out_date - check_in_date).days
    if delta <= 0:
        return jsonify({"error": "La date de départ doit être après la date d'arrivée"}), 400
    price = apartment.price_per_night * delta

    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role not in ['client', 'receptionist', 'admin']:
        return jsonify({"error": "Accès refusé: seul un client, réceptionniste ou admin peut créer une réservation"}), 403
    user_id = current_user.id

    if current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != apartment.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    if current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != apartment.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    payment_method = 'cash'
    deposit_amount = None
    payment_status = 'unpaid'
    reservation_status = 'pending'

    if current_user.role == 'client':
        if 'payment_type' not in data:
            return jsonify({"error": "payment_type requis (full ou advance)"}), 400
        payment_type = data['payment_type']
        if payment_type not in ['full', 'advance']:
            return jsonify({"error": "payment_type invalide: full (payé totalement) ou advance (avancé)"}), 400
        if payment_type == 'advance':
            if 'deposit_amount' not in data:
                return jsonify({"error": "deposit_amount requis pour advance"}), 400
            deposit_amount = data['deposit_amount']
            if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= price:
                return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
            payment_status = 'deposit'
            reservation_status = 'pending'
        else:
            payment_status = 'unpaid'
            reservation_status = 'confirmed'
    else:
        payment_status = data.get('payment_status', 'unpaid')
        if payment_status not in ['paid', 'unpaid', 'deposit']:
            return jsonify({"error": "Statut de paiement invalide. Options: paid, unpaid, deposit"}), 400
        if payment_status == 'deposit':
            if 'deposit_amount' not in data:
                return jsonify({"error": "deposit_amount requis pour deposit"}), 400
            deposit_amount = data['deposit_amount']
            if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= price:
                return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
        # On ne vérifie plus le status manuel ici, car il est toujours juste grâce au @property
        reservation_status = 'confirmed' if payment_status == 'paid' else 'pending'

    try:
        reservation = ApartmentReservation(
            full_name=data['full_name'],
            email=data['email'],
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            price=price,
            number_of_people=number_of_people,
            payment_method=payment_method,
            payment_status=payment_status,
            reservation_status=reservation_status,
            apartment_id=apartment_id,
            hotel_id=apartment.hotel_id,
            user_id=user_id,
            deposit_amount=deposit_amount
        )
        db.session.add(reservation)
        db.session.commit()

        

        # Notify admin for client or receptionist reservations with deposit payment
        if (current_user.role in ['client', 'receptionist'] and payment_status == 'deposit'):
            admin = User.query.filter_by(role='admin').join(Hotel).filter(Hotel.id == apartment.hotel_id, Hotel.admin_id == User.id).first()
            if admin:
                remaining_amount = price - (deposit_amount or 0)
                message = (
                    f"Nouvelle réservation d'appartement {reservation.id} en attente par {current_user.email} pour {data['full_name']} "
                    f"(email: {data['email']}). Montant payé: {deposit_amount} F CFA. "
                    f"Montant restant: {remaining_amount} F CFA."
                )
                create_notification(admin.id, message, 'apartment_reservation', reservation.id)

        logging.info(f"Réservation d'appartement créée: {reservation.id} pour {data['email']} par {current_user.email}")
        return jsonify({
            "message": "Réservation d'appartement créée avec succès",
            "reservation": reservation.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création réservation d'appartement: {str(e)}")
        return jsonify({"error": "Erreur lors de la création de la réservation"}), 500

@apartment_reservations_bp.route('/<int:reservation_id>', methods=['GET'])
@jwt_required()
def get_apartment_reservation(reservation_id):
    """Retrieve a specific apartment reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = ApartmentReservation.query.get_or_404(reservation_id)
    
    if current_user.role == 'client':
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez voir que vos propres réservations"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    elif current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    try:
        logging.info(f"Réservation d'appartement #{reservation.id} récupérée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation récupérée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        logging.error(f"Erreur récupération réservation d'appartement #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération de la réservation"}), 500

@apartment_reservations_bp.route('/<int:reservation_id>/cancel', methods=['PUT'])
@jwt_required()
def cancel_apartment_reservation(reservation_id):
    """Cancel an apartment reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = ApartmentReservation.query.get_or_404(reservation_id)
    
    if reservation.reservation_status == 'canceled':
        return jsonify({"error": "Cette réservation est déjà annulée"}), 400
    
    if current_user.role == 'client':
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez annuler que vos propres réservations"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    elif current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    try:
        # Récupérer l'appartement associé
        apartment = Apartment.query.get(reservation.apartment_id)
        if not apartment:
            return jsonify({"error": "Appartement associé non trouvé"}), 404

        old_status = reservation.reservation_status
        guest_name = reservation.full_name
        check_in = reservation.check_in_date.strftime('%Y-%m-%d')
        check_out = reservation.check_out_date.strftime('%Y-%m-%d')
        
        reservation.reservation_status = 'canceled'
        
        db.session.commit()
        
 
        
        if current_user.role == 'client':
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            if admin:
                message = (
                    f"Le client {current_user.email} a annulé la réservation d'appartement #{reservation.id} "
                    f"pour {guest_name} (appartement {apartment.reference if apartment else 'N/A'}, "
                    f"du {check_in} au {check_out})."
                )
                create_notification(admin.id, message, 'apartment_reservation', reservation.id)
            
            receptionist = User.query.filter_by(role='receptionist').join(User.admin).join(Hotel).filter(
                Hotel.id == reservation.hotel_id
            ).first()
            if receptionist:
                message = (
                    f"Réservation d'appartement #{reservation.id} annulée par le client {current_user.email} "
                    f"pour {guest_name} (appartement {apartment.reference if apartment else 'N/A'})."
                )
                create_notification(receptionist.id, message, 'apartment_reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation d'appartement #{reservation.id} pour {guest_name} "
                    f"(appartement {apartment.reference if apartment else 'N/A'}, du {check_in} au {check_out}) "
                    f"a été annulée par {current_user.role} {current_user.email}."
                )
                create_notification(client.id, message, 'apartment_reservation', reservation.id)
            
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                if admin:
                    message = (
                        f"Le réceptionniste {current_user.email} a annulé la réservation d'appartement #{reservation.id} "
                        f"pour {guest_name} (appartement {apartment.reference if apartment else 'N/A'})."
                    )
                    create_notification(admin.id, message, 'apartment_reservation', reservation.id)
        
        logging.info(f"Réservation d'appartement #{reservation.id} annulée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation annulée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur annulation réservation d'appartement #{reservation_id}: {str(e)}")
        
        
        return jsonify({"error": "Erreur lors de l'annulation de la réservation"}), 500

@apartment_reservations_bp.route('/<int:reservation_id>/update', methods=['PUT'])
@jwt_required()
def update_apartment_reservation(reservation_id):
    """Update an apartment reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = ApartmentReservation.query.get_or_404(reservation_id)
    
    if reservation.reservation_status == 'canceled':
        return jsonify({"error": "Impossible de modifier une réservation annulée"}), 400
    
    if current_user.role == 'client':
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez modifier que vos propres réservations"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    elif current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400
    
    try:
        # Récupérer l'appartement associé
        apartment = Apartment.query.get(reservation.apartment_id)
        if not apartment:
            return jsonify({"error": "Appartement associé non trouvé"}), 404

        changes_made = []
        old_check_in = reservation.check_in_date
        old_check_out = reservation.check_out_date
        old_price = reservation.price
        old_reservation_status = reservation.reservation_status
        
        if 'check_in_date' in data or 'check_out_date' in data:
            check_in_date = datetime.fromisoformat(data['check_in_date']) if 'check_in_date' in data else reservation.check_in_date
            check_out_date = datetime.fromisoformat(data['check_out_date']) if 'check_out_date' in data else reservation.check_out_date
            
            if (check_out_date - check_in_date).days <= 0:
                return jsonify({"error": "La date de départ doit être après la date d'arrivée"}), 400
            
            conflicting_reservations = ApartmentReservation.query.filter(
                ApartmentReservation.apartment_id == reservation.apartment_id,
                ApartmentReservation.id != reservation.id,
                ApartmentReservation.reservation_status != 'canceled',
                ApartmentReservation.check_in_date < check_out_date,
                ApartmentReservation.check_out_date > check_in_date
            ).count()
            
            if conflicting_reservations > 0:
                return jsonify({"error": "L'appartement n'est pas disponible pour les nouvelles dates demandées"}), 400
            
            reservation.check_in_date = check_in_date
            reservation.check_out_date = check_out_date
            
            delta = (check_out_date - check_in_date).days
            new_price = apartment.price_per_night * delta
            reservation.price = new_price
            
            changes_made.append(f"Dates modifiées: {check_in_date.strftime('%Y-%m-%d')} au {check_out_date.strftime('%Y-%m-%d')}")
            if new_price != old_price:
                changes_made.append(f"Prix mis à jour: {old_price} → {new_price} F CFA")
        
        if 'full_name' in data:
            old_name = reservation.full_name
            reservation.full_name = data['full_name']
            changes_made.append(f"Nom modifié: {old_name} → {data['full_name']}")
        
        if 'email' in data:
            old_email = reservation.email
            reservation.email = data['email']
            changes_made.append(f"Email modifié: {old_email} → {data['email']}")
        
        if 'number_of_people' in data:
            old_people = reservation.number_of_people
            try:
                new_people = int(data['number_of_people'])
                if new_people <= 0:
                    return jsonify({"error": "Le nombre de personnes doit être supérieur à 0"}), 400
                reservation.number_of_people = new_people
                changes_made.append(f"Nombre de personnes modifié: {old_people} → {new_people}")
            except ValueError:
                return jsonify({"error": "Format invalide pour number_of_people"}), 400
        
        if current_user.role in ['receptionist', 'admin']:
            if 'payment_status' in data:
                payment_status = data['payment_status']
                if payment_status not in ['paid', 'unpaid', 'deposit']:
                    return jsonify({"error": "Statut de paiement invalide. Options: paid, unpaid, deposit"}), 400
                
                old_payment_status = reservation.payment_status
                
                if payment_status == 'deposit':
                    if 'deposit_amount' not in data:
                        return jsonify({"error": "deposit_amount requis pour le statut deposit"}), 400
                    deposit_amount = data['deposit_amount']
                    if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= reservation.price:
                        return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
                    old_deposit = reservation.deposit_amount
                    reservation.deposit_amount = deposit_amount
                    changes_made.append(f"Acompte modifié: {old_deposit or 0} → {deposit_amount} F CFA")
                else:
                    if reservation.deposit_amount:
                        changes_made.append(f"Acompte supprimé: {reservation.deposit_amount} F CFA")
                    reservation.deposit_amount = None
                
                reservation.payment_status = payment_status
                changes_made.append(f"Statut de paiement modifié: {old_payment_status} → {payment_status}")
                
               # Le statut de l'appart est maintenant automatique → on confirme directement si payé
                if payment_status == 'paid':
                    if reservation.reservation_status != 'confirmed':
                        reservation.reservation_status = 'confirmed'
                        changes_made.append("Réservation confirmée (paiement complet)")
                elif payment_status == 'deposit':
                    if reservation.reservation_status != 'pending':
                        reservation.reservation_status = 'pending'
                        changes_made.append("Réservation repassée en attente (acompte)")
        
            elif 'deposit_amount' in data and reservation.payment_status == 'deposit':
                deposit_amount = data['deposit_amount']
                if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= reservation.price:
                    return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
                old_deposit = reservation.deposit_amount
                reservation.deposit_amount = deposit_amount
                changes_made.append(f"Acompte modifié: {old_deposit or 0} → {deposit_amount} F CFA")
        
        if not changes_made:
            return jsonify({"message": "Aucune modification effectuée", "reservation": reservation.to_dict()}), 200
        
        db.session.commit()

        
        if current_user.role == 'client':
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            if admin:
                message = (
                    f"Le client {current_user.email} a modifié la réservation d'appartement #{reservation.id} "
                    f"pour {reservation.full_name} (appartement {apartment.reference if apartment else 'N/A'}). "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(admin.id, message, 'apartment_reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation d'appartement #{reservation.id} pour {reservation.full_name} "
                    f"(appartement {apartment.reference if apartment else 'N/A'}) a été modifiée par "
                    f"{current_user.role} {current_user.email}. "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(client.id, message, 'apartment_reservation', reservation.id)
            
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                if admin and admin.id != current_user.id:
                    message = (
                        f"Le réceptionniste {current_user.email} a modifié la réservation d'appartement #{reservation.id} "
                        f"pour {reservation.full_name}. Modifications: {'; '.join(changes_made)}"
                    )
                    create_notification(admin.id, message, 'apartment_reservation', reservation.id)
        
        logging.info(f"Réservation d'appartement #{reservation.id} modifiée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation mise à jour avec succès",
            "changes": changes_made,
            "reservation": reservation.to_dict()
        }), 200
    
    except ValueError as ve:
        db.session.rollback()
        logging.error(f"Erreur validation réservation d'appartement #{reservation_id}: {str(ve)}")
        return jsonify({"error": f"Erreur de validation: {str(ve)}"}), 400
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur modification réservation d'appartement #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la mise à jour de la réservation"}), 500
    
    
    

@apartment_reservations_bp.route('/<int:reservation_id>/validate', methods=['PUT'])
@jwt_required()
def validate_apartment_reservation(reservation_id):
    """Allow admins to validate pending apartment reservations with deposit payment."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = ApartmentReservation.query.get_or_404(reservation_id)

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut valider"}), 403

    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
    if not admin_hotel or admin_hotel.id != reservation.hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    if reservation.payment_status != 'deposit':
        return jsonify({"error": "La réservation doit être en statut deposit pour être validée"}), 400
    if reservation.reservation_status != 'pending':
        return jsonify({"error": "La réservation doit être en attente pour être validée"}), 400

    try:
        old_status = reservation.reservation_status
        reservation.reservation_status = 'confirmed'
        db.session.commit()
        
        # ✅ NOUVEAU : Mettre à jour le status de l'appartement
        apartment = Apartment.query.get(reservation.apartment_id)
        
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            message = (
                f"Votre réservation d'appartement #{reservation.id} pour {reservation.full_name} "
                f"(appartement {apartment.reference if apartment else 'N/A'}, du {reservation.check_in_date.strftime('%Y-%m-%d')} "
                f"au {reservation.check_out_date.strftime('%Y-%m-%d')}) a été validée par l'admin {current_user.email}."
            )
            create_notification(client.id, message, 'apartment_reservation', reservation.id)
        
        logging.info(f"Réservation d'appartement #{reservation.id} validée par {current_user.email}")
        return jsonify({
            "message": "Réservation validée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur validation réservation d'appartement #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors de la validation de la réservation: {str(e)}"}), 500

@apartment_reservations_bp.route('/<int:reservation_id>/reject', methods=['PUT'])
@jwt_required()
def reject_apartment_reservation(reservation_id):
    """Allow admins to reject pending apartment reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = ApartmentReservation.query.get_or_404(reservation_id)

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut rejeter"}), 403

    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
    if not admin_hotel or admin_hotel.id != reservation.hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    if reservation.reservation_status != 'pending':
        return jsonify({"error": "La réservation doit être en attente pour être rejetée"}), 400

    try:
        # Récupérer l'appartement
        apartment = Apartment.query.get(reservation.apartment_id)
        if not apartment:
            return jsonify({"error": "Appartement associé non trouvé"}), 404

        reservation.reservation_status = 'canceled'
        db.session.commit()
        
       
        
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            message = (
                f"Votre réservation d'appartement #{reservation.id} pour {reservation.full_name} "
                f"(appartement {apartment.reference if apartment else 'N/A'}, du {reservation.check_in_date.strftime('%Y-%m-%d')} "
                f"au {reservation.check_out_date.strftime('%Y-%m-%d')}) a été rejetée par l'admin {current_user.email}."
            )
            create_notification(client.id, message, 'apartment_reservation', reservation.id)
        
        logging.info(f"Réservation d'appartement #{reservation.id} rejetée par {current_user.email}")
        return jsonify({
            "message": "Réservation rejetée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur rejet réservation d'appartement #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors du rejet de la réservation: {str(e)}"}), 500
    
    

@apartment_reservations_bp.route('/<int:reservation_id>/complete-payment', methods=['PUT'])
@jwt_required()
def complete_apartment_payment(reservation_id):
    """Allow admins or receptionists to mark an apartment reservation as fully paid."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = ApartmentReservation.query.get_or_404(reservation_id)

    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first() if current_user.role == 'admin' else None

    if current_user.role == 'admin':
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or not current_user.admin.hotel or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut marquer un paiement comme complet"}), 403

    if reservation.payment_status == 'paid':
        return jsonify({"error": "La réservation est déjà entièrement payée"}), 400

    try:
        old_status = reservation.reservation_status
        reservation.payment_status = 'paid'
        reservation.reservation_status = 'confirmed'
        reservation.deposit_amount = None
        
        db.session.commit()
        
  
        apartment = Apartment.query.get(reservation.apartment_id)
 
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            message = (
                f"Votre réservation d'appartement #{reservation.id} pour {reservation.full_name} "
                f"(appartement {apartment.reference if apartment else 'N/A'}, du {reservation.check_in_date.strftime('%Y-%m-%d')} "
                f"au {reservation.check_out_date.strftime('%Y-%m-%d')}) a été entièrement payée et confirmée "
                f"par {current_user.role} {current_user.email}."
            )
            create_notification(client.id, message, 'apartment_reservation', reservation.id)
        
        logging.info(f"Paiement complété pour réservation d'appartement #{reservation.id} par {current_user.email}")
        return jsonify({
            "message": "Paiement marqué comme complet",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur complétion paiement réservation d'appartement #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors de la complétion du paiement: {str(e)}"}), 500

@apartment_reservations_bp.route('/hotel/<int:hotel_id>', methods=['GET'])
@jwt_required()
def get_hotel_apartment_reservations(hotel_id):
    """Allow admins or receptionists to view all apartment reservations for their hotel."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role == 'admin' and current_user.hotel_id != hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    if current_user.role == 'receptionist' and (not current_user.admin or current_user.admin.hotel.id != hotel_id):
        return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"}), 403

    reservations = ApartmentReservation.query.filter_by(hotel_id=hotel_id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200

@apartment_reservations_bp.route('/user', methods=['GET'])
@jwt_required()
def get_user_apartment_reservations():
    """Allow clients to view their own apartment reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role != 'client':
        return jsonify({"error": "Accès refusé: seul un client peut voir ses propres réservations"}), 403

    reservations = ApartmentReservation.query.filter_by(user_id=current_user.id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200



@apartment_reservations_bp.route('/', methods=['GET'])
@jwt_required()
def get_all_apartment_reservations():
    """
    Règles de visibilité:
    - Admin: voit toutes les réservations d'appartements de son hôtel (y compris les siennes)
    - Réceptionniste: voit uniquement les réservations d'appartements faites par les réceptionnistes de son hôtel
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Vérifier le rôle autorisé
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({
            "error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"
        }), 403

    try:
        # Cas ADMIN
        if current_user.role == 'admin':
            # Trouver l'hôtel associé
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({
                    "error": "Accès refusé: l'admin n'est pas associé à un hôtel"
                }), 403

            # L'admin voit toutes les réservations d'appartements de son hôtel
            reservations = (
                ApartmentReservation.query
                .filter_by(hotel_id=hotel.id)
                .order_by(ApartmentReservation.id.desc())
                .all()
            )

        # Cas RÉCEPTIONNISTE
        elif current_user.role == 'receptionist':
            # Vérifier l'association à un hôtel via son admin
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({
                    "error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"
                }), 403

            hotel_id = current_user.admin.hotel.id

            # Le réceptionniste voit uniquement les réservations d'appartements
            # faites par des réceptionnistes du même hôtel
            reservations = (
                ApartmentReservation.query
                .join(User, ApartmentReservation.user_id == User.id)
                .filter(
                    ApartmentReservation.hotel_id == hotel_id,
                    User.role == 'receptionist'
                )
                .order_by(ApartmentReservation.id.desc())
                .all()
            )

        logging.info(
            f"Réservations d'appartements récupérées par {current_user.email} "
            f"(rôle: {current_user.role}) - {len(reservations)} trouvées"
        )

        return jsonify([reservation.to_dict() for reservation in reservations]), 200

    except Exception as e:
        logging.error(f"Erreur récupération réservations d'appartement: {str(e)}")
        return jsonify({
            "error": "Erreur lors de la récupération des réservations"
        }), 500

    
      
@apartment_reservations_bp.route('/recent', methods=['GET'])
@jwt_required()
def get_recent_apartment_reservations():
    """Get the 5 most recent apartment reservations for the user's hotel."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"}), 403

    try:
        hotel_id = None
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        elif current_user.role == 'receptionist':
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id

        # Get the 5 most recent reservations
        reservations = ApartmentReservation.query.filter_by(
            hotel_id=hotel_id
        ).order_by(
            ApartmentReservation.id.desc()
        ).limit(5).all()

        logging.info(f"5 réservations d'appartement récentes récupérées par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservations récentes récupérées avec succès",
            "count": len(reservations),
            "reservations": [reservation.to_dict() for reservation in reservations]
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération réservations d'appartement récentes: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des réservations récentes"}), 500 
    
    
       
@apartment_reservations_bp.route('/apartment-statistics', methods=['GET'])
@jwt_required()
def get_apartment_statistics():
    """
    Get apartment statistics for the user's hotel: total apartments, occupied apartments, and occupancy rate.
    Only accessible by admins and receptionists.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les statistiques"}), 403

    try:
        hotel_id = None
        
        # Récupérer l'ID de l'hôtel selon le rôle
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        elif current_user.role == 'receptionist':
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id

        # Compter le nombre total d'appartements de l'hôtel
        total_apartments = Apartment.query.filter_by(hotel_id=hotel_id).count()

        if total_apartments == 0:
            return jsonify({
                "message": "Statistiques des appartements récupérées avec succès",
                "total_apartments": 0,
                "occupied_apartments": 0,
                "available_apartments": 0,
                "occupancy_rate": 0.0,
                "occupancy_percentage": "0.00%"
            }), 200

        # Compter le nombre d'appartements occupés (avec des réservations actives aujourd'hui)
        today = datetime.utcnow().date()
        
        # ✅ CORRIGÉ : Utiliser func.date() pour extraire la date sans heure
        # Appartements avec réservations confirmées dont les dates incluent aujourd'hui
        occupied_apartments = db.session.query(Apartment.id).join(ApartmentReservation).filter(
            Apartment.hotel_id == hotel_id,
            ApartmentReservation.reservation_status == 'confirmed',
            func.date(ApartmentReservation.check_in_date) <= today,
            func.date(ApartmentReservation.check_out_date) > today
        ).distinct().count()

        # Calculer le nombre d'appartements disponibles
        available_apartments = total_apartments - occupied_apartments

        # Calculer le taux d'occupation (en pourcentage)
        occupancy_rate = (occupied_apartments / total_apartments) * 100 if total_apartments > 0 else 0.0

        logging.info(
            f"Statistiques appartements récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"Total: {total_apartments}, Occupés: {occupied_apartments}, Taux: {occupancy_rate:.2f}%"
        )

        return jsonify({
            "message": "Statistiques des appartements récupérées avec succès",
            "total_apartments": total_apartments,
            "occupied_apartments": occupied_apartments,
            "available_apartments": available_apartments,
            "occupancy_rate": round(occupancy_rate, 2),
            "occupancy_percentage": f"{occupancy_rate:.2f}%"
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération statistiques appartements: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des statistiques"}), 500