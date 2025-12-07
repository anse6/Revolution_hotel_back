from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.PartyHall.models import PartyHall
from .models import PartyHallReservation
from app.modules.roomreservation.models import Notification
from datetime import datetime
import logging

party_hall_reservations_bp = Blueprint('party_hall_reservations', __name__, url_prefix='/api/party-hall-reservations')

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

def check_party_hall_availability(party_hall_id, event_date):
    """Check if a party hall is available for the given date."""
    conflicting_reservations = PartyHallReservation.query.filter(
        PartyHallReservation.party_hall_id == party_hall_id,
        PartyHallReservation.reservation_status != 'canceled',
        PartyHallReservation.event_date == event_date
    ).count()
    return conflicting_reservations == 0

@party_hall_reservations_bp.route('/create', methods=['POST'])
@jwt_required()
def create_party_hall_reservation():
    """Allow authenticated clients, receptionists, or admins to create a party hall reservation."""
    data = request.get_json()
    
    # Required fields
    required_fields = ['full_name', 'email', 'event_date', 'number_of_people', 'party_hall_id']
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Champs manquants: full_name, email, event_date, number_of_people, party_hall_id requis"}), 400

    # Validate data
    try:
        event_date = datetime.fromisoformat(data['event_date'])
        number_of_people = int(data['number_of_people'])
        party_hall_id = int(data['party_hall_id'])
    except ValueError:
        return jsonify({"error": "Format invalide pour event_date ou number_of_people"}), 400


    party_hall = PartyHall.query.get_or_404(party_hall_id)
    hotel = Hotel.query.get_or_404(party_hall.hotel_id)

    if not check_party_hall_availability(party_hall_id, event_date):
        return jsonify({"error": "La salle de fête n'est pas disponible pour la date demandée"}), 400

 
    price = party_hall.price_per_day

    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role not in ['client', 'receptionist', 'admin']:
        return jsonify({"error": "Accès refusé: seul un client, réceptionniste ou admin peut créer une réservation"}), 403
    user_id = current_user.id

    if current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != party_hall.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    if current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != party_hall.hotel_id:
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
      
        reservation_status = 'confirmed' if payment_status == 'paid' else 'pending'

    try:
        reservation = PartyHallReservation(
            full_name=data['full_name'],
            email=data['email'],
            event_date=event_date,
            price=price,
            number_of_people=number_of_people,
            payment_method=payment_method,
            payment_status=payment_status,
            reservation_status=reservation_status,
            party_hall_id=party_hall_id,
            hotel_id=party_hall.hotel_id,
            user_id=user_id,
            deposit_amount=deposit_amount
        )
        db.session.add(reservation)
        db.session.commit()

    
        if (current_user.role in ['client', 'receptionist'] and payment_status == 'deposit'):
            admin = User.query.filter_by(role='admin').join(Hotel).filter(Hotel.id == party_hall.hotel_id, Hotel.admin_id == User.id).first()
            if admin:
                remaining_amount = price - (deposit_amount or 0)
                message = (
                    f"Nouvelle réservation de salle de fête {reservation.id} en attente par {current_user.email} pour {data['full_name']} "
                    f"(email: {data['email']}). Montant payé: {deposit_amount} F CFA. "
                    f"Montant restant: {remaining_amount} F CFA."
                )
                create_notification(admin.id, message, 'party_hall_reservation', reservation.id)

        logging.info(f"Réservation de salle de fête créée: {reservation.id} pour {data['email']} par {current_user.email}")
        return jsonify({
            "message": "Réservation de salle de fête créée avec succès",
            "reservation": reservation.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création réservation de salle de fête: {str(e)}")
        return jsonify({"error": "Erreur lors de la création de la réservation"}), 500

@party_hall_reservations_bp.route('/<int:reservation_id>', methods=['GET'])
@jwt_required()
def get_party_hall_reservation(reservation_id):
    """Retrieve a specific party hall reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = PartyHallReservation.query.get_or_404(reservation_id)
    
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
        logging.info(f"Réservation de salle de fête #{reservation.id} récupérée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation récupérée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        logging.error(f"Erreur récupération réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération de la réservation"}), 500

@party_hall_reservations_bp.route('/<int:reservation_id>/cancel', methods=['PUT'])
@jwt_required()
def cancel_party_hall_reservation(reservation_id):
    """Cancel a party hall reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = PartyHallReservation.query.get_or_404(reservation_id)
    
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
        old_status = reservation.reservation_status
        guest_name = reservation.full_name
        event_date = reservation.event_date.strftime('%Y-%m-%d')
        party_hall = PartyHall.query.get(reservation.party_hall_id)
        
        reservation.reservation_status = 'canceled'
    
        
        db.session.commit()
        
        if current_user.role == 'client':
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            if admin:
                message = (
                    f"Le client {current_user.email} a annulé la réservation de salle de fête #{reservation.id} "
                    f"pour {guest_name} (salle {party_hall.reference if party_hall else 'N/A'}, "
                    f"le {event_date})."
                )
                create_notification(admin.id, message, 'party_hall_reservation', reservation.id)
            
            receptionist = User.query.filter_by(role='receptionist').join(User.admin).join(Hotel).filter(
                Hotel.id == reservation.hotel_id
            ).first()
            if receptionist:
                message = (
                    f"Réservation de salle de fête #{reservation.id} annulée par le client {current_user.email} "
                    f"pour {guest_name} (salle {party_hall.reference if party_hall else 'N/A'})."
                )
                create_notification(receptionist.id, message, 'party_hall_reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation de salle de fête #{reservation.id} pour {guest_name} "
                    f"(salle {party_hall.reference if party_hall else 'N/A'}, le {event_date}) "
                    f"a été annulée par {current_user.role} {current_user.email}."
                )
                create_notification(client.id, message, 'party_hall_reservation', reservation.id)
            
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                if admin:
                    message = (
                        f"Le réceptionniste {current_user.email} a annulé la réservation de salle de fête #{reservation.id} "
                        f"pour {guest_name} (salle {party_hall.reference if party_hall else 'N/A'})."
                    )
                    create_notification(admin.id, message, 'party_hall_reservation', reservation.id)
        
        logging.info(f"Réservation de salle de fête #{reservation.id} annulée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation annulée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur annulation réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de l'annulation de la réservation"}), 500

@party_hall_reservations_bp.route('/<int:reservation_id>/update', methods=['PUT'])
@jwt_required()
def update_party_hall_reservation(reservation_id):
    """Update a party hall reservation."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    reservation = PartyHallReservation.query.get_or_404(reservation_id)
    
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
        changes_made = []
        old_event_date = reservation.event_date
        old_price = reservation.price
        
        if 'event_date' in data:
            new_event_date = datetime.fromisoformat(data['event_date'])
            if new_event_date != reservation.event_date:
                conflicting_reservations = PartyHallReservation.query.filter(
                    PartyHallReservation.party_hall_id == reservation.party_hall_id,
                    PartyHallReservation.id != reservation.id,
                    PartyHallReservation.reservation_status != 'canceled',
                    PartyHallReservation.event_date == new_event_date
                ).count()
                
                if conflicting_reservations > 0:
                    return jsonify({"error": "La salle de fête n'est pas disponible pour la nouvelle date demandée"}), 400
                
                reservation.event_date = new_event_date
                changes_made.append(f"Date modifiée: {old_event_date.strftime('%Y-%m-%d')} → {new_event_date.strftime('%Y-%m-%d')}")
        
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
                
                old_reservation_status = reservation.reservation_status
                if payment_status == 'paid':
                    if reservation.reservation_status != 'confirmed':
                        reservation.reservation_status = 'confirmed'
                        changes_made.append("Réservation confirmée (paiement complet)")
                elif payment_status == 'deposit':
                    reservation.reservation_status = 'pending'
                    if old_reservation_status != 'pending':
                        changes_made.append(f"Statut de réservation: {old_reservation_status} → pending")
            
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
        
        party_hall = PartyHall.query.get(reservation.party_hall_id)
        
        if current_user.role == 'client':
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            if admin:
                message = (
                    f"Le client {current_user.email} a modifié la réservation de salle de fête #{reservation.id} "
                    f"pour {reservation.full_name} (salle {party_hall.reference if party_hall else 'N/A'}). "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(admin.id, message, 'party_hall_reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation de salle de fête #{reservation.id} pour {reservation.full_name} "
                    f"(salle {party_hall.reference if party_hall else 'N/A'}) a été modifiée par "
                    f"{current_user.role} {current_user.email}. "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(client.id, message, 'party_hall_reservation', reservation.id)
            
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                if admin and admin.id != current_user.id:
                    message = (
                        f"Le réceptionniste {current_user.email} a modifié la réservation de salle de fête #{reservation.id} "
                        f"pour {reservation.full_name}. Modifications: {'; '.join(changes_made)}"
                    )
                    create_notification(admin.id, message, 'party_hall_reservation', reservation.id)
        
        logging.info(f"Réservation de salle de fête #{reservation.id} modifiée par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservation mise à jour avec succès",
            "changes": changes_made,
            "reservation": reservation.to_dict()
        }), 200
    
    except ValueError as ve:
        db.session.rollback()
        logging.error(f"Erreur validation réservation de salle de fête #{reservation_id}: {str(ve)}")
        return jsonify({"error": f"Erreur de validation: {str(ve)}"}), 400
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur modification réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la mise à jour de la réservation"}), 500
    
    
    
    
    
    
    
    
    

@party_hall_reservations_bp.route('/<int:reservation_id>/validate', methods=['PUT'])
@jwt_required()
def validate_party_hall_reservation(reservation_id):
    """Allow admins to validate pending party hall reservations with deposit payment."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = PartyHallReservation.query.get_or_404(reservation_id)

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
        reservation.reservation_status = 'confirmed'
        
        # CORRECTION : Mettre à jour le statut de la salle si confirmée
        
        
        db.session.commit()
        
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            party_hall = PartyHall.query.get(reservation.party_hall_id)
            message = (
                f"Votre réservation de salle de fête #{reservation.id} pour {reservation.full_name} "
                f"(salle {party_hall.reference if party_hall else 'N/A'}, le {reservation.event_date.strftime('%Y-%m-%d')}) "
                f"a été validée par l'admin {current_user.email}."
            )
            create_notification(client.id, message, 'party_hall_reservation', reservation.id)
        
        logging.info(f"Réservation de salle de fête #{reservation.id} validée par {current_user.email}")
        return jsonify({
            "message": "Réservation validée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur validation réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors de la validation de la réservation: {str(e)}"}), 500

@party_hall_reservations_bp.route('/<int:reservation_id>/reject', methods=['PUT'])
@jwt_required()
def reject_party_hall_reservation(reservation_id):
    """Allow admins to reject pending party hall reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = PartyHallReservation.query.get_or_404(reservation_id)

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut rejeter"}), 403

    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
    if not admin_hotel or admin_hotel.id != reservation.hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    if reservation.reservation_status != 'pending':
        return jsonify({"error": "La réservation doit être en attente pour être rejetée"}), 400

    try:
        reservation.reservation_status = 'canceled'
        
        # Update party hall status if no active reservations remain
        party_hall = PartyHall.query.get(reservation.party_hall_id)
        
        
        db.session.commit()
        
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            message = (
                f"Votre réservation de salle de fête #{reservation.id} pour {reservation.full_name} "
                f"(salle {party_hall.reference if party_hall else 'N/A'}, le {reservation.event_date.strftime('%Y-%m-%d')}) "
                f"a été rejetée par l'admin {current_user.email}."
            )
            create_notification(client.id, message, 'party_hall_reservation', reservation.id)
        
        logging.info(f"Réservation de salle de fête #{reservation.id} rejetée par {current_user.email}")
        return jsonify({
            "message": "Réservation rejetée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur rejet réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors du rejet de la réservation: {str(e)}"}), 500
    
    
    
    

@party_hall_reservations_bp.route('/<int:reservation_id>/complete-payment', methods=['PUT'])
@jwt_required()
def complete_party_hall_payment(reservation_id):
    """Allow admins or receptionists to mark a party hall reservation as fully paid."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = PartyHallReservation.query.get_or_404(reservation_id)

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
        reservation.payment_status = 'paid'
        reservation.reservation_status = 'confirmed'
        reservation.deposit_amount = None
        
        # Update party hall status to Réservée
        party_hall = PartyHall.query.get(reservation.party_hall_id)
       
        
        db.session.commit()
        
        # Notify client
        client = User.query.get(reservation.user_id)
        if client:
            message = (
                f"Votre réservation de salle de fête #{reservation.id} pour {reservation.full_name} "
                f"(salle {party_hall.reference if party_hall else 'N/A'}, le {reservation.event_date.strftime('%Y-%m-%d')}) "
                f"a été entièrement payée et confirmée par {current_user.role} {current_user.email}."
            )
            create_notification(client.id, message, 'party_hall_reservation', reservation.id)
        
        logging.info(f"Paiement complété pour réservation de salle de fête #{reservation.id} par {current_user.email}")
        return jsonify({
            "message": "Paiement marqué comme complet",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur complétion paiement réservation de salle de fête #{reservation_id}: {str(e)}")
        return jsonify({"error": f"Erreur lors de la complétion du paiement: {str(e)}"}), 500

@party_hall_reservations_bp.route('/hotel/<int:hotel_id>', methods=['GET'])
@jwt_required()
def get_hotel_party_hall_reservations(hotel_id):
    """Allow admins or receptionists to view all party hall reservations for their hotel."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role == 'admin' and current_user.hotel_id != hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    if current_user.role == 'receptionist' and (not current_user.admin or current_user.admin.hotel.id != hotel_id):
        return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"}), 403

    reservations = PartyHallReservation.query.filter_by(hotel_id=hotel_id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200

@party_hall_reservations_bp.route('/user', methods=['GET'])
@jwt_required()
def get_user_party_hall_reservations():
    """Allow clients to view their own party hall reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role != 'client':
        return jsonify({"error": "Accès refusé: seul un client peut voir ses propres réservations"}), 403

    reservations = PartyHallReservation.query.filter_by(user_id=current_user.id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200





@party_hall_reservations_bp.route('/', methods=['GET'])
@jwt_required()
def get_all_party_hall_reservations():
    """
    Règles de visibilité:
    - Admin: voit toutes les réservations de salles de fête de son hôtel (y compris les siennes)
    - Réceptionniste: voit uniquement les réservations de salles de fête faites par les réceptionnistes du même hôtel
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Vérification du rôle
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({
            "error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"
        }), 403

    try:
        # Cas ADMIN
        if current_user.role == 'admin':
            # Trouver l'hôtel associé à l'admin
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({
                    "error": "Accès refusé: l'admin n'est pas associé à un hôtel"
                }), 403

            # L'admin voit toutes les réservations de salles de fête de son hôtel
            reservations = (
                PartyHallReservation.query
                .filter_by(hotel_id=hotel.id)
                .order_by(PartyHallReservation.id.desc())
                .all()
            )

        # Cas RECEPTIONNISTE
        elif current_user.role == 'receptionist':
            # Vérifier l'association à un hôtel via l'admin
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({
                    "error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"
                }), 403

            hotel_id = current_user.admin.hotel.id

            # Le réceptionniste voit uniquement les réservations faites par les réceptionnistes
            reservations = (
                PartyHallReservation.query
                .join(User, PartyHallReservation.user_id == User.id)
                .filter(
                    PartyHallReservation.hotel_id == hotel_id,
                    User.role == 'receptionist'
                )
                .order_by(PartyHallReservation.id.desc())
                .all()
            )

        logging.info(
            f"Réservations de salles de fête récupérées par {current_user.email} "
            f"(rôle: {current_user.role}) - {len(reservations)} trouvées"
        )

        return jsonify([reservation.to_dict() for reservation in reservations]), 200

    except Exception as e:
        logging.error(f"Erreur récupération réservations de salle de fête: {str(e)}")
        return jsonify({
            "error": "Erreur lors de la récupération des réservations"
        }), 500

    
    

@party_hall_reservations_bp.route('/recent', methods=['GET'])
@jwt_required()
def get_recent_party_hall_reservations():
    """Get the 5 most recent party hall reservations for the user's hotel."""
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
        reservations = PartyHallReservation.query.filter_by(
            hotel_id=hotel_id
        ).order_by(
            PartyHallReservation.id.desc()
        ).limit(5).all()

        logging.info(f"5 réservations récentes récupérées par {current_user.email} (rôle: {current_user.role})")
        return jsonify({
            "message": "Réservations récentes récupérées avec succès",
            "count": len(reservations),
            "reservations": [reservation.to_dict() for reservation in reservations]
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération réservations récentes: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des réservations récentes"}), 500   
    
    
    
    
    
    
     
@party_hall_reservations_bp.route('/party-hall-statistics', methods=['GET'])
@jwt_required()
def get_party_hall_statistics():
    """
    Get party hall statistics for the user's hotel: total party halls, occupied party halls, and occupancy rate.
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

        # Compter le nombre total de salles de fête de l'hôtel
        total_party_halls = PartyHall.query.filter_by(hotel_id=hotel_id).count()

        if total_party_halls == 0:
            return jsonify({
                "message": "Statistiques des salles de fête récupérées avec succès",
                "total_party_halls": 0,
                "occupied_party_halls": 0,
                "available_party_halls": 0,
                "occupancy_rate": 0.0,
                "occupancy_percentage": "0.00%"
            }), 200

        # Compter le nombre de salles de fête occupées (avec des réservations actives aujourd'hui)
        today = datetime.utcnow().date()
        
        # ✅ CORRIGÉ : Utiliser func.date() pour extraire la date sans heure
        # Salles avec réservations confirmées pour aujourd'hui
        occupied_party_halls = db.session.query(PartyHall.id).join(PartyHallReservation).filter(
            PartyHall.hotel_id == hotel_id,
            PartyHallReservation.reservation_status == 'confirmed',
            func.date(PartyHallReservation.event_date) == today
        ).distinct().count()

        # Calculer le nombre de salles disponibles
        available_party_halls = total_party_halls - occupied_party_halls

        # Calculer le taux d'occupation (en pourcentage)
        occupancy_rate = (occupied_party_halls / total_party_halls) * 100 if total_party_halls > 0 else 0.0

        logging.info(
            f"Statistiques salles de fête récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"Total: {total_party_halls}, Occupées: {occupied_party_halls}, Taux: {occupancy_rate:.2f}%"
        )

        return jsonify({
            "message": "Statistiques des salles de fête récupérées avec succès",
            "total_party_halls": total_party_halls,
            "occupied_party_halls": occupied_party_halls,
            "available_party_halls": available_party_halls,
            "occupancy_rate": round(occupancy_rate, 2),
            "occupancy_percentage": f"{occupancy_rate:.2f}%"
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération statistiques salles de fête: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des statistiques"}), 500