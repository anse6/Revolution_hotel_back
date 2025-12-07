# apartments.py (ou le fichier contenant le blueprint apartments_bp)
from flask import Blueprint, request, jsonify, current_app, url_for
from flask_jwt_extended import jwt_required, get_jwt_identity
from .models import Apartment
from app.modules.auth.models import User, Hotel
from app.modules.roomreservation.models import Notification
from app.modules.apartmentreservation.models import ApartmentReservation
from app.extensions import db
import logging
import os
import uuid
from werkzeug.utils import secure_filename
from PIL import Image
import io
import json

apartments_bp = Blueprint('apartments', __name__, url_prefix='/api/apartments')

# Configuration pour les uploads
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def resize_image(image_data, max_size=(800, 600)):
    """Redimensionne l'image pour optimiser le stockage"""
    try:
        image = Image.open(io.BytesIO(image_data))
        # Convertir en RGB si nécessaire
        if image.mode in ('RGBA', 'LA', 'P'):
            image = image.convert('RGB')
        
        # Redimensionner en gardant les proportions
        image.thumbnail(max_size, Image.Resampling.LANCZOS)
        
        # Sauvegarder en JPEG optimisé
        output = io.BytesIO()
        image.save(output, format='JPEG', quality=85, optimize=True)
        return output.getvalue()
    except Exception as e:
        logging.error(f"Erreur redimensionnement image: {str(e)}")
        return None

def process_uploaded_images(files, hotel_id):
    """Traite les images uploadées et retourne les URLs - MÊME LOGIQUE QUE LES CHAMBRES"""
    uploaded_images = []
    
    if not files:
        return uploaded_images
    
    # Créer le dossier d'upload dans static/uploads (même que les chambres)
    upload_folder = os.path.join(current_app.root_path, 'static/uploads')
    os.makedirs(upload_folder, exist_ok=True)
    
    for file in files:
        if file and file.filename != '' and allowed_file(file.filename):
            try:
                # Vérifier la taille du fichier
                file.seek(0, os.SEEK_END)
                file_size = file.tell()
                file.seek(0)
                
                if file_size > MAX_FILE_SIZE:
                    raise ValueError(f"Le fichier {file.filename} est trop volumineux (max 5MB)")
                
                # Utiliser le nom de fichier original sécurisé
                original_filename = secure_filename(file.filename)
                file_extension = original_filename.rsplit('.', 1)[1].lower()
                base_name = original_filename.rsplit('.', 1)[0]
                unique_filename = original_filename
                
                # Vérifier si le fichier existe déjà, ajouter un suffixe si nécessaire
                counter = 1
                while os.path.exists(os.path.join(upload_folder, unique_filename)):
                    unique_filename = f"{base_name}_{counter}.{file_extension}"
                    counter += 1
                
                # Lire et redimensionner l'image
                file_data = file.read()
                resized_data = resize_image(file_data)
                
                if resized_data is None:
                    raise ValueError(f"Erreur lors du traitement de l'image {file.filename}")
                
                # Sauvegarder le fichier redimensionné
                file_path = os.path.join(upload_folder, unique_filename)
                with open(file_path, 'wb') as f:
                    f.write(resized_data)
                
                # Chemin relatif pour la base de données (MÊME FORMAT QUE LES CHAMBRES)
                relative_path = f'static/uploads/{unique_filename}'
                uploaded_images.append(relative_path)
                
            except Exception as e:
                logging.error(f"Erreur upload image {file.filename}: {str(e)}")
                raise e
    
    return uploaded_images

@apartments_bp.route('/upload-images', methods=['POST'])
@jwt_required()
def upload_images():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel:
        return jsonify({"error": "Accès refusé: seul un admin peut uploader des images"}), 403
    
    # Vérifier qu'il y a des fichiers
    if 'images' not in request.files:
        return jsonify({"error": "Aucune image fournie"}), 400
    
    files = request.files.getlist('images')
    if not files or all(f.filename == '' for f in files):
        return jsonify({"error": "Aucune image sélectionnée"}), 400
    
    try:
        uploaded_images = process_uploaded_images(files, current_user.hotel.id)
        
        # Générer les URLs absolues pour la réponse
        image_urls = []
        for image_path in uploaded_images:
            # Nettoyer le chemin pour url_for
            filename = image_path
            if filename.startswith('static/uploads/'):
                filename = filename[len('static/uploads/'):]
            image_urls.append(url_for('static', filename=f'uploads/{filename}', _external=True))
        
        return jsonify({
            "message": f"{len(uploaded_images)} image(s) uploadée(s) avec succès",
            "images": [{"url": url} for url in image_urls]
        }), 200
        
    except Exception as e:
        logging.error(f"Erreur upload images: {str(e)}")
        return jsonify({"error": str(e)}), 500

