import os
from werkzeug.utils import secure_filename
from urllib.parse import urlparse
from flask import send_from_directory, current_app
from flask import url_for
from sqlite3 import IntegrityError
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import (
    create_access_token, create_refresh_token, 
    jwt_required, get_jwt_identity, get_jwt
)
from .models import User, Hotel
from app.extensions import db
from .services import (
    send_password_reset_email, 
    generate_reset_token, 
    send_admin_credentials_email,
    send_receptionist_credentials_email
)
import logging

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

@auth_bp.route('/register', methods=['POST'])
def register():
    """
    Endpoint for clients to register themselves.
    """
    data = request.get_json()
    
    # Validation des données
    if not all(key in data for key in ['name', 'email', 'password']):
        return jsonify({"error": "Nom, email et mot de passe requis"}), 400

    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Cet email est déjà utilisé"}), 400

    try:
        client = User(
            name=data['name'],
            email=data['email'],
            role='client'
        )
        client.set_password(data['password'])
        db.session.add(client)
        db.session.commit()
        
        current_app.logger.info(f"Client créé: {data['email']}")
        return jsonify({"message": "Compte client créé avec succès"}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Erreur lors de la création du client"}), 500

@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json()
   
    current_app.logger.info(f"Tentative de connexion avec email: {data.get('email')}")
   
    user = User.query.filter_by(email=data.get('email')).first()
   
    if not user:
        current_app.logger.warning(f"Utilisateur non trouvé: {data.get('email')}")
        return jsonify({"error": "Cette adresse email est introuvable dans notre système"}), 404
       
    if not user.check_password(data.get('password')):
        current_app.logger.warning(f"Mot de passe incorrect pour: {data.get('email')}")
        return jsonify({"error": "Mot de passe incorrect"}), 401
       
    if not user.is_active:
        current_app.logger.warning(f"Compte inactif: {data.get('email')}")
        return jsonify({"error": "Compte désactivé"}), 403
   
    access_token = create_access_token(identity=user.email)
    refresh_token = create_refresh_token(identity=user.email)
    
    user.refresh_token = refresh_token
    db.session.commit()
    
    # Prepare hotel details for response - VERSION ÉTENDUE
    hotel_info = {
        "hotel_name": None,
        "hotel_logo": None,
        "hotel_website": None,
        "hotel_phone": None, # Si vous ajoutez un champ email à votre modèle Hotel
        "hotel_address": None,
        "hotel_city": None,
        "hotel_country": None
    }
    
    # Pour les admins
    if user.role == 'admin' and user.hotel:
        hotel = user.hotel
        # Construction de l'URL complète pour le logo
        logo_url = None
        if hotel.logo:
            parsed_url = urlparse(hotel.logo)
            if parsed_url.scheme in ('http', 'https'):
                logo_url = hotel.logo
            else:
                filename = hotel.logo
                if filename.startswith('static/uploads/'):
                    filename = filename[len('static/uploads/'):]
                logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)
        
        hotel_info.update({
            "hotel_name": hotel.name,
            "hotel_logo": logo_url,
            "hotel_website": hotel.website,
            "hotel_phone": hotel.phone,
            "hotel_address": hotel.address,
            "hotel_city": hotel.city,
            "hotel_country": hotel.country
        })
    
    # Pour les réceptionnistes
    elif user.role == 'receptionist' and user.admin and user.admin.hotel:
        hotel = user.admin.hotel
        # Construction de l'URL complète pour le logo
        logo_url = None
        if hotel.logo:
            parsed_url = urlparse(hotel.logo)
            if parsed_url.scheme in ('http', 'https'):
                logo_url = hotel.logo
            else:
                filename = hotel.logo
                if filename.startswith('static/uploads/'):
                    filename = filename[len('static/uploads/'):]
                logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)
        
        hotel_info.update({
            "hotel_name": hotel.name,
            "hotel_logo": logo_url,
            "hotel_website": hotel.website,
            "hotel_phone": hotel.phone,
            "hotel_address": hotel.address,
            "hotel_city": hotel.city,
            "hotel_country": hotel.country
        })
    
    current_app.logger.info(f"Connexion réussie pour: {user.email}, rôle: {user.role}")
    return jsonify({
        "access_token": access_token,
        "refresh_token": refresh_token,
        "role": user.role,
        "name": user.name,
        "email": user.email,
        # Informations étendues de l'hôtel
        **hotel_info
    }), 200

@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh():
    try:
        current_user_email = get_jwt_identity()
        user = User.query.filter_by(email=current_user_email).first()
        
        if not user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404
        
        # Correction: Vérification du refresh token
        current_jwt = get_jwt()
        if hasattr(user, 'refresh_token') and user.refresh_token:
            # Comparer avec le token stocké en base
            stored_refresh_token = user.refresh_token
            # Note: Vous devrez adapter cette vérification selon votre implémentation
        
        new_access_token = create_access_token(identity=current_user_email)
        return jsonify({"access_token": new_access_token}), 200
    except Exception as e:
        current_app.logger.error(f"Erreur lors du refresh: {str(e)}")
        return jsonify({"error": "Erreur lors du rafraîchissement du token"}), 500
    

