from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func
from app.extensions import db
from app.modules.auth.models import User, Hotel
from app.modules.apartmentreservation.models import ApartmentReservation 
from app.modules.pallyreservation.models import PartyHallReservation 
from app.modules.chambre.models import Room

from .models import Reservation, Notification
from datetime import datetime
import logging

reservations_bp = Blueprint('reservations', __name__, url_prefix='/api/reservations')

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

def check_room_availability(room_id, check_in_date, check_out_date):
    """Check if a room is available for the given dates."""
    conflicting_reservations = Reservation.query.filter(
        Reservation.room_id == room_id,
        Reservation.reservation_status != 'canceled',
        Reservation.check_in_date < check_out_date,
        Reservation.check_out_date > check_in_date
    ).count()
    return conflicting_reservations == 0

def update_room_status_on_reservation(room, new_reservation_status=None, action='none'):
    """FONCTION CONSERVÉE POUR COMPATIBILITÉ → plus rien à faire"""
    pass

@reservations_bp.route('/create', methods=['POST'])
@jwt_required()
def create_reservation():
    """Allow authenticated clients, receptionists, or admins to create a reservation."""
    data = request.get_json()
    
    # Required fields
    required_fields = ['full_name', 'email', 'check_in_date', 'check_out_date', 
                       'number_of_people', 'room_id']
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Champs manquants: full_name, email, check_in_date, check_out_date, number_of_people, room_id requis"}), 400

    # Validate data
    try:
        check_in_date = datetime.fromisoformat(data['check_in_date'])
        check_out_date = datetime.fromisoformat(data['check_out_date'])
        number_of_people = int(data['number_of_people'])
        room_id = int(data['room_id'])
    except ValueError:
        return jsonify({"error": "Format invalide pour les dates ou number_of_people"}), 400

    # Check if room exists and get hotel
    room = Room.query.get_or_404(room_id)
    hotel = Hotel.query.get_or_404(room.hotel_id)

    # Check room availability
    if not check_room_availability(room_id, check_in_date, check_out_date):
        return jsonify({"error": "La chambre n'est pas disponible pour les dates demandées"}), 400

    # Calculate price (price_per_night * number of nights)
    delta = (check_out_date - check_in_date).days
    if delta <= 0:
        return jsonify({"error": "La date de départ doit être après la date d'arrivée"}), 400
    price = room.price_per_night * delta

    # Determine user and payment status
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role not in ['client', 'receptionist', 'admin']:
        return jsonify({"error": "Accès refusé: seul un client, réceptionniste ou admin peut créer une réservation"}), 403
    user_id = current_user.id

    # Verify receptionist or admin belongs to the hotel
    if current_user.role == 'receptionist':
        if not current_user.admin or current_user.admin.hotel.id != room.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403

    if current_user.role == 'admin':
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != room.hotel_id:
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
        # For receptionists or admins
        payment_status = data.get('payment_status', 'unpaid')
        if payment_status not in ['paid', 'unpaid', 'deposit']:
            return jsonify({"error": "Statut de paiement invalide. Options: paid, unpaid, deposit"}), 400
        if payment_status == 'deposit':
            if 'deposit_amount' not in data:
                return jsonify({"error": "deposit_amount requis pour deposit"}), 400
            deposit_amount = data['deposit_amount']
            if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= price:
                return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
        reservation_status = 'confirmed' if payment_status == 'paid' and room.status == 'Disponible' else 'pending'

    try:
        reservation = Reservation(
            full_name=data['full_name'],
            email=data['email'],
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            price=price,
            number_of_people=number_of_people,
            payment_method=payment_method,
            payment_status=payment_status,
            reservation_status=reservation_status,
            room_id=room_id,
            hotel_id=room.hotel_id,
            user_id=user_id,
            deposit_amount=deposit_amount
        )
        db.session.add(reservation)
        db.session.commit()

   

        # Notify admin only for client or receptionist reservations with advance payment
        if (current_user.role in ['client', 'receptionist'] and payment_status == 'deposit'):
            admin = User.query.filter_by(role='admin').join(Hotel).filter(Hotel.id == room.hotel_id, Hotel.admin_id == User.id).first()
            if admin:
                remaining_amount = price - (deposit_amount or 0)
                message = (
                    f"Nouvelle réservation {reservation.id} en attente par {current_user.email} pour {data['full_name']} "
                    f"(email: {data['email']}). Montant payé: {deposit_amount} F CFA. "
                    f"Montant restant: {remaining_amount} F CFA."
                )
                create_notification(admin.id, message, 'reservation', reservation.id)

        logging.info(f"Réservation créée: {reservation.id} pour {data['email']} par {current_user.email}")
        return jsonify({
            "message": "Réservation créée avec succès",
            "reservation": reservation.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création réservation: {str(e)}")
        return jsonify({"error": "Erreur lors de la création de la réservation"}), 500
    


# New endpoint for fetching a single reservation by ID
@reservations_bp.route('/<int:reservation_id>', methods=['GET'])
@jwt_required()
def get_reservation(reservation_id):
    """
    Permet aux clients, réceptionnistes ou admins de récupérer une réservation spécifique.
    
    Règles:
    - Client: peut voir uniquement ses propres réservations
    - Réceptionniste: peut voir les réservations de son hôtel
    - Admin: peut voir les réservations de son hôtel
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    # Récupérer la réservation
    reservation = Reservation.query.get_or_404(reservation_id)
    
    # Vérifier les permissions selon le rôle
    if current_user.role == 'client':
        # Un client peut voir uniquement ses propres réservations
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez voir que vos propres réservations"}), 403
    
    elif current_user.role == 'receptionist':
        # Un réceptionniste peut voir les réservations de son hôtel
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    
    elif current_user.role == 'admin':
        # Un admin peut voir les réservations de son hôtel
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    try:
        logging.info(
            f"Réservation #{reservation.id} récupérée par {current_user.email} "
            f"(rôle: {current_user.role})"
        )
        return jsonify({
            "message": "Réservation récupérée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    
    except Exception as e:
        logging.error(f"Erreur lors de la récupération de la réservation #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération de la réservation"}), 500    


@reservations_bp.route('/<int:reservation_id>/cancel', methods=['PUT'])
@jwt_required()
def cancel_reservation(reservation_id):
    """
    Permet aux clients, réceptionnistes ou admins d'annuler une réservation.
    
    Règles:
    - Client: peut annuler uniquement ses propres réservations
    - Réceptionniste: peut annuler les réservations de son hôtel
    - Admin: peut annuler les réservations de son hôtel
    - Une réservation déjà annulée ne peut pas être ré-annulée
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    # Récupérer la réservation
    reservation = Reservation.query.get_or_404(reservation_id)
    
    # Vérifier si la réservation est déjà annulée
    if reservation.reservation_status == 'canceled':
        return jsonify({"error": "Cette réservation est déjà annulée"}), 400
    
    # Vérifier les permissions selon le rôle
    if current_user.role == 'client':
        # Un client peut annuler uniquement ses propres réservations
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez annuler que vos propres réservations"}), 403
    
    elif current_user.role == 'receptionist':
        # Un réceptionniste peut annuler les réservations de son hôtel
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    
    elif current_user.role == 'admin':
        # Un admin peut annuler les réservations de son hôtel
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    try:
        # Récupérer la chambre associée
        room = Room.query.get(reservation.room_id)
        if not room:
            return jsonify({"error": "Chambre associée non trouvée"}), 404

        # Récupérer les informations avant annulation pour les notifications
        old_status = reservation.reservation_status
        guest_name = reservation.full_name
        guest_email = reservation.email
        check_in = reservation.check_in_date.strftime('%Y-%m-%d')
        check_out = reservation.check_out_date.strftime('%Y-%m-%d')
        
        # Mettre à jour le statut de la réservation
        reservation.reservation_status = 'canceled'
        
        db.session.commit()
        
     

        # Créer des notifications selon le rôle de celui qui annule
        if current_user.role == 'client':
            # Notifier l'admin de l'hôtel
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            
            if admin:
                message = (
                    f"Le client {current_user.email} a annulé la réservation #{reservation.id} "
                    f"pour {guest_name} (chambre {room.room_number if room else 'N/A'}, "
                    f"du {check_in} au {check_out})."
                )
                create_notification(admin.id, message, 'reservation', reservation.id)
            
            # Notifier le réceptionniste s'il existe
            receptionist = User.query.filter_by(role='receptionist').join(User.admin).join(Hotel).filter(
                Hotel.id == reservation.hotel_id
            ).first()
            
            if receptionist:
                message = (
                    f"Réservation #{reservation.id} annulée par le client {current_user.email} "
                    f"pour {guest_name} (chambre {room.room_number if room else 'N/A'})."
                )
                create_notification(receptionist.id, message, 'reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            # Notifier le client si c'est un utilisateur enregistré
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation #{reservation.id} pour {guest_name} "
                    f"(chambre {room.room_number if room else 'N/A'}, du {check_in} au {check_out}) "
                    f"a été annulée par {current_user.role} {current_user.email}."
                )
                create_notification(client.id, message, 'reservation', reservation.id)
            
            # Si c'est un réceptionniste qui annule, notifier l'admin
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                
                if admin:
                    message = (
                        f"Le réceptionniste {current_user.email} a annulé la réservation #{reservation.id} "
                        f"pour {guest_name} (chambre {room.room_number if room else 'N/A'})."
                    )
                    create_notification(admin.id, message, 'reservation', reservation.id)
        
        logging.info(
            f"Réservation #{reservation.id} annulée par {current_user.email} "
            f"(rôle: {current_user.role}). Ancien statut: {old_status}"
        )
        
        return jsonify({
            "message": "Réservation annulée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur lors de l'annulation de la réservation #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de l'annulation de la réservation"}), 500  
    
    
@reservations_bp.route('/<int:reservation_id>/update', methods=['PUT'])
@jwt_required()
def update_reservation(reservation_id):
    """
    Permet aux clients, réceptionnistes ou admins de modifier une réservation.
    
    Règles:
    - Client: peut modifier uniquement ses propres réservations (sauf payment_status)
    - Réceptionniste: peut modifier les réservations de son hôtel (y compris payment_status)
    - Admin: peut modifier les réservations de son hôtel (y compris payment_status)
    - Une réservation annulée ne peut pas être modifiée
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404
    
    # Récupérer la réservation
    reservation = Reservation.query.get_or_404(reservation_id)
    
    # Vérifier si la réservation est annulée
    if reservation.reservation_status == 'canceled':
        return jsonify({"error": "Impossible de modifier une réservation annulée"}), 400
    
    # Vérifier les permissions selon le rôle
    if current_user.role == 'client':
        # Un client peut modifier uniquement ses propres réservations
        if reservation.user_id != current_user.id:
            return jsonify({"error": "Accès refusé: vous ne pouvez modifier que vos propres réservations"}), 403
    
    elif current_user.role == 'receptionist':
        # Un réceptionniste peut modifier les réservations de son hôtel
        if not current_user.admin or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    
    elif current_user.role == 'admin':
        # Un admin peut modifier les réservations de son hôtel
        admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    
    else:
        return jsonify({"error": "Accès refusé: rôle non autorisé"}), 403
    
    data = request.get_json()
    
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400
    
    try:
        # Récupérer la chambre associée
        room = Room.query.get(reservation.room_id)
        if not room:
            return jsonify({"error": "Chambre associée non trouvée"}), 404

        # Variables pour suivre les changements
        changes_made = []
        old_check_in = reservation.check_in_date
        old_check_out = reservation.check_out_date
        old_price = reservation.price
        old_reservation_status = reservation.reservation_status
        
        # Modification des dates (client, réceptionniste, admin)
        if 'check_in_date' in data or 'check_out_date' in data:
            check_in_date = datetime.fromisoformat(data['check_in_date']) if 'check_in_date' in data else reservation.check_in_date
            check_out_date = datetime.fromisoformat(data['check_out_date']) if 'check_out_date' in data else reservation.check_out_date
            
            # Vérifier la logique des dates
            if (check_out_date - check_in_date).days <= 0:
                return jsonify({"error": "La date de départ doit être après la date d'arrivée"}), 400
            
            # Vérifier la disponibilité pour les nouvelles dates (en excluant cette réservation)
            conflicting_reservations = Reservation.query.filter(
                Reservation.room_id == reservation.room_id,
                Reservation.id != reservation.id,
                Reservation.reservation_status != 'canceled',
                Reservation.check_in_date < check_out_date,
                Reservation.check_out_date > check_in_date
            ).count()
            
            if conflicting_reservations > 0:
                return jsonify({"error": "La chambre n'est pas disponible pour les nouvelles dates demandées"}), 400
            
            # Mettre à jour les dates
            reservation.check_in_date = check_in_date
            reservation.check_out_date = check_out_date
            
            # Recalculer le prix
            delta = (check_out_date - check_in_date).days
            new_price = room.price_per_night * delta
            reservation.price = new_price
            
            changes_made.append(f"Dates modifiées: {check_in_date.strftime('%Y-%m-%d')} au {check_out_date.strftime('%Y-%m-%d')}")
            if new_price != old_price:
                changes_made.append(f"Prix mis à jour: {old_price} → {new_price} F CFA")
        
        # Modification du nom complet (tous les rôles)
        if 'full_name' in data:
            old_name = reservation.full_name
            reservation.full_name = data['full_name']
            changes_made.append(f"Nom modifié: {old_name} → {data['full_name']}")
        
        # Modification de l'email (tous les rôles)
        if 'email' in data:
            old_email = reservation.email
            reservation.email = data['email']
            changes_made.append(f"Email modifié: {old_email} → {data['email']}")
        
        # Modification du nombre de personnes (tous les rôles)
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
        
        # Modification du statut de paiement (uniquement réceptionniste et admin)
        if current_user.role in ['receptionist', 'admin']:
            if 'payment_status' in data:
                payment_status = data['payment_status']
                
                if payment_status not in ['paid', 'unpaid', 'deposit']:
                    return jsonify({"error": "Statut de paiement invalide. Options: paid, unpaid, deposit"}), 400
                
                old_payment_status = reservation.payment_status
                
                # Gérer le montant de l'acompte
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
                    # Si le statut n'est pas deposit, réinitialiser l'acompte
                    if reservation.deposit_amount:
                        changes_made.append(f"Acompte supprimé: {reservation.deposit_amount} F CFA")
                    reservation.deposit_amount = None
                
                reservation.payment_status = payment_status
                changes_made.append(f"Statut de paiement modifié: {old_payment_status} → {payment_status}")
                
                # Mettre à jour le statut de réservation en fonction du paiement
                if payment_status == 'paid':
                    if reservation.reservation_status != 'confirmed':
                            reservation.reservation_status = 'confirmed'
                            changes_made.append("Réservation confirmée (paiement complet)")
                elif payment_status == 'deposit':
                    if reservation.reservation_status != 'pending':
                            reservation.reservation_status = 'pending'
                            changes_made.append("Réservation repassée en attente")
            
            # Modification de l'acompte seul (sans changer le statut)
            elif 'deposit_amount' in data and reservation.payment_status == 'deposit':
                deposit_amount = data['deposit_amount']
                
                if not isinstance(deposit_amount, (int, float)) or deposit_amount <= 0 or deposit_amount >= reservation.price:
                    return jsonify({"error": "deposit_amount doit être un nombre positif inférieur au prix total"}), 400
                
                old_deposit = reservation.deposit_amount
                reservation.deposit_amount = deposit_amount
                changes_made.append(f"Acompte modifié: {old_deposit or 0} → {deposit_amount} F CFA")
        
        # Vérifier si des modifications ont été faites
        if not changes_made:
            return jsonify({"message": "Aucune modification effectuée", "reservation": reservation.to_dict()}), 200
        
        db.session.commit()
        
        # Créer des notifications selon le contexte
        if current_user.role == 'client':
            # Notifier l'admin et le réceptionniste
            admin = User.query.filter_by(role='admin').join(Hotel).filter(
                Hotel.id == reservation.hotel_id,
                Hotel.admin_id == User.id
            ).first()
            
            if admin:
                message = (
                    f"Le client {current_user.email} a modifié la réservation #{reservation.id} "
                    f"pour {reservation.full_name} (chambre {room.room_number if room else 'N/A'}). "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(admin.id, message, 'reservation', reservation.id)
        
        elif current_user.role in ['receptionist', 'admin']:
            # Notifier le client
            client = User.query.get(reservation.user_id)
            if client:
                message = (
                    f"Votre réservation #{reservation.id} pour {reservation.full_name} "
                    f"(chambre {room.room_number if room else 'N/A'}) a été modifiée par "
                    f"{current_user.role} {current_user.email}. "
                    f"Modifications: {'; '.join(changes_made)}"
                )
                create_notification(client.id, message, 'reservation', reservation.id)
            
            # Si réceptionniste, notifier aussi l'admin
            if current_user.role == 'receptionist':
                admin = User.query.filter_by(role='admin').join(Hotel).filter(
                    Hotel.id == reservation.hotel_id,
                    Hotel.admin_id == User.id
                ).first()
                
                if admin and admin.id != current_user.id:
                    message = (
                        f"Le réceptionniste {current_user.email} a modifié la réservation #{reservation.id} "
                        f"pour {reservation.full_name}. Modifications: {'; '.join(changes_made)}"
                    )
                    create_notification(admin.id, message, 'reservation', reservation.id)
        
        logging.info(
            f"Réservation #{reservation.id} modifiée par {current_user.email} "
            f"(rôle: {current_user.role}). Modifications: {'; '.join(changes_made)}"
        )
        
        return jsonify({
            "message": "Réservation mise à jour avec succès",
            "changes": changes_made,
            "reservation": reservation.to_dict()
        }), 200
    
    except ValueError as ve:
        db.session.rollback()
        logging.error(f"Erreur de validation lors de la modification de la réservation #{reservation_id}: {str(ve)}")
        return jsonify({"error": f"Erreur de validation: {str(ve)}"}), 400
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur lors de la modification de la réservation #{reservation_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la mise à jour de la réservation"}), 500      



@reservations_bp.route('/<int:reservation_id>/validate', methods=['PUT'])
@jwt_required()
def validate_reservation(reservation_id):
    """Allow admins to validate pending reservations with deposit payment."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = Reservation.query.get_or_404(reservation_id)

    # Vérifier si c'est bien un admin
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut valider"}), 403

    # Vérifier que l’admin appartient bien à l’hôtel de la réservation
    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
    if not admin_hotel or admin_hotel.id != reservation.hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    # Vérifier que le paiement est bien un dépôt
    if reservation.payment_status != 'deposit':
        return jsonify({"error": "La réservation doit être en statut deposit pour être validée"}), 400
    if reservation.reservation_status != 'pending':
        return jsonify({"error": "La réservation doit être en attente pour être validée"}), 400

    try:
        old_status = reservation.reservation_status
        reservation.reservation_status = 'confirmed'
        db.session.commit()
        
        room = Room.query.get(reservation.room_id)
        

        return jsonify({
            "message": "Réservation validée avec succès",
            "reservation": reservation.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Erreur lors de la validation de la réservation: {str(e)}"}), 500


@reservations_bp.route('/<int:reservation_id>/reject', methods=['PUT'])
@jwt_required()
def reject_reservation(reservation_id):
    """Allow admins to reject pending reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = Reservation.query.get_or_404(reservation_id)

    # Vérifier si c’est bien un admin
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut rejeter"}), 403

    # Vérifier que l’admin appartient bien à l’hôtel de la réservation
    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
    if not admin_hotel or admin_hotel.id != reservation.hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    # Vérifier que la réservation est encore en attente
    if reservation.reservation_status != 'pending':
        return jsonify({"error": "La réservation doit être en attente pour être rejetée"}), 400

    try:
        # Récupérer la chambre
        room = Room.query.get(reservation.room_id)
        if not room:
            return jsonify({"error": "Chambre associée non trouvée"}), 404

        reservation.reservation_status = 'canceled'
        db.session.commit()
        
        
        logging.info(f"Réservation rejetée: {reservation.id} par admin {current_user.email}")
        return jsonify({
            "message": "Réservation rejetée avec succès",
            "reservation": reservation.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur rejet réservation: {str(e)}")
        return jsonify({"error": f"Erreur lors du rejet de la réservation: {str(e)}"}), 500


@reservations_bp.route('/<int:reservation_id>/complete-payment', methods=['PUT'])
@jwt_required()
def complete_payment(reservation_id):
    """Allow admins or receptionists to mark a reservation as fully paid."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    reservation = Reservation.query.get_or_404(reservation_id)

    # Vérifier que l'utilisateur a le droit d'accéder à cette réservation
    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first() if current_user.role == 'admin' else None

    if current_user.role == 'admin':
        if not admin_hotel or admin_hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403

    elif current_user.role == 'receptionist':
        # Vérifier que le réceptionniste est bien rattaché à un admin d'hôtel
        if not current_user.admin or not current_user.admin.hotel or current_user.admin.hotel.id != reservation.hotel_id:
            return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403

    else:
        return jsonify({
            "error": "Accès refusé: seul un admin ou réceptionniste peut marquer un paiement comme complet"
        }), 403

    # Vérifier si déjà payé
    if reservation.payment_status == 'paid':
        return jsonify({"error": "La réservation est déjà entièrement payée"}), 400

    try:
        old_status = reservation.reservation_status
        reservation.payment_status = 'paid'
        reservation.reservation_status = 'confirmed'
        reservation.deposit_amount = None  # Plus besoin d'acompte
        db.session.commit()
        
        # ✅ NOUVEAU : Mettre à jour le status de la chambre si newly confirmed
        room = Room.query.get(reservation.room_id)
       

        logging.info(f"Paiement complété pour réservation: {reservation.id} par {current_user.email}")
        return jsonify({
            "message": "Paiement marqué comme complet",
            "reservation": reservation.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur complétion paiement: {str(e)}")
        return jsonify({"error": f"Erreur lors de la complétion du paiement: {str(e)}"}), 500

    
    

@reservations_bp.route('/hotel/<int:hotel_id>', methods=['GET'])
@jwt_required()
def get_hotel_reservations(hotel_id):
    """Allow admins or receptionists to view all reservations for their hotel."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Verify permissions
    if current_user.role == 'admin' and current_user.hotel_id != hotel_id:
        return jsonify({"error": "Accès refusé: l'admin n'appartient pas à cet hôtel"}), 403
    if current_user.role == 'receptionist' and (not current_user.admin or current_user.admin.hotel.id != hotel_id):
        return jsonify({"error": "Accès refusé: le réceptionniste n'appartient pas à cet hôtel"}), 403
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"}), 403

    reservations = Reservation.query.filter_by(hotel_id=hotel_id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200

@reservations_bp.route('/user', methods=['GET'])
@jwt_required()
def get_user_reservations():
    """Allow clients to view their own reservations."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role != 'client':
        return jsonify({"error": "Accès refusé: seul un client peut voir ses propres réservations"}), 403

    reservations = Reservation.query.filter_by(user_id=current_user.id).all()
    return jsonify([reservation.to_dict() for reservation in reservations]), 200

@reservations_bp.route('/notifications', methods=['GET'])
@jwt_required()
def get_user_notifications():
    """Allow users to view their own notifications."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if current_user.role in ['admin', 'receptionist']:
        # Trouver l'hôtel lié à l'admin ou au réceptionniste
        if current_user.role == 'admin':
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403
            hotel_id = hotel.id
        else:  # réceptionniste
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403
            hotel_id = current_user.admin.hotel.id

        notifications = Notification.query.join(Reservation).filter(
            Notification.reservation_id == Reservation.id,
            Reservation.hotel_id == hotel_id
        ).all()
    else:
        # Clients → seulement leurs propres notifications
        notifications = Notification.query.filter_by(recipient_id=current_user.id).all()

    return jsonify([notification.to_dict() for notification in notifications]), 200


@reservations_bp.route('/notifications/<int:notification_id>', methods=['DELETE'])
@jwt_required()
def delete_notification(notification_id):
    """Delete a notification. Allowed: recipient, or admin/receptionist of the related hotel (if reservation-linked)."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    notification = Notification.query.get_or_404(notification_id)


    is_authorized = False

    if notification.recipient_id == current_user.id:
        is_authorized = True
    else:
        # If notification linked to a reservation, permit admin/receptionist of that hotel
        if notification.reservation_id:
            reservation = Reservation.query.get(notification.reservation_id)
            if reservation:
                if current_user.role == 'admin':
                    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
                    if admin_hotel and admin_hotel.id == reservation.hotel_id:
                        is_authorized = True
                elif current_user.role == 'receptionist':
                    if current_user.admin and current_user.admin.hotel and current_user.admin.hotel.id == reservation.hotel_id:
                        is_authorized = True

    if not is_authorized:
        return jsonify({"error": "Accès refusé: vous n'êtes pas autorisé à supprimer cette notification"}), 403

    try:
        db.session.delete(notification)
        db.session.commit()
        logging.info(f"Notification supprimée: {notification_id} par {current_user.email}")
        return jsonify({"message": "Notification supprimée avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur suppression notification {notification_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la suppression de la notification"}), 500


@reservations_bp.route('/notifications/<int:notification_id>/read', methods=['PUT'])
@jwt_required()
def mark_notification_read(notification_id):
    """Mark a notification as read. Allowed: recipient, or admin/receptionist of the related hotel (if reservation-linked)."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    notification = Notification.query.get_or_404(notification_id)

    # Authorization check (same logic as delete)
    is_authorized = False
    if notification.recipient_id == current_user.id:
        is_authorized = True
    else:
        if notification.reservation_id:
            reservation = Reservation.query.get(notification.reservation_id)
            if reservation:
                if current_user.role == 'admin':
                    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
                    if admin_hotel and admin_hotel.id == reservation.hotel_id:
                        is_authorized = True
                elif current_user.role == 'receptionist':
                    if current_user.admin and current_user.admin.hotel and current_user.admin.hotel.id == reservation.hotel_id:
                        is_authorized = True

    if not is_authorized:
        return jsonify({"error": "Accès refusé: vous n'êtes pas autorisé à modifier cette notification"}), 403

    try:
        # Assumes Notification a un champ boolean `is_read`. Si le champ porte un autre nom, adapte ici.
        notification.is_read = True
        db.session.commit()
        logging.info(f"Notification marquée lue: {notification_id} par {current_user.email}")
        return jsonify({"message": "Notification marquée comme lue", "notification": notification.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur marquer lue notification {notification_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la mise à jour de la notification"}), 500


@reservations_bp.route('/notifications/<int:notification_id>/unread', methods=['PUT'])
@jwt_required()
def mark_notification_unread(notification_id):
    """Mark a notification as unread. Allowed: recipient, or admin/receptionist of the related hotel (if reservation-linked)."""
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    notification = Notification.query.get_or_404(notification_id)

    # Authorization check (same logic as above)
    is_authorized = False
    if notification.recipient_id == current_user.id:
        is_authorized = True
    else:
        if notification.reservation_id:
            reservation = Reservation.query.get(notification.reservation_id)
            if reservation:
                if current_user.role == 'admin':
                    admin_hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
                    if admin_hotel and admin_hotel.id == reservation.hotel_id:
                        is_authorized = True
                elif current_user.role == 'receptionist':
                    if current_user.admin and current_user.admin.hotel and current_user.admin.hotel.id == reservation.hotel_id:
                        is_authorized = True

    if not is_authorized:
        return jsonify({"error": "Accès refusé: vous n'êtes pas autorisé à modifier cette notification"}), 403

    try:
        notification.is_read = False
        db.session.commit()
        logging.info(f"Notification marquée non-lue: {notification_id} par {current_user.email}")
        return jsonify({"message": "Notification marquée comme non-lue", "notification": notification.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur marquer non-lue notification {notification_id}: {str(e)}")
        return jsonify({"error": "Erreur lors de la mise à jour de la notification"}), 500
    
     
@reservations_bp.route('/', methods=['GET'])
@jwt_required()
def get_all_reservations():
    """
    Règles de visibilité:
    - Admin: voit toutes les réservations de son hôtel (y compris les siennes)
    - Réceptionniste: voit uniquement les réservations de son hôtel créées par les réceptionnistes (pas celles de l'admin)
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Vérifier le rôle
    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir les réservations"}), 403

    try:
        if current_user.role == 'admin':
            # Trouver l'hôtel de l'admin
            hotel = Hotel.query.filter_by(admin_id=current_user.id).first()
            if not hotel:
                return jsonify({"error": "Accès refusé: l'admin n'est pas associé à un hôtel"}), 403

            # L'admin voit toutes les réservations de son hôtel
            reservations = Reservation.query.filter_by(
                hotel_id=hotel.id
            ).order_by(Reservation.id.desc()).all()

        elif current_user.role == 'receptionist':
            # Vérifier que le réceptionniste est lié à un hôtel via son admin
            if not current_user.admin or not current_user.admin.hotel:
                return jsonify({"error": "Accès refusé: le réceptionniste n'est pas associé à un hôtel"}), 403

            hotel_id = current_user.admin.hotel.id

            # Le réceptionniste voit uniquement les réservations faites par des réceptionnistes du même hôtel
            reservations = (
                Reservation.query
                .join(User, Reservation.user_id == User.id)
                .filter(
                    Reservation.hotel_id == hotel_id,
                    User.role == 'receptionist'  # Exclut les réservations faites par l’admin
                )
                .order_by(Reservation.id.desc())
                .all()
            )

        logging.info(
            f"Réservations récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"{len(reservations)} réservation(s)"
        )

        return jsonify([reservation.to_dict() for reservation in reservations]), 200

    except Exception as e:
        logging.error(f"Erreur récupération réservations: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des réservations"}), 500


      

@reservations_bp.route('/recent', methods=['GET'])
@jwt_required()
def get_recent_reservations():
    """Get the 5 most recent reservations for the user's hotel."""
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
        reservations = Reservation.query.filter_by(
            hotel_id=hotel_id
        ).order_by(
            Reservation.id.desc()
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
    
    
    
    
    
    
    
    
@reservations_bp.route('/room-statistics', methods=['GET'])
@jwt_required()
def get_room_statistics():
    """
    Get room statistics for the user's hotel: total rooms, occupied rooms, and occupancy rate.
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

        # Compter le nombre total de chambres de l'hôtel
        total_rooms = Room.query.filter_by(hotel_id=hotel_id).count()

        if total_rooms == 0:
            return jsonify({
                "message": "Statistiques des chambres récupérées avec succès",
                "total_rooms": 0,
                "occupied_rooms": 0,
                "available_rooms": 0,
                "occupancy_rate": 0.0,
                "occupancy_percentage": "0.00%"
            }), 200

        # Compter le nombre de chambres occupées (avec des réservations actives aujourd'hui)
        today = datetime.utcnow().date()
        
        # ✅ CORRIGÉ : Utiliser func.date() pour extraire la date sans heure
        # Chambres avec réservations confirmées dont les dates incluent aujourd'hui
        occupied_rooms = db.session.query(Room.id).join(Reservation).filter(
            Room.hotel_id == hotel_id,
            Reservation.reservation_status == 'confirmed',
            func.date(Reservation.check_in_date) <= today,
            func.date(Reservation.check_out_date) > today
        ).distinct().count()

        # Calculer le nombre de chambres disponibles
        available_rooms = total_rooms - occupied_rooms

        # Calculer le taux d'occupation (en pourcentage)
        occupancy_rate = (occupied_rooms / total_rooms) * 100 if total_rooms > 0 else 0.0

        logging.info(
            f"Statistiques chambres récupérées par {current_user.email} (rôle: {current_user.role}): "
            f"Total: {total_rooms}, Occupées: {occupied_rooms}, Taux: {occupancy_rate:.2f}%"
        )

        return jsonify({
            "message": "Statistiques des chambres récupérées avec succès",
            "total_rooms": total_rooms,
            "occupied_rooms": occupied_rooms,
            "available_rooms": available_rooms,
            "occupancy_rate": round(occupancy_rate, 2),
            "occupancy_percentage": f"{occupancy_rate:.2f}%"
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération statistiques chambres: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération des statistiques"}), 500
    
    
    
    
    
     
    
    
@reservations_bp.route('/total-reservations', methods=['GET'])
@jwt_required()
def get_total_reservations():
    """
    Récupère le nombre total de réservations actives (non-annulées) pour l'hôtel de l'utilisateur.
    Somme toutes les types : chambres + appartements + salles de fête.
    Accessible seulement par admin ou receptionist.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role not in ['admin', 'receptionist']:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir le total des réservations"}), 403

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

        # Compter les réservations actives par type
        active_room_reservations = db.session.query(Reservation).filter(
            Reservation.hotel_id == hotel_id,
            Reservation.reservation_status != 'canceled'
        ).count()

        active_apartment_reservations = db.session.query(ApartmentReservation).filter(
            ApartmentReservation.hotel_id == hotel_id,
            ApartmentReservation.reservation_status != 'canceled'
        ).count()

        active_party_hall_reservations = db.session.query(PartyHallReservation).filter(
            PartyHallReservation.hotel_id == hotel_id,
            PartyHallReservation.reservation_status != 'canceled'
        ).count()

        # Total exact
        total_reservations = active_room_reservations + active_apartment_reservations + active_party_hall_reservations

        logging.info(
            f"Total des réservations récupéré par {current_user.email} (rôle: {current_user.role}): "
            f"{total_reservations} (chambres: {active_room_reservations}, appartements: {active_apartment_reservations}, salles: {active_party_hall_reservations})"
        )

        return jsonify({
            "message": "Nombre total de réservations récupéré avec succès",
            "total_reservations": total_reservations
        }), 200

    except Exception as e:
        logging.error(f"Erreur récupération total réservations: {str(e)}")
        return jsonify({"error": "Erreur lors de la récupération du total des réservations"}), 500