@apartments_bp.route('/create', methods=['POST'])
@jwt_required()
def create_apartment():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    # Seul un admin peut créer un appartement dans son hôtel
    if current_user.role != 'admin' or not current_user.hotel:
        return jsonify({"error": "Accès refusé: seul un admin peut créer un appartement"}), 403
    
    try:
        # Récupérer les données du formulaire
        title = request.form.get('title')
        apartment_type = request.form.get('apartment_type')
        capacity = request.form.get('capacity')
        price_per_night = request.form.get('price_per_night')
        status = request.form.get('status', 'Disponible')
        description = request.form.get('description', '')
        
        # Traiter les amenities (peuvent être envoyées comme JSON string ou comme champs multiples)
        amenities = []
        if 'amenities' in request.form:
            amenities_data = request.form.get('amenities')
            try:
                # Essayer de parser comme JSON
                amenities = json.loads(amenities_data) if amenities_data else []
            except json.JSONDecodeError:
                # Si ce n'est pas du JSON, traiter comme une chaîne simple
                amenities = [amenities_data] if amenities_data else []
        
        # Récupérer les amenities multiples si envoyées séparément
        amenities_list = request.form.getlist('amenities[]')
        if amenities_list:
            amenities.extend(amenities_list)
        
        # Validation des données obligatoires
        if not all([title, apartment_type, capacity, price_per_night]):
            return jsonify({"error": "Champs manquants: title, apartment_type, capacity, price_per_night sont requis"}), 400
        
        # Validation des types
        try:
            capacity = int(capacity)
            price_per_night = float(price_per_night)
        except ValueError:
            return jsonify({"error": "Format invalide pour capacity ou price_per_night"}), 400
        
        # Traiter les images uploadées (MÊME LOGIQUE QUE LES CHAMBRES)
        image_urls = []
        if 'images' in request.files:
            files = request.files.getlist('images')
            if files and not all(f.filename == '' for f in files):
                try:
                    image_urls = process_uploaded_images(files, current_user.hotel.id)
                except Exception as e:
                    return jsonify({"error": f"Erreur lors de l'upload des images: {str(e)}"}), 500
        
        # Créer l'appartement
        apartment = Apartment(
            title=title,
            apartment_type=apartment_type,
            capacity=capacity,
            price_per_night=price_per_night,
            status=status,
            amenities=amenities,
            description=description,
            images=image_urls,
            hotel_id=current_user.hotel.id
        )
        
        db.session.add(apartment)
        db.session.commit()
        
        logging.info(f"Appartement créé: {apartment.reference} par {current_user.email}")
        return jsonify({
            "message": "Appartement créé avec succès",
            "apartment": apartment.to_dict(),
            "uploaded_images": len(image_urls)
        }), 201
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création appartement: {str(e)}")
        return jsonify({"error": f"Erreur lors de la création de l'appartement: {str(e)}"}), 500