@auth_bp.route('/superadmin/init', methods=['POST'])
def create_initial_superadmin():
    """
    Endpoint pour créer le premier superadmin du système.
    À utiliser uniquement lors de l'initialisation du système.
    """
    # Vérifier s'il y a déjà un superadmin
    existing_superadmin = User.query.filter_by(role='superadmin').first()
    if existing_superadmin:
        return jsonify({"error": "Un superadmin existe déjà dans le système"}), 400

    data = request.get_json()
    
    # Validation des données
    if not all(key in data for key in ['name', 'email', 'password']):
        return jsonify({"error": "Nom, email et mot de passe requis"}), 400

    if User.query.filter_by(email=data['email']).first():
        return jsonify({"error": "Cet email est déjà utilisé"}), 400

    try:
        superadmin = User(
            name=data['name'],
            email=data['email'],
            role='superadmin'
        )
        superadmin.set_password(data['password'])
        db.session.add(superadmin)
        db.session.commit()
        
        current_app.logger.info(f"Superadmin initial créé: {data['email']}")
        return jsonify({"message": "Superadmin initial créé avec succès"}), 201
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Erreur lors de la création du superadmin"}), 500
    
    
@auth_bp.route('/superadmin/info', methods=['GET'])
@jwt_required()
def get_superadmin_info():
    """
    Endpoint pour récupérer les informations du superadmin.
    Accessible uniquement au superadmin.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir ces informations"}), 403

    superadmin = User.query.filter_by(role='superadmin').first()
    if not superadmin:
        return jsonify({"error": "Aucun superadmin trouvé"}), 404

    superadmin_info = {
        "id": superadmin.id,
        "name": superadmin.name,
        "email": superadmin.email,
        "created_at": superadmin.created_at.isoformat() if superadmin.created_at else None,


    }

    return jsonify(superadmin_info), 200



@auth_bp.route('/superadmin/update', methods=['PUT'])
@jwt_required()
def update_superadmin_info():
    """
    Endpoint pour que le superadmin mette à jour ses informations personnelles.
    Accessible uniquement au superadmin.
    """
    current_user_email = get_jwt_identity()
    superadmin = User.query.filter_by(email=current_user_email, role='superadmin').first()

    if not superadmin:
        return jsonify({"error": "Superadmin non trouvé ou accès refusé"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400

    # Mettre à jour le nom
    if "name" in data and data["name"]:
        superadmin.name = data["name"]

    # Mettre à jour l'email
    if "email" in data and data["email"]:
        # Vérifier si l'email n'est pas déjà utilisé par un autre utilisateur
        existing_user = User.query.filter(User.email == data["email"], User.id != superadmin.id).first()
        if existing_user:
            return jsonify({"error": "Cet email est déjà utilisé"}), 400
        superadmin.email = data["email"]

    # Mettre à jour le mot de passe
    if "password" in data and data["password"]:
        superadmin.set_password(data["password"])

    try:
        db.session.commit()
        return jsonify({"message": "Informations du superadmin mises à jour avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la mise à jour du superadmin: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500

    

@auth_bp.route('/admin/create', methods=['POST'])
@jwt_required()
def create_admin():
    try:
        current_user_email = get_jwt_identity()
        current_user = User.query.filter_by(email=current_user_email).first()
        
        if not current_user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404
            
        if current_user.role != 'superadmin':
            return jsonify({"error": "Accès refusé: seul un superadmin peut créer un admin"}), 403

        data = request.get_json()
        
        # Validation des données
        if not all(key in data for key in ['name', 'email', 'password']):
            return jsonify({"error": "Nom, email et mot de passe requis"}), 400

        if User.query.filter_by(email=data['email']).first():
            return jsonify({"error": "Cet email est déjà utilisé"}), 400

        admin = User(
            name=data['name'],
            email=data['email'],
            role='admin'
        )
        admin.set_password(data['password'])
        db.session.add(admin)

        try:
            db.session.commit()
            current_app.logger.info(f"Admin créé avec succès: {data['email']}")
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Cet email est déjà utilisé"}), 400

        # Envoi de l'email (optionnel, peut être dans un try/except séparé)
        try:
            send_admin_credentials_email(data['email'], data['password'])
        except Exception as e:
            current_app.logger.warning(f"Erreur envoi email: {str(e)}")
            # L'admin est créé même si l'email échoue

        return jsonify({"message": "Admin créé avec succès"}), 201
        
    except Exception as e:
        current_app.logger.error(f"Erreur lors de la création de l'admin: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500

@auth_bp.errorhandler(422)
def handle_expired_token(e):
    return jsonify({"msg": "Token has expired"}), 422

from flask_jwt_extended.exceptions import JWTExtendedException

@auth_bp.errorhandler(JWTExtendedException)
def handle_jwt_exceptions(error):
    return jsonify({"msg": str(error)}), 422

# 🔹 Compter tous les admins
# Compter tous les admins
@auth_bp.route('/admin/count', methods=['GET'])
@jwt_required()
def count_all_admins():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir le nombre d'admins"}), 403

    total_admins = User.query.filter_by(role='admin').count()
    return jsonify({"total_admins": total_admins}), 200

# Compter les admins actifs
@auth_bp.route('/admin/active/count', methods=['GET'])
@jwt_required()
def count_active_admins():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir le nombre d'admins actifs"}), 403

    active_admins = User.query.filter_by(role='admin', is_active=True).count()
    return jsonify({"active_admins": active_admins}), 200


# 🔹 Compter tous les hôtels
@auth_bp.route('/hotel/count', methods=['GET'])
@jwt_required()
def count_hotels():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut compter les hôtels"}), 403

    total_hotels = Hotel.query.count()
    return jsonify({"total_hotels": total_hotels}), 200




# 🔹 Compter tous les réceptionnistes
# Compter tous les réceptionnistes
@auth_bp.route('/receptionist/count', methods=['GET'])
@jwt_required()
def count_all_receptionists():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role not in ['superadmin', 'admin']:
        return jsonify({"error": "Accès refusé"}), 403

    total = User.query.filter_by(role='receptionist').count()
    return jsonify({"total_receptionists": total}), 200

# Compter les réceptionnistes actifs
@auth_bp.route('/receptionist/active/count', methods=['GET'])
@jwt_required()
def count_active_receptionists():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role not in ['superadmin', 'admin']:
        return jsonify({"error": "Accès refusé"}), 403

    active = User.query.filter_by(role='receptionist', is_active=True).count()
    return jsonify({"active_receptionists": active}), 200



@auth_bp.route('/receptionist/create', methods=['POST'])
@jwt_required()
def create_receptionist():
    try:
        current_user_email = get_jwt_identity()
        current_user = User.query.filter_by(email=current_user_email).first()
        
        if not current_user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404
            
        if current_user.role != 'admin':
            return jsonify({"error": "Accès refusé: seul un admin peut créer un réceptionniste"}), 403

        data = request.get_json()
        
        # Validation des données
        if not all(key in data for key in ['name', 'email', 'password']):
            return jsonify({"error": "Nom, email et mot de passe requis"}), 400
       
        if User.query.filter_by(email=data['email']).first():
            return jsonify({"error": "Cet email est déjà utilisé"}), 400
           
        receptionist = User(
            name=data['name'],
            email=data['email'],
            role='receptionist',
            phone_number=data.get('phone_number'),
            district=data.get('district'),
            salary=data.get('salary'),
            admin_id=current_user.id
        )
        receptionist.set_password(data['password'])
        db.session.add(receptionist)
        db.session.commit()
       
        # Envoi de l'email (optionnel)
        try:
            send_receptionist_credentials_email(
                data['email'], 
                data['password'],
                data.get('phone_number'),
                data.get('district'),
                data.get('salary')
            )
        except Exception as e:
            current_app.logger.warning(f"Erreur envoi email: {str(e)}")
       
        return jsonify({"message": "Réceptionniste créé avec succès"}), 201
        
    except Exception as e:
        current_app.logger.error(f"Erreur lors de la création du réceptionniste: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500

@auth_bp.route('/hotel/create', methods=['POST'])
@jwt_required()
def create_hotel():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut créer un hôtel"}), 403

    # Récupère les données du formulaire pour l'hôtel
    hotel_name = request.form.get('hotel_name')
    country = request.form.get('country')
    city = request.form.get('city')
    address = request.form.get('address')
    phone = request.form.get('phone')
    number_of_stars = request.form.get('number_of_stars')
    description = request.form.get('description')
    website = request.form.get('website')
    
    # Récupère les données pour l'admin
    admin_name = request.form.get('admin_name')
    admin_email = request.form.get('admin_email')
    admin_password = request.form.get('admin_password')

    # Validation des données requises
    if not all([hotel_name, country, city, address, phone, number_of_stars, admin_name, admin_email, admin_password]):
        return jsonify({"error": "Tous les champs requis doivent être remplis"}), 400

    # Vérifier si l'email admin existe déjà
    existing_admin = User.query.filter_by(email=admin_email).first()
    if existing_admin:
        return jsonify({"error": "Cet email admin est déjà utilisé"}), 400

    # Récupération du fichier logo
    logo_file = request.files.get('logo')
    logo_path = None
    if logo_file:
        filename = secure_filename(logo_file.filename)  # Correction: Utiliser secure_filename
        upload_dir = os.path.join(current_app.root_path, 'static/uploads')  # Correction: Chemin absolu
        os.makedirs(upload_dir, exist_ok=True)  # Correction: Créer dossier si absent
        logo_path_full = os.path.join(upload_dir, filename)
        logo_file.save(logo_path_full)
        logo_path = f'static/uploads/{filename}'  # Stocker relatif

    try:
        # Créer d'abord l'admin
        admin = User(
            name=admin_name,
            email=admin_email,
            role='admin'
        )
        admin.set_password(admin_password)
        db.session.add(admin)
        db.session.flush()  # Pour obtenir l'ID de l'admin sans committer

        # Créer l'hôtel avec l'admin créé
        hotel = Hotel(
            name=hotel_name,
            logo=logo_path,
            description=description,
            country=country,
            city=city,
            website=website,
            address=address,
            phone=phone,
            number_of_stars=int(number_of_stars),
            admin_id=admin.id
        )
        db.session.add(hotel)
        db.session.commit()

        # Envoi de l'email à l'admin (optionnel)
        try:
            send_admin_credentials_email(admin_email, admin_password)
        except Exception as e:
            current_app.logger.warning(f"Erreur envoi email admin: {str(e)}")

        current_app.logger.info(f"Hôtel '{hotel_name}' créé avec admin '{admin_email}'")
        return jsonify({
            "message": "Hôtel et admin créés avec succès",
            "hotel_id": hotel.id,
            "admin_id": admin.id
        }), 201

    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "Erreur lors de la création de l'hôtel et de l'admin"}), 500
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la création hôtel/admin: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500
    
    

@auth_bp.route('/hotel/create-with-existing-admin', methods=['POST'])
@jwt_required()
def create_hotel_with_existing_admin():
    """
    Endpoint pour créer un hôtel avec un admin existant
    (garde l'ancienne fonctionnalité si nécessaire)
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut créer un hôtel"}), 403

    # Récupère les données du formulaire
    hotel_name = request.form.get('hotel_name')
    country = request.form.get('country')
    city = request.form.get('city')
    address = request.form.get('address')
    phone = request.form.get('phone')
    number_of_stars = request.form.get('number_of_stars')
    admin_email = request.form.get('admin_email')
    description = request.form.get('description')
    website = request.form.get('website')

    # Récupération du fichier image
    logo_file = request.files.get('logo')
    logo_path = None
    if logo_file:
        filename = secure_filename(logo_file.filename)  # Correction: Utiliser secure_filename
        upload_dir = os.path.join(current_app.root_path, 'static/uploads')  # Correction: Chemin absolu
        os.makedirs(upload_dir, exist_ok=True)  # Correction: Créer dossier si absent
        logo_path_full = os.path.join(upload_dir, filename)
        logo_file.save(logo_path_full)
        logo_path = f'static/uploads/{filename}'  # Stocker relatif

    # Trouver l'admin par e-mail
    admin = User.query.filter_by(email=admin_email, role='admin').first()
    if not admin:
        return jsonify({"error": "Admin non trouvé avec cet email"}), 404

    # Vérifier si l'admin a déjà un hôtel
    if admin.hotel:
        return jsonify({"error": "Cet admin a déjà un hôtel associé"}), 400

    try:
        # Créer l'hôtel
        hotel = Hotel(
            name=hotel_name,
            logo=logo_path,
            description=description,
            country=country,
            city=city,
            website=website,
            address=address,
            phone=phone,
            number_of_stars=int(number_of_stars),
            admin_id=admin.id
        )
        db.session.add(hotel)
        db.session.commit()

        return jsonify({
            "message": "Hôtel créé avec succès avec admin existant",
            "hotel_id": hotel.id
        }), 201

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la création de l'hôtel: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500

@auth_bp.route('/hotel', methods=['GET'])
@jwt_required()
def get_hotel():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role not in ['admin', 'receptionist',]:
        return jsonify({"error": "Accès refusé: seul un admin ou réceptionniste peut voir l'hôtel"}), 403

    if current_user.role == 'admin' and current_user.hotel:
        hotel = current_user.hotel
    elif current_user.role == 'receptionist' and current_user.admin and current_user.admin.hotel:
        hotel = current_user.admin.hotel
    else:
        return jsonify({"error": "Aucun hôtel associé trouvé"}), 404

    return jsonify({
        "id": hotel.id,
        "name": hotel.name,
        "logo": hotel.logo,
        "description": hotel.description,
        "country": hotel.country,
        "city": hotel.city,
        "website": hotel.website,
        "address": hotel.address,
        "phone": hotel.phone,
        "number_of_stars": hotel.number_of_stars,
        "admin_id": hotel.admin_id,
        "created_at": hotel.created_at.isoformat()
    })
    
     
    
    
@auth_bp.route('/hotels', methods=['GET'])
@jwt_required()
def get_hotels():
    """
    Endpoint pour récupérer la liste de tous les hôtels.
    Accessible uniquement au superadmin.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir la liste des hôtels"}), 403

    try:
        hotels = Hotel.query.all()
        if not hotels:
            return jsonify({"message": "Aucun hôtel trouvé"}), 200

        hotels_list = []
        for hotel in hotels:
            logo_url = None
            if hotel.logo:
                parsed_url = urlparse(hotel.logo)
                if parsed_url.scheme in ('http', 'https'):
                    # C'est une URL absolue, on la garde telle quelle
                    logo_url = hotel.logo
                else:
                    # Ici on traite un chemin local — on enlève un éventuel doublon static/uploads
                    filename = hotel.logo
                    # Nettoyer le chemin en retirant doublons
                    if filename.startswith('static/uploads/'):
                        filename = filename[len('static/uploads/'):]
                    # On construit l'URL absolue
                    logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

            hotels_list.append({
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
                "created_at": hotel.created_at.isoformat(),
                "admin_name": hotel.admin.name if hotel.admin else None,
                "is_active": getattr(hotel, 'is_active', True)
            })

        return jsonify(hotels_list), 200

    except Exception as e:
        current_app.logger.error(f"Erreur lors de la récupération des hôtels: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500

@auth_bp.route('/admin', methods=['GET'])
@jwt_required()
def get_admins():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir les admins"}), 403

    admins = User.query.filter_by(role='admin').all()
    return jsonify([{
        "id": a.id,
        "name": a.name,
        "email": a.email,
        "is_active": a.is_active,
        "hotel_name": a.hotel.name if a.hotel else None
    } for a in admins])

@auth_bp.route('/receptionist', methods=['GET'])
@jwt_required()
def get_receptionists():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut voir les réceptionnistes"}), 403

    receptionists = User.query.filter_by(role='receptionist', admin_id=current_user.id).all()
    return jsonify([{
        "id": r.id,
        "name": r.name,
        "email": r.email,
        "phone_number": r.phone_number,
        "district": r.district,
        "salary": r.salary,
        "is_active": r.is_active
    } for r in receptionists])
    
    

@auth_bp.route('/admin/<int:id>/toggle-active', methods=['PATCH'])
@jwt_required()
def toggle_admin_active(id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut activer/désactiver un admin"}), 403

    admin = User.query.get_or_404(id)

    if admin.role != 'admin':
        return jsonify({"error": "L'utilisateur n'est pas un admin"}), 400

    # Inverser l'état actif/inactif
    admin.is_active = not admin.is_active
    db.session.commit()

    status = "activé" if admin.is_active else "désactivé"
    return jsonify({"message": f"Admin {status} avec succès", "is_active": admin.is_active})
    

@auth_bp.route('/admin/<int:id>', methods=['PUT'])
@jwt_required()
def update_admin(id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut modifier un admin"}), 403

    data = request.get_json()
    admin = User.query.get_or_404(id)
   
    if admin.role != 'admin':
        return jsonify({"error": "L'utilisateur n'est pas un admin"}), 400
   
    existing_user = User.query.filter_by(email=data['email']).first()
    if existing_user and existing_user.id != id:
        return jsonify({"error": "Cet email est déjà utilisé"}), 400
   
    admin.name = data['name']
    admin.email = data['email']
   
    if 'is_active' in data:
        admin.is_active = data['is_active']
       
    if 'password' in data and data['password']:
        admin.set_password(data['password'])
       
    db.session.commit()
    return jsonify({"message": "Admin mis à jour avec succès"})

@auth_bp.route('/receptionist/<int:id>', methods=['PUT'])
@jwt_required()
def update_receptionist(id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut modifier un réceptionniste"}), 403

    data = request.get_json()
    receptionist = User.query.get_or_404(id)
   
    if receptionist.role != 'receptionist' or receptionist.admin_id != current_user.id:
        return jsonify({"error": "L'utilisateur n'est pas un réceptionniste ou n'appartient pas à cet admin"}), 400
   
    existing_user = User.query.filter_by(email=data['email']).first()
    if existing_user and existing_user.id != id:
        return jsonify({"error": "Cet email est déjà utilisé"}), 400
   
    receptionist.name = data['name']
    receptionist.email = data['email']
    receptionist.phone_number = data.get('phone_number')
    receptionist.district = data.get('district')
    receptionist.salary = data.get('salary')
   
    if 'is_active' in data:
        receptionist.is_active = data['is_active']
       
    if 'password' in data and data['password']:
        receptionist.set_password(data['password'])
       
    db.session.commit()
    return jsonify({"message": "Réceptionniste mis à jour avec succès"})

@auth_bp.route('/admin/<int:id>', methods=['DELETE'])
@jwt_required()
def delete_admin(id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut supprimer un admin"}), 403

    admin = User.query.get_or_404(id)

    if admin.role != 'admin':
        return jsonify({"error": "L'utilisateur n'est pas un admin"}), 400

    # 🔹 Vérifier si l’admin est lié à un hôtel
    if admin.hotel:
        db.session.delete(admin.hotel)  # Supprimer l’hôtel lié

    # 🔹 Supprimer ensuite l’admin
    db.session.delete(admin)
    db.session.commit()

    return jsonify({"message": "Admin et hôtel associé supprimés avec succès"})


@auth_bp.route('/receptionist/<int:id>', methods=['DELETE'])
@jwt_required()
def delete_receptionist(id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut supprimer un réceptionniste"}), 403

    receptionist = User.query.get_or_404(id)
   
    if receptionist.role != 'receptionist' or receptionist.admin_id != current_user.id:
        return jsonify({"error": "L'utilisateur n'est pas un réceptionniste ou n'appartient pas à cet admin"}), 400
       
    db.session.delete(receptionist)
    db.session.commit()
    return jsonify({"message": "Réceptionniste supprimé avec succès"})

@auth_bp.route('/forgot-password', methods=['POST'])
def forgot_password():
    email = request.json.get('email')
    user = User.query.filter_by(email=email).first()
    
    if not user:
        return jsonify({"error": "Email non trouvé"}), 404
   
    token = generate_reset_token()
    user.reset_token = token
    db.session.commit()
   
    send_password_reset_email(email, token)
    
    return jsonify({"message": "Email de réinitialisation envoyé"}), 200






@auth_bp.route('/reset-password/<token>', methods=['POST'])
def reset_password(token):
    data = request.get_json()
    new_password = data.get('new_password')
    confirm_password = data.get('confirm_password')

    if not new_password or not confirm_password:
        return jsonify({"error": "Les champs 'new_password' et 'confirm_password' sont requis"}), 400

    if new_password != confirm_password:
        return jsonify({"error": "Les mots de passe ne correspondent pas"}), 400

    user = User.query.filter_by(reset_token=token).first()
    if not user:
        return jsonify({"error": "Token invalide ou expiré"}), 400

    user.set_password(new_password)
    user.reset_token = None
    db.session.commit()
   
    return jsonify({"message": "Mot de passe réinitialisé avec succès"}), 200





@auth_bp.route('/profile', methods=['GET'])
@jwt_required()
def get_profile():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hotel_name = None
    hotel_logo = None
    if current_user.role == 'admin' and current_user.hotel:
        hotel_name = current_user.hotel.name
        hotel_logo = current_user.hotel.logo
    elif current_user.role == 'receptionist' and current_user.admin and current_user.admin.hotel:
        hotel_name = current_user.admin.hotel.name
        hotel_logo = current_user.admin.hotel.logo

    return jsonify({
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role,
        "phone_number": current_user.phone_number,
        "district": current_user.district,
        "salary": current_user.salary,
        "hotel_name": hotel_name,
        "hotel_logo": hotel_logo
    })

@auth_bp.route('/profile', methods=['PUT'])
@jwt_required()
def update_profile():
    data = request.get_json()
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
   
    if not current_user.check_password(data.get('current_password', '')):
        return jsonify({"error": "Mot de passe actuel incorrect"}), 400
   
    if 'name' in data:
        current_user.name = data['name']
   
    if 'email' in data:
        existing_user = User.query.filter_by(email=data['email']).first()
        if existing_user and existing_user.id != current_user.id:
            return jsonify({"error": "Cet email est déjà utilisé"}), 400
        current_user.email = data['email']
   
    if current_user.role == 'receptionist':
        if 'phone_number' in data:
            current_user.phone_number = data['phone_number']
        if 'district' in data:
            current_user.district = data['district']
        if 'salary' in data:
            current_user.salary = data['salary']
   
    if 'new_password' in data and data['new_password']:
        if data['new_password'] != data.get('confirm_password', ''):
            return jsonify({"error": "Les mots de passe ne correspondent pas"}), 400
        current_user.set_password(data['new_password'])
   
    db.session.commit()
    return jsonify({"message": "Profil mis à jour avec succès"})

@auth_bp.route('/admin/count', methods=['GET'])
@jwt_required()
def count_admins():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir le nombre d'admins"}), 403

    admin_count = User.query.filter_by(role='admin').count()
    return jsonify({"total_admins": admin_count})

@auth_bp.route('/receptionistes/count', methods=['GET'])
@jwt_required()
def count_receptionists():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut voir le nombre de réceptionnistes"}), 403

    receptionist_count = User.query.filter_by(role='receptionist', admin_id=current_user.id).count()
    return jsonify({"total_receptionists": receptionist_count})

@auth_bp.route('/admin/active', methods=['GET'])
@jwt_required()
def get_active_admins():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir les admins actifs"}), 403

    active_admins = User.query.filter_by(role='admin', is_active=True).all()
    return jsonify([{
        "id": a.id,
        "name": a.name,
        "email": a.email,
        "is_active": a.is_active,
        "hotel_name": a.hotel.name if a.hotel else None
    } for a in active_admins])

@auth_bp.route('/receptionist/active', methods=['GET'])
@jwt_required()
def get_active_receptionists():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut voir les réceptionnistes actifs"}), 403

    active_receptionists = User.query.filter_by(role='receptionist', is_active=True, admin_id=current_user.id).all()
    return jsonify([{
        "id": r.id,
        "name": r.name,
        "email": r.email,
        "phone_number": r.phone_number,
        "district": r.district,
        "salary": r.salary,
        "is_active": r.is_active
    } for r in active_receptionists])
    
    
@auth_bp.route('/hotel/<int:id>', methods=['PUT'])
@jwt_required()
def update_hotel(id):
    """
    Mise à jour d'un hôtel — accessible uniquement au superadmin.
    Accepte form-data (pour logo) ou JSON.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut modifier un hôtel"}), 403

    hotel = Hotel.query.get_or_404(id)

    # Supporte JSON ou form-data (upload)
    data = request.get_json() if request.is_json else request.form

    # Champs modifiables
    if 'hotel_name' in data and data.get('hotel_name'):
        hotel.name = data.get('hotel_name')
    if 'country' in data:
        hotel.country = data.get('country')
    if 'city' in data:
        hotel.city = data.get('city')
    if 'address' in data:
        hotel.address = data.get('address')
    if 'phone' in data:
        hotel.phone = data.get('phone')
    if 'description' in data:
        hotel.description = data.get('description')
    if 'website' in data:
        hotel.website = data.get('website')
    if 'number_of_stars' in data and data.get('number_of_stars') is not None:
        try:
            hotel.number_of_stars = int(data.get('number_of_stars'))
        except (ValueError, TypeError):
            return jsonify({"error": "number_of_stars doit être un entier"}), 400

    # Changer l'admin par email (optionnel)
    new_admin_email = data.get('admin_email')
    if new_admin_email:
        new_admin = User.query.filter_by(email=new_admin_email, role='admin').first()
        if not new_admin:
            return jsonify({"error": "Admin non trouvé avec cet email"}), 404
        # si l'admin est déjà associé à un autre hôtel
        if hasattr(new_admin, 'hotel') and new_admin.hotel and new_admin.hotel.id != hotel.id:
            return jsonify({"error": "Cet admin est déjà associé à un autre hôtel"}), 400
        hotel.admin_id = new_admin.id

    # Traitement du fichier logo (multipart/form-data)
    logo_file = request.files.get('logo')
    if logo_file:
        filename = secure_filename(logo_file.filename)
        upload_dir = os.path.join(current_app.root_path, 'static/uploads')  # Correction: Chemin absolu avec root_path
        os.makedirs(upload_dir, exist_ok=True)
        logo_path = os.path.join(upload_dir, filename)
        try:
            # Supprime l'ancien logo si présent (avec chemin absolu)
            if hotel.logo:
                old_logo_path = os.path.join(current_app.root_path, hotel.logo)
                if os.path.exists(old_logo_path):
                    try:
                        os.remove(old_logo_path)
                    except Exception:
                        current_app.logger.warning("Impossible de supprimer l'ancien logo.")
            logo_file.save(logo_path)
            hotel.logo = f'static/uploads/{filename}'  # Stocker relatif
        except Exception as e:
            current_app.logger.error(f"Erreur enregistrement logo: {e}")
            return jsonify({"error": "Impossible d'enregistrer le logo"}), 500

    # Option: mise à jour du statut actif si fourni
    if 'is_active' in data:
        # vérifier que le modèle Hotel a ce champ
        if not hasattr(hotel, 'is_active'):
            return jsonify({"error": "Champ 'is_active' non présent sur Hotel"}), 400
        hotel.is_active = bool(data.get('is_active'))

    try:
        db.session.commit()
        current_app.logger.info(f"Hôtel {hotel.id} mis à jour par {current_user.email}")
        return jsonify({"message": "Hôtel mis à jour avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la mise à jour de l'hôtel: {e}")
        return jsonify({"error": "Erreur interne du serveur"}), 500


@auth_bp.route('/hotel/<int:id>/activate', methods=['PUT'])
@jwt_required()
def set_hotel_active(id):
    """
    Active / désactive un hôtel (superadmin uniquement).
    Body JSON attendu: {"is_active": true} ou {"is_active": false}
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut activer/désactiver un hôtel"}), 403

    hotel = Hotel.query.get_or_404(id)

    data = request.get_json() or {}
    if 'is_active' not in data:
        return jsonify({"error": "Le champ 'is_active' est requis (true/false)"}), 400

    if not hasattr(hotel, 'is_active'):
        return jsonify({"error": "Champ 'is_active' absent sur Hotel"}), 400

    hotel.is_active = bool(data.get('is_active'))
    try:
        db.session.commit()
        state = "activé" if hotel.is_active else "désactivé"
        current_app.logger.info(f"Hôtel {hotel.id} {state} par {current_user.email}")
        return jsonify({"message": f"Hôtel {state} avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors activation/désactivation: {e}")
        return jsonify({"error": "Erreur interne du serveur"}), 500


@auth_bp.route('/hotel/<int:id>', methods=['DELETE'])
@jwt_required()
def delete_hotel(id):
    """
    Supprime un hôtel (superadmin uniquement).
    Attention: peut casser des FK si d'autres tables référencent l'hôtel.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut supprimer un hôtel"}), 403

    hotel = Hotel.query.get_or_404(id)

    # supprimer le fichier logo si présent (avec chemin absolu)
    if hotel.logo:
        logo_full_path = os.path.join(current_app.root_path, hotel.logo)
        if os.path.exists(logo_full_path):
            try:
                os.remove(logo_full_path)
            except Exception:
                current_app.logger.warning("Impossible de supprimer le fichier logo du disque.")

    try:
        db.session.delete(hotel)
        db.session.commit()
        current_app.logger.info(f"Hôtel {id} supprimé par {current_user.email}")
        return jsonify({"message": "Hôtel supprimé avec succès"}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la suppression de l'hôtel: {e}")
        return jsonify({"error": "Impossible de supprimer l'hôtel (contrainte FK possible)"}), 500

@auth_bp.route('/hotel/<int:id>', methods=['GET'])
@jwt_required()
def get_hotel_by_id(id):
    """
    Récupère les détails d'un hôtel spécifique par ID.
    Accessible uniquement au superadmin.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir un hôtel spécifique"}), 403

    hotel = Hotel.query.get_or_404(id)

    logo_url = None
    if hotel.logo:
        parsed_url = urlparse(hotel.logo)
        if parsed_url.scheme in ('http', 'https'):
            # C'est une URL absolue, on la garde telle quelle
            logo_url = hotel.logo
        else:
            # Ici on traite un chemin local — on enlève un éventuel doublon static/uploads
            filename = hotel.logo
            # Nettoyer le chemin en retirant doublons
            if filename.startswith('static/uploads/'):
                filename = filename[len('static/uploads/'):]
            # On construit l'URL absolue
            logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

    return jsonify({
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
        "created_at": hotel.created_at.isoformat(),
        "admin_name": hotel.admin.name if hotel.admin else None,
        "is_active": getattr(hotel, 'is_active', True)
    }), 200
    
@auth_bp.route('/public/hotel/<int:id>', methods=['GET'])
def get_public_hotel_details(id):
    """
    Endpoint public pour afficher les détails d'un hôtel spécifique par ID.
    Accessible sans authentification, mais seulement pour les hôtels actifs.
    Retourne également le nom de l'admin associé.
    """
    hotel = Hotel.query.get(id)
    if not hotel:
        return jsonify({"error": "Hôtel non trouvé"}), 404

    # Vérifier si actif (default True si champ absent)
    is_active = getattr(hotel, 'is_active', True)
    if not is_active:
        return jsonify({"error": "Hôtel non trouvé"}), 404  # Masque l'inactivité pour sécurité

    logo_url = None
    if hotel.logo:
        parsed_url = urlparse(hotel.logo)
        if parsed_url.scheme in ('http', 'https'):
            logo_url = hotel.logo
        else:
            filename = hotel.logo
            if filename.startswith('static/uploads/'):
                filename = filename[len('static/uploads/'):]
            logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

    return jsonify({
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
        "created_at": hotel.created_at.isoformat(),
        "admin_name": hotel.admin.name if hotel.admin else None
    }), 200
    
@auth_bp.route('/receptionist/<int:id>/toggle-active', methods=['PATCH'])
@jwt_required()
def toggle_receptionist_active(id):
    """
    Active ou désactive un réceptionniste.
    Seul l'admin qui a créé le réceptionniste peut effectuer cette action.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seul un admin peut activer/désactiver un réceptionniste"}), 403

    receptionist = User.query.get_or_404(id)

    # Vérifier que c'est bien un réceptionniste et qu'il appartient à cet admin
    if receptionist.role != 'receptionist':
        return jsonify({"error": "L'utilisateur n'est pas un réceptionniste"}), 400
        
    if receptionist.admin_id != current_user.id:
        return jsonify({"error": "Vous ne pouvez pas modifier ce réceptionniste car il n'a pas été créé par vous"}), 403

    # Inverser l'état actif/inactif
    receptionist.is_active = not receptionist.is_active
    db.session.commit()

    status = "activé" if receptionist.is_active else "désactivé"
    return jsonify({
        "message": f"Réceptionniste {status} avec succès", 
        "is_active": receptionist.is_active,
        "receptionist_name": receptionist.name,
        "receptionist_email": receptionist.email
    }), 200    
    
@auth_bp.route('/admin/profile', methods=['GET'])
@jwt_required()
def get_admin_profile():
    """
    Endpoint pour qu'un admin récupère ses informations personnelles et son hôtel.
    Accessible uniquement aux admins.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seuls les admins peuvent accéder à ce profil"}), 403

    # Récupération des informations de l'hôtel associé
    hotel_info = None
    if current_user.hotel:
        hotel = current_user.hotel
        logo_url = None
        if hotel.logo:
            parsed_url = urlparse(hotel.logo)
            if parsed_url.scheme in ('http', 'https'):
                logo_url = hotel.logo
            else:
                filename = hotel.logo
                if filename.startswith('static/uploads/'):
                    filename = filename[len('static/uploads/'):]
                logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

        hotel_info = {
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
            "created_at": hotel.created_at.isoformat() if hotel.created_at else None
        }

    # Compter les réceptionnistes de cet admin
    total_receptionists = User.query.filter_by(role='receptionist', admin_id=current_user.id).count()
    active_receptionists = User.query.filter_by(role='receptionist', admin_id=current_user.id, is_active=True).count()

    admin_profile = {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "is_active": current_user.is_active,
        "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        "hotel": hotel_info,
        "receptionists_stats": {
            "total_receptionists": total_receptionists,
            "active_receptionists": active_receptionists
        }
    }

    return jsonify(admin_profile), 200


@auth_bp.route('/admin/profile', methods=['PUT'])
@jwt_required()
def update_admin_profile():
    """
    Endpoint pour qu'un admin mette à jour ses informations personnelles.
    Accessible uniquement aux admins pour leur propre profil.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seuls les admins peuvent modifier ce profil"}), 403

    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400

    # Validation du mot de passe actuel si fourni
    if 'current_password' in data:
        if not current_user.check_password(data.get('current_password', '')):
            return jsonify({"error": "Mot de passe actuel incorrect"}), 400

    try:
        # Mettre à jour le nom
        if "name" in data and data["name"]:
            if len(data["name"].strip()) < 2:
                return jsonify({"error": "Le nom doit contenir au moins 2 caractères"}), 400
            current_user.name = data["name"].strip()

        # Mettre à jour l'email
        if "email" in data and data["email"]:
            # Validation format email
            import re
            email_regex = r'^[^\s@]+@[^\s@]+\.[^\s@]+$'
            if not re.match(email_regex, data["email"]):
                return jsonify({"error": "Format d'email invalide"}), 400
                
            # Vérifier si l'email n'est pas déjà utilisé par un autre utilisateur
            existing_user = User.query.filter(User.email == data["email"], User.id != current_user.id).first()
            if existing_user:
                return jsonify({"error": "Cet email est déjà utilisé"}), 400
            current_user.email = data["email"]

        # Mettre à jour le mot de passe (nécessite current_password)
        if "new_password" in data and data["new_password"]:
            if 'current_password' not in data:
                return jsonify({"error": "Le mot de passe actuel est requis pour changer le mot de passe"}), 400
                
            if "confirm_password" in data:
                if data["new_password"] != data["confirm_password"]:
                    return jsonify({"error": "Les mots de passe ne correspondent pas"}), 400
            
            if len(data["new_password"]) < 6:
                return jsonify({"error": "Le nouveau mot de passe doit contenir au moins 6 caractères"}), 400
                
            current_user.set_password(data["new_password"])

        db.session.commit()
        current_app.logger.info(f"Profil admin mis à jour: {current_user.email}")
        return jsonify({"message": "Profil mis à jour avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la mise à jour du profil admin: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500


@auth_bp.route('/admin/change-password', methods=['POST'])
@jwt_required()
def admin_change_password():
    """
    Endpoint dédié pour qu'un admin change son mot de passe.
    Nécessite l'ancien mot de passe pour validation.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'admin':
        return jsonify({"error": "Accès refusé: seuls les admins peuvent utiliser cette fonctionnalité"}), 403

    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400

    # Validation des champs requis
    required_fields = ['current_password', 'new_password', 'confirm_password']
    for field in required_fields:
        if field not in data or not data[field]:
            return jsonify({"error": f"Le champ '{field}' est requis"}), 400

    # Vérification du mot de passe actuel
    if not current_user.check_password(data['current_password']):
        return jsonify({"error": "Mot de passe actuel incorrect"}), 400

    # Vérification de la correspondance des nouveaux mots de passe
    if data['new_password'] != data['confirm_password']:
        return jsonify({"error": "Les nouveaux mots de passe ne correspondent pas"}), 400

    # Validation de la robustesse du nouveau mot de passe
    if len(data['new_password']) < 6:
        return jsonify({"error": "Le nouveau mot de passe doit contenir au moins 6 caractères"}), 400

    # Vérifier que le nouveau mot de passe est différent de l'ancien
    if current_user.check_password(data['new_password']):
        return jsonify({"error": "Le nouveau mot de passe doit être différent de l'ancien"}), 400

    try:
        current_user.set_password(data['new_password'])
        db.session.commit()
        current_app.logger.info(f"Mot de passe changé pour admin: {current_user.email}")
        return jsonify({"message": "Mot de passe changé avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors du changement de mot de passe admin: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500  
    
    
    
    
    

@auth_bp.route('/receptionist/count', methods=['GET'])
@jwt_required()
def count_all_receptionists_system():  
    """
    Compte TOUS les réceptionnistes du système.
    Accessible uniquement au superadmin.
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    if not current_user or current_user.role != 'superadmin':
        return jsonify({"error": "Accès refusé: seul un superadmin peut voir le nombre total de réceptionnistes"}), 403

    total = User.query.filter_by(role='receptionist').count()
    return jsonify({"total_receptionists": total}), 200


@auth_bp.route('/receptionist/profile', methods=['GET'])
@jwt_required()
def get_receptionist_profile():
    """
    Endpoint pour qu'un réceptionniste récupère ses informations personnelles et celles de l'hôtel associé.
    Accessible uniquement aux réceptionnistes.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'receptionist':
        return jsonify({"error": "Accès refusé: seuls les réceptionnistes peuvent accéder à ce profil"}), 403

    # Récupération des informations de l'hôtel via l'admin associé
    hotel_info = None
    if current_user.admin and current_user.admin.hotel:
        hotel = current_user.admin.hotel
        logo_url = None
        if hotel.logo:
            parsed_url = urlparse(hotel.logo)
            if parsed_url.scheme in ('http', 'https'):
                logo_url = hotel.logo
            else:
                filename = hotel.logo
                if filename.startswith('static/uploads/'):
                    filename = filename[len('static/uploads/'):]
                logo_url = url_for('static', filename=f'uploads/{filename}', _external=True)

        hotel_info = {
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
            "created_at": hotel.created_at.isoformat() if hotel.created_at else None
        }

    receptionist_profile = {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "phone_number": current_user.phone_number,
        "district": current_user.district,
        "salary": current_user.salary,
        "is_active": current_user.is_active,
        "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        "hotel": hotel_info,
        "admin_name": current_user.admin.name if current_user.admin else None
    }

    return jsonify(receptionist_profile), 200


@auth_bp.route('/receptionist/profile', methods=['PUT'])
@jwt_required()
def update_receptionist_profile():
    """
    Endpoint pour qu'un réceptionniste mette à jour ses informations personnelles.
    Accessible uniquement aux réceptionnistes pour leur propre profil.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'receptionist':
        return jsonify({"error": "Accès refusé: seuls les réceptionnistes peuvent modifier ce profil"}), 403

    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400

    # Validation du mot de passe actuel si fourni
    if 'current_password' in data:
        if not current_user.check_password(data.get('current_password', '')):
            return jsonify({"error": "Mot de passe actuel incorrect"}), 400

    try:
        # Mettre à jour le nom
        if "name" in data and data["name"]:
            if len(data["name"].strip()) < 2:
                return jsonify({"error": "Le nom doit contenir au moins 2 caractères"}), 400
            current_user.name = data["name"].strip()

        # Mettre à jour l'email
        if "email" in data and data["email"]:
            # Validation format email
            import re
            email_regex = r'^[^\s@]+@[^\s@]+\.[^\s@]+$'
            if not re.match(email_regex, data["email"]):
                return jsonify({"error": "Format d'email invalide"}), 400
                
            # Vérifier si l'email n'est pas déjà utilisé par un autre utilisateur
            existing_user = User.query.filter(User.email == data["email"], User.id != current_user.id).first()
            if existing_user:
                return jsonify({"error": "Cet email est déjà utilisé"}), 400
            current_user.email = data["email"]

        # Mettre à jour les champs spécifiques aux réceptionnistes
        if "phone_number" in data:
            current_user.phone_number = data["phone_number"]

        if "district" in data:
            current_user.district = data["district"]

        # Note: Le salaire ne peut pas être mis à jour par le réceptionniste lui-même (seul l'admin peut le faire)
        # if "salary" in data:
        #     current_user.salary = data["salary"]

        # Mettre à jour le mot de passe (nécessite current_password)
        if "new_password" in data and data["new_password"]:
            if 'current_password' not in data:
                return jsonify({"error": "Le mot de passe actuel est requis pour changer le mot de passe"}), 400
                
            if "confirm_password" in data:
                if data["new_password"] != data["confirm_password"]:
                    return jsonify({"error": "Les mots de passe ne correspondent pas"}), 400
            
            if len(data["new_password"]) < 6:
                return jsonify({"error": "Le nouveau mot de passe doit contenir au moins 6 caractères"}), 400
                
            current_user.set_password(data["new_password"])

        db.session.commit()
        current_app.logger.info(f"Profil réceptionniste mis à jour: {current_user.email}")
        return jsonify({"message": "Profil mis à jour avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors de la mise à jour du profil réceptionniste: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500


@auth_bp.route('/receptionist/change-password', methods=['POST'])
@jwt_required()
def receptionist_change_password():
    """
    Endpoint dédié pour qu'un réceptionniste change son mot de passe.
    Nécessite l'ancien mot de passe pour validation.
    """
    current_user_email = get_jwt_identity()
    current_user = User.query.filter_by(email=current_user_email).first()

    if not current_user:
        return jsonify({"error": "Utilisateur non trouvé"}), 404

    if current_user.role != 'receptionist':
        return jsonify({"error": "Accès refusé: seuls les réceptionnistes peuvent utiliser cette fonctionnalité"}), 403

    data = request.get_json()
    if not data:
        return jsonify({"error": "Aucune donnée fournie"}), 400

    # Validation des champs requis
    required_fields = ['current_password', 'new_password', 'confirm_password']
    for field in required_fields:
        if field not in data or not data[field]:
            return jsonify({"error": f"Le champ '{field}' est requis"}), 400

    # Vérification du mot de passe actuel
    if not current_user.check_password(data['current_password']):
        return jsonify({"error": "Mot de passe actuel incorrect"}), 400

    # Vérification de la correspondance des nouveaux mots de passe
    if data['new_password'] != data['confirm_password']:
        return jsonify({"error": "Les nouveaux mots de passe ne correspondent pas"}), 400

    # Validation de la robustesse du nouveau mot de passe
    if len(data['new_password']) < 6:
        return jsonify({"error": "Le nouveau mot de passe doit contenir au moins 6 caractères"}), 400

    # Vérifier que le nouveau mot de passe est différent de l'ancien
    if current_user.check_password(data['new_password']):
        return jsonify({"error": "Le nouveau mot de passe doit être différent de l'ancien"}), 400

    try:
        current_user.set_password(data['new_password'])
        db.session.commit()
        current_app.logger.info(f"Mot de passe changé pour réceptionniste: {current_user.email}")
        return jsonify({"message": "Mot de passe changé avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Erreur lors du changement de mot de passe réceptionniste: {str(e)}")
        return jsonify({"error": "Erreur interne du serveur"}), 500