@apartments_bp.route('/<int:apartment_id>/add-images', methods=['POST'])
@jwt_required()
def add_images_to_apartment(apartment_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    apartment = Apartment.query.get_or_404(apartment_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
        return jsonify({"error": "Accès refusé"}), 403
    
    try:
        # Traiter les nouvelles images uploadées
        new_image_urls = []
        if 'images' in request.files:
            files = request.files.getlist('images')
            if files and not all(f.filename == '' for f in files):
                new_image_urls = process_uploaded_images(files, current_user.hotel.id)
        
        # Ou traiter les URLs fournies en JSON
        if request.is_json:
            data = request.get_json()
            if 'image_urls' in data:
                new_image_urls.extend(data['image_urls'])
        
        if not new_image_urls:
            return jsonify({"error": "Aucune image fournie"}), 400
        
        # Ajouter les nouvelles images aux existantes
        current_images = apartment.images or []
        
        # Éviter les doublons
        for img_url in new_image_urls:
            if img_url not in current_images:
                current_images.append(img_url)
        
        apartment.images = current_images
        db.session.commit()
        
        return jsonify({
            "message": f"{len(new_image_urls)} image(s) ajoutée(s) avec succès",
            "apartment": apartment.to_dict()
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur ajout images: {str(e)}")
        return jsonify({"error": f"Erreur lors de l'ajout des images: {str(e)}"}), 500

@apartments_bp.route('/<int:apartment_id>/remove-image', methods=['DELETE'])
@jwt_required()
def remove_image_from_apartment(apartment_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    apartment = Apartment.query.get_or_404(apartment_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
        return jsonify({"error": "Accès refusé"}), 403
    
    data = request.get_json()
    if not data or 'image_url' not in data:
        return jsonify({"error": "URL de l'image manquante"}), 400
    
    try:
        current_images = apartment.images or []
        image_url = data['image_url']

        # Normaliser l'URL : si c'est une URL absolue -> extraire le chemin relatif
        if image_url.startswith("http"):
            if "/static/" in image_url:
                image_url = "static/" + image_url.split("/static/")[-1]

        # Vérifier si l'image est bien en base
        if image_url in current_images:
            current_images.remove(image_url)
            apartment.images = current_images
            db.session.commit()

            # Supprimer le fichier physique depuis le dossier /static/uploads
            try:
                file_path = os.path.join(current_app.root_path, image_url)
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logging.info(f"Image supprimée du disque: {file_path}")
                else:
                    logging.warning(f"Fichier introuvable sur disque: {file_path}")
            except Exception as e:
                logging.warning(f"Impossible de supprimer physiquement {image_url}: {str(e)}")
            
            return jsonify({
                "message": "Image supprimée avec succès",
                "apartment": apartment.to_dict()
            }), 200
        else:
            return jsonify({"error": "Image non trouvée en base"}), 404

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur suppression image: {str(e)}")
        return jsonify({"error": "Erreur lors de la suppression de l'image"}), 500
    
    
    
    
@apartments_bp.route('/voir', methods=['GET'])
@jwt_required()
def get_apartments():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    # Déterminer l'hôtel concerné
    if current_user.role == 'admin':
        hotel_id = current_user.hotel.id if current_user.hotel else None
    elif current_user.role == 'receptionist':
        hotel_id = current_user.admin.hotel.id if current_user.admin and current_user.admin.hotel else None
    else:
        return jsonify({"error": "Accès refusé"}), 403
    
    if not hotel_id:
        return jsonify({"error": "Aucun hôtel associé"}), 404
    
    # Filtrer par statut si spécifié
    status_filter = request.args.get('status')
    query = Apartment.query.filter_by(hotel_id=hotel_id)
    
    if status_filter:
        query = query.filter_by(status=status_filter)
    
    # ✅ Trier les appartements les plus récents en premier
    query = query.order_by(Apartment.created_at.desc())
    
    apartments = query.all()
    return jsonify([apartment.to_dict() for apartment in apartments]), 200

@apartments_bp.route('/<int:apartment_id>', methods=['GET'])
@jwt_required()
def get_apartment(apartment_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    apartment = Apartment.query.get_or_404(apartment_id)
    
    # Vérifier que l'utilisateur a accès à cet appartement
    if current_user.role == 'admin':
        if not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
            return jsonify({"error": "Accès refusé: cet appartement ne fait pas partie de votre hôtel"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or not current_user.admin.hotel or current_user.admin.hotel.id != apartment.hotel_id:
            return jsonify({"error": "Accès refusé: cet appartement ne fait pas partie de votre hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé"}), 403
    
    return jsonify(apartment.to_dict()), 200


@apartments_bp.route('/<int:apartment_id>', methods=['PUT'])
@jwt_required()
def update_apartment(apartment_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    apartment = Apartment.query.get_or_404(apartment_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut modifier cet appartement"}), 403
    
    try:
        # Support pour form-data ET JSON
        if request.is_json:
            data = request.get_json()
            updatable_fields = ['title', 'apartment_type', 'capacity', 'price_per_night', 'status', 
                                'amenities', 'description', 'images']
            
            for field in updatable_fields:
                if field in data:
                    if field == 'capacity':
                        setattr(apartment, field, int(data[field]))
                    elif field == 'price_per_night':
                        setattr(apartment, field, float(data[field]))
                    else:
                        setattr(apartment, field, data[field])
        else:
            # Traitement form-data
            if request.form.get('title'):
                apartment.title = request.form.get('title')
            if request.form.get('apartment_type'):
                apartment.apartment_type = request.form.get('apartment_type')
            if request.form.get('capacity'):
                apartment.capacity = int(request.form.get('capacity'))
            if request.form.get('price_per_night'):
                apartment.price_per_night = float(request.form.get('price_per_night'))
            if request.form.get('status'):
                apartment.status = request.form.get('status')
            if request.form.get('description'):
                apartment.description = request.form.get('description')
            
            # Traiter les amenities
            if 'amenities' in request.form:
                amenities_data = request.form.get('amenities')
                try:
                    apartment.amenities = json.loads(amenities_data) if amenities_data else []
                except json.JSONDecodeError:
                    apartment.amenities = [amenities_data] if amenities_data else []
            
            # Traiter les images existantes (URLs à conserver)
            existing_images = []
            if 'existing_images' in request.form:
                try:
                    existing_images = json.loads(request.form.get('existing_images'))
                except json.JSONDecodeError:
                    existing_images = []
            
            # ✅ AJOUT : Normaliser existing_images pour gérer les URLs complètes (ex: http://... -> static/uploads/...)
            normalized_existing = []
            for img in existing_images:
                if img.startswith("http"):
                    if "/static/" in img:
                        normalized = "static/" + img.split("/static/")[-1]
                        normalized_existing.append(normalized)
                    else:
                        normalized_existing.append(img)  # Garde si déjà bon (rare)
                else:
                    normalized_existing.append(img)
            existing_images = normalized_existing
            # Log optionnel pour debug (enlève-le en prod si tu veux)
            logging.info(f"Images normalisées pour appartement: {existing_images}")
            
            # Traiter les nouvelles images uploadées
            new_image_urls = []
            if 'images' in request.files:
                files = request.files.getlist('images')
                if files and not all(f.filename == '' for f in files):
                    new_image_urls = process_uploaded_images(files, current_user.hotel.id)
            
            # Synchroniser la liste des images
            # Supprimer les fichiers physiques des images qui ne sont plus dans existing_images
            current_images = apartment.images or []
            for img_url in current_images:
                if img_url not in existing_images:
                    try:
                        file_path = os.path.join(current_app.root_path, img_url.lstrip('/'))
                        if os.path.exists(file_path):
                            os.remove(file_path)
                            logging.info(f"Image supprimée physiquement (non conservée): {img_url}")
                    except Exception as e:
                        logging.warning(f"Impossible de supprimer le fichier {img_url}: {str(e)}")
            
            # Mettre à jour la liste des images
            apartment.images = existing_images + new_image_urls
        
        db.session.commit()
        logging.info(f"Appartement mis à jour: {apartment.reference} par {current_user.email}")
        return jsonify(apartment.to_dict()), 200
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur mise à jour appartement: {str(e)}")
        return jsonify({"error": f"Erreur lors de la mise à jour de l'appartement: {str(e)}"}), 500
 
@apartments_bp.route('/<int:apartment_id>', methods=['DELETE'])
@jwt_required()
def delete_apartment(apartment_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    apartment = Apartment.query.get_or_404(apartment_id)

    # 🔐 Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut supprimer cet appartement"}), 403

    try:
        # 🔹 Vérifier si l'appartement a des réservations actives (non annulées)
        active_reservations = ApartmentReservation.query.filter(
            ApartmentReservation.apartment_id == apartment.id,
            ApartmentReservation.reservation_status != 'canceled'
        ).count()

        if active_reservations > 0:
            return jsonify({
                "error": "Impossible de supprimer cet appartement : il est actuellement réservé."
            }), 400

        # 🔹 Supprimer les images associées
        if apartment.images:
            for image_url in apartment.images:
                try:
                    file_path = os.path.join(current_app.root_path, image_url.lstrip('/'))
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        logging.info(f"Image supprimée du disque: {file_path}")
                except Exception as e:
                    logging.warning(f"Impossible de supprimer le fichier {image_url}: {str(e)}")

        # 🔹 Supprimer les notifications liées aux réservations (au cas où)
        reservation_ids = [
            r.id for r in ApartmentReservation.query.filter_by(apartment_id=apartment.id).all()
        ]
        if reservation_ids:
            Notification.query.filter(Notification.reservation_id.in_(reservation_ids)).delete()

        # 🔹 Supprimer toutes les réservations annulées (seulement celles-là)
        ApartmentReservation.query.filter_by(apartment_id=apartment.id, reservation_status='canceled').delete()

        # 🔹 Supprimer l'appartement lui-même
        db.session.delete(apartment)
        db.session.commit()

        logging.info(f"Appartement supprimé: {apartment.reference} par {current_user.email}")
        return jsonify({"message": "Appartement supprimé avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur suppression appartement: {str(e)}")
        return jsonify({"error": "Erreur lors de la suppression de l'appartement"}), 500

    
    
    

@apartments_bp.route('/types', methods=['GET'])
@jwt_required()
def get_apartment_types():
    # Retourne les types d'appartement disponibles
    apartment_types = [
        {"value": "Studio", "label": "Studio"},
        {"value": "T1", "label": "T1 - 1 pièce"},
        {"value": "T2", "label": "T2 - 2 pièces"},
        {"value": "T3", "label": "T3 - 3 pièces"},
        {"value": "T4", "label": "T4 - 4 pièces"},
        {"value": "T5", "label": "T5 - 5 pièces"},
        {"value": "Duplex", "label": "Duplex"},
        {"value": "Penthouse", "label": "Penthouse"}
    ]
    return jsonify(apartment_types), 200

@apartments_bp.route('/statuses', methods=['GET'])
@jwt_required()
def get_apartment_statuses():
    # Retourne les statuts disponibles pour les appartements
    statuses = [
        {"value": "Disponible", "label": "Disponible"},
        {"value": "Occupé", "label": "Occupé"},
        {"value": "Réservé", "label": "Réservé"},
        {"value": "En maintenance", "label": "En maintenance"},
        {"value": "Hors service", "label": "Hors service"}
    ]
    return jsonify(statuses), 200






@apartments_bp.route('/<int:apartment_id>/change-status', methods=['PUT'])
@jwt_required()
def change_apartment_status(apartment_id):
    """
    Permet à l'admin de changer le statut d'un appartement
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    apartment = Apartment.query.get_or_404(apartment_id)

    # Vérifier que c'est bien l'admin de l'hôtel propriétaire
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != apartment.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut changer le statut"}), 403

    data = request.get_json()
    if not data or "status" not in data:
        return jsonify({"error": "Le champ 'status' est requis"}), 400

    new_status = data["status"]

    # Vérifier que le statut demandé est valide
    allowed_statuses = ["Disponible", "Occupé", "Réservé", "En maintenance", "Hors service"]
    if new_status not in allowed_statuses:
        return jsonify({"error": f"Statut invalide. Valeurs possibles: {allowed_statuses}"}), 400

    try:
        apartment.status = new_status
        db.session.commit()

        return jsonify({
            "message": f"Statut de l'appartement {apartment.reference} mis à jour avec succès",
            "apartment": apartment.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Erreur lors de la mise à jour du statut: {str(e)}"}), 500
    
    
    
    
@apartments_bp.route('/count', methods=['GET'])
@jwt_required()
def get_apartments_count():
    """
    Retourne le nombre total d'appartements pour l'hôtel de l'utilisateur connecté
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Vérifier si l'utilisateur est bien lié à un hôtel
    if current_user.role == 'admin':
        hotel_id = current_user.hotel.id if current_user.hotel else None
    elif current_user.role == 'receptionist':
        hotel_id = current_user.admin.hotel.id if current_user.admin and current_user.admin.hotel else None
    else:
        return jsonify({"error": "Accès refusé"}), 403

    if not hotel_id:
        return jsonify({"error": "Aucun hôtel associé"}), 404

    try:
        total_apartments = Apartment.query.filter_by(hotel_id=hotel_id).count()
        return jsonify({
            "total_apartments": total_apartments
        }), 200
    except Exception as e:
        return jsonify({"error": f"Erreur lors du comptage des appartements: {str(e)}"}), 500
    