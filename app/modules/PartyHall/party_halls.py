from flask import Blueprint, request, jsonify, current_app, url_for
from flask_jwt_extended import jwt_required, get_jwt_identity
from .models import PartyHall
from app.modules.auth.models import User, Hotel
from app.modules.roomreservation.models import Reservation 
# Assumé similaire, mais adapter si réservation pour halls existe
from app.modules.roomreservation.models import Notification
from app.modules.pallyreservation.models import PartyHallReservation
from app.extensions import db
import logging
import os
import uuid
from werkzeug.utils import secure_filename
from PIL import Image
import io
import json

party_halls_bp = Blueprint('party_halls', __name__, url_prefix='/api/party_halls')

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

@party_halls_bp.route('/upload-images', methods=['POST'])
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

@party_halls_bp.route('/create', methods=['POST'])
@jwt_required()
def create_party_hall():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    # Seul un admin peut créer une salle de fête dans son hôtel
    if current_user.role != 'admin' or not current_user.hotel:
        return jsonify({"error": "Accès refusé: seul un admin peut créer une salle de fête"}), 403
    
    try:
        # Récupérer les données du formulaire
        name = request.form.get('name')
        hall_type = request.form.get('hall_type')
        capacity = request.form.get('capacity')
        price_per_day = request.form.get('price_per_day')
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
        if not all([name, hall_type, capacity, price_per_day]):
            return jsonify({"error": "Champs manquants: name, hall_type, capacity, price_per_day sont requis"}), 400
        
        # Validation des types
        try:
            capacity = int(capacity)
            price_per_day = float(price_per_day)
        except ValueError:
            return jsonify({"error": "Format invalide pour capacity ou price_per_day"}), 400
        
        # Traiter les images uploadées (MÊME LOGIQUE QUE LES CHAMBRES)
        image_urls = []
        if 'images' in request.files:
            files = request.files.getlist('images')
            if files and not all(f.filename == '' for f in files):
                try:
                    image_urls = process_uploaded_images(files, current_user.hotel.id)
                except Exception as e:
                    return jsonify({"error": f"Erreur lors de l'upload des images: {str(e)}"}), 500
        
        # Créer la salle de fête
        hall = PartyHall(
            name=name,
            hall_type=hall_type,
            capacity=capacity,
            price_per_day=price_per_day,
            status=status,
            amenities=amenities,
            description=description,
            images=image_urls,
            hotel_id=current_user.hotel.id
        )
        
        db.session.add(hall)
        db.session.commit()
        
        logging.info(f"Salle de fête créée: {hall.reference} par {current_user.email}")
        return jsonify({
            "message": "Salle de fête créée avec succès",
            "party_hall": hall.to_dict(),
            "uploaded_images": len(image_urls)
        }), 201
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création salle de fête: {str(e)}")
        return jsonify({"error": f"Erreur lors de la création de la salle de fête: {str(e)}"}), 500

@party_halls_bp.route('/create-json', methods=['POST'])
@jwt_required()
def create_party_hall_json():
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    # Seul un admin peut créer une salle de fête dans son hôtel
    if current_user.role != 'admin' or not current_user.hotel:
        return jsonify({"error": "Accès refusé: seul un admin peut créer une salle de fête"}), 403
    
    data = request.get_json()
    
    # Validation des données
    required_fields = ['name', 'hall_type', 'capacity', 'price_per_day']
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Champs manquants: name, hall_type, capacity, price_per_day sont requis"}), 400
    
    try:
        hall = PartyHall(
            name=data['name'],
            hall_type=data['hall_type'],
            capacity=int(data['capacity']),
            price_per_day=float(data['price_per_day']),
            status=data.get('status', 'Disponible'),
            amenities=data.get('amenities', []),
            description=data.get('description', ''),
            images=data.get('images', []),
            hotel_id=current_user.hotel.id
        )
        
        db.session.add(hall)
        db.session.commit()
        
        logging.info(f"Salle de fête créée: {hall.reference} par {current_user.email}")
        return jsonify(hall.to_dict()), 201
    
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur création salle de fête: {str(e)}")
        return jsonify({"error": "Erreur lors de la création de la salle de fête"}), 500

@party_halls_bp.route('/<int:hall_id>/add-images', methods=['POST'])
@jwt_required()
def add_images_to_party_hall(hall_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hall = PartyHall.query.get_or_404(hall_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != hall.hotel_id:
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
        current_images = hall.images or []
        
        # Éviter les doublons
        for img_url in new_image_urls:
            if img_url not in current_images:
                current_images.append(img_url)
        
        hall.images = current_images
        db.session.commit()
        
        return jsonify({
            "message": f"{len(new_image_urls)} image(s) ajoutée(s) avec succès",
            "party_hall": hall.to_dict()
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur ajout images: {str(e)}")
        return jsonify({"error": f"Erreur lors de l'ajout des images: {str(e)}"}), 500

@party_halls_bp.route('/<int:hall_id>/remove-image', methods=['DELETE'])
@jwt_required()
def remove_image_from_party_hall(hall_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hall = PartyHall.query.get_or_404(hall_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != hall.hotel_id:
        return jsonify({"error": "Accès refusé"}), 403
    
    data = request.get_json()
    if not data or 'image_url' not in data:
        return jsonify({"error": "URL de l'image manquante"}), 400
    
    try:
        current_images = hall.images or []
        image_url = data['image_url']

        # Normaliser l'URL : si c'est une URL absolue -> extraire le chemin relatif
        if image_url.startswith("http"):
            if "/static/" in image_url:
                image_url = "static/" + image_url.split("/static/")[-1]

        # Vérifier si l'image est bien en base
        if image_url in current_images:
            current_images.remove(image_url)
            hall.images = current_images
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
                "party_hall": hall.to_dict()
            }), 200
        else:
            return jsonify({"error": "Image non trouvée en base"}), 404

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur suppression image: {str(e)}")
        return jsonify({"error": "Erreur lors de la suppression de l'image"}), 500
    
    
    
    

@party_halls_bp.route('/voir', methods=['GET'])
@jwt_required()
def get_party_halls():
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
    query = PartyHall.query.filter_by(hotel_id=hotel_id)
    
    if status_filter:
        query = query.filter_by(status=status_filter)
    
    # ✅ Trier par date de création la plus récente
    query = query.order_by(PartyHall.created_at.desc())
    
    halls = query.all()
    return jsonify([hall.to_dict() for hall in halls]), 200






@party_halls_bp.route('/<int:hall_id>', methods=['GET'])
@jwt_required()
def get_party_hall(hall_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    hall = PartyHall.query.get_or_404(hall_id)
    
    # Vérifier que l'utilisateur a accès à cette salle
    if current_user.role == 'admin':
        if not current_user.hotel or current_user.hotel.id != hall.hotel_id:
            return jsonify({"error": "Accès refusé: cette salle ne fait pas partie de votre hôtel"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or not current_user.admin.hotel or current_user.admin.hotel.id != hall.hotel_id:
            return jsonify({"error": "Accès refusé: cette salle ne fait pas partie de votre hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé"}), 403
    
    return jsonify(hall.to_dict()), 200




@party_halls_bp.route('/<int:hall_id>', methods=['PUT'])
@jwt_required()
def update_party_hall(hall_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hall = PartyHall.query.get_or_404(hall_id)
    
    # Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != hall.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut modifier cette salle"}), 403
    
    try:
        # Support pour form-data ET JSON
        if request.is_json:
            data = request.get_json()
            updatable_fields = ['name', 'hall_type', 'capacity', 'price_per_day', 'status', 
                                'amenities', 'description', 'images']
            
            for field in updatable_fields:
                if field in data:
                    if field == 'capacity':
                        setattr(hall, field, int(data[field]))
                    elif field == 'price_per_day':
                        setattr(hall, field, float(data[field]))
                    else:
                        setattr(hall, field, data[field])
        else:
            # Traitement form-data
            if request.form.get('name'):
                hall.name = request.form.get('name')
            if request.form.get('hall_type'):
                hall.hall_type = request.form.get('hall_type')
            if request.form.get('capacity'):
                hall.capacity = int(request.form.get('capacity'))
            if request.form.get('price_per_day'):
                hall.price_per_day = float(request.form.get('price_per_day'))
            if request.form.get('status'):
                hall.status = request.form.get('status')
            if request.form.get('description'):
                hall.description = request.form.get('description')
            
            # Traiter les amenities
            if 'amenities' in request.form:
                amenities_data = request.form.get('amenities')
                try:
                    hall.amenities = json.loads(amenities_data) if amenities_data else []
                except json.JSONDecodeError:
                    hall.amenities = [amenities_data] if amenities_data else []
            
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
            logging.info(f"Images normalisées pour salle de fête: {existing_images}")
            
            # Traiter les nouvelles images uploadées
            new_image_urls = []
            if 'images' in request.files:
                files = request.files.getlist('images')
                if files and not all(f.filename == '' for f in files):
                    new_image_urls = process_uploaded_images(files, current_user.hotel.id)
            
            # Synchroniser la liste des images
            # Supprimer les fichiers physiques des images qui ne sont plus dans existing_images
            current_images = hall.images or []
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
            hall.images = existing_images + new_image_urls
        
        db.session.commit()
        logging.info(f"Salle de fête mise à jour: {hall.reference} par {current_user.email}")
        return jsonify(hall.to_dict()), 200
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur mise à jour salle de fête: {str(e)}")
        return jsonify({"error": f"Erreur lors de la mise à jour de la salle de fête: {str(e)}"}), 500
    


    
@party_halls_bp.route('/<int:hall_id>', methods=['DELETE'])
@jwt_required()
def delete_party_hall(hall_id):
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hall = PartyHall.query.get_or_404(hall_id)

    # 🔐 Vérifier les permissions
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != hall.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut supprimer cette salle"}), 403

    try:
        # 🔹 Vérifier si la salle a des réservations actives (non annulées)
        active_reservations = PartyHallReservation.query.filter(
            PartyHallReservation.party_hall_id == hall.id,
            PartyHallReservation.reservation_status != 'canceled'
        ).count()

        if active_reservations > 0:
            return jsonify({
                "error": "Impossible de supprimer cette salle : elle est actuellement réservée."
            }), 400

        # 🔹 Supprimer les images associées
        if hall.images:
            for image_url in hall.images:
                try:
                    file_path = os.path.join(current_app.root_path, image_url.lstrip('/'))
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        logging.info(f"Image supprimée du disque: {file_path}")
                except Exception as e:
                    logging.warning(f"Impossible de supprimer le fichier {image_url}: {str(e)}")

        # 🔹 Supprimer les notifications liées aux réservations (au cas où)
        reservation_ids = [
            r.id for r in PartyHallReservation.query.filter_by(party_hall_id=hall.id).all()
        ]
        if reservation_ids:
            Notification.query.filter(Notification.reservation_id.in_(reservation_ids)).delete()

        # 🔹 Supprimer toutes les réservations annulées (seulement celles-là)
        PartyHallReservation.query.filter_by(party_hall_id=hall.id, reservation_status='canceled').delete()

        # 🔹 Supprimer la salle elle-même
        db.session.delete(hall)
        db.session.commit()

        logging.info(f"Salle de fête supprimée: {hall.reference} par {current_user.email}")
        return jsonify({"message": "Salle de fête supprimée avec succès"}), 200

    except Exception as e:
        db.session.rollback()
        logging.error(f"Erreur suppression salle de fête: {str(e)}")
        return jsonify({"error": "Erreur lors de la suppression de la salle de fête"}), 500


    
    
    

@party_halls_bp.route('/types', methods=['GET'])
@jwt_required()
def get_hall_types():
    # Retourne les types de salle disponibles
    hall_types = [
        {"value": "Conference", "label": "Salle de Conférence"},
        {"value": "Wedding", "label": "Salle de Mariage"},
        {"value": "Banquet", "label": "Salle de Banquet"},
        {"value": "Meeting", "label": "Salle de Réunion"},
        {"value": "Event", "label": "Salle d'Événement"},
        {"value": "Reception", "label": "Salle de Réception"}
    ]
    return jsonify(hall_types), 200

@party_halls_bp.route('/statuses', methods=['GET'])
@jwt_required()
def get_hall_statuses():
    # Retourne les statuts disponibles pour les salles
    statuses = [
        {"value": "Disponible", "label": "Disponible"},
        {"value": "Réservée", "label": "Réservée"},
        {"value": "En préparation", "label": "En préparation"},
        {"value": "En maintenance", "label": "En maintenance"}
    ]
    return jsonify(statuses), 200

@party_halls_bp.route('/<int:hall_id>/details', methods=['GET'])
@jwt_required()
def get_hall_details(hall_id):
    """
    API pour récupérer uniquement les détails d'une salle de fête par son ID
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    
    hall = PartyHall.query.get_or_404(hall_id)
    
    # Vérifier l'accès de l'utilisateur à cette salle
    if current_user.role == 'admin':
        if not current_user.hotel or current_user.hotel.id != hall.hotel_id:
            return jsonify({"error": "Accès refusé: cette salle ne fait pas partie de votre hôtel"}), 403
    elif current_user.role == 'receptionist':
        if not current_user.admin or not current_user.admin.hotel or current_user.admin.hotel.id != hall.hotel_id:
            return jsonify({"error": "Accès refusé: cette salle ne fait pas partie de votre hôtel"}), 403
    else:
        return jsonify({"error": "Accès refusé"}), 403
    
    try:
        # Construire un dictionnaire avec uniquement les détails essentiels de la salle
        hall_details = {
            "id": hall.id,
            "reference": getattr(hall, 'reference', None),
            "name": getattr(hall, 'name', None),
            "hall_type": getattr(hall, 'hall_type', None),
            "capacity": getattr(hall, 'capacity', None),
            "price_per_day": getattr(hall, 'price_per_day', None),
            "status": getattr(hall, 'status', None),
            "description": getattr(hall, 'description', None),
            "amenities": getattr(hall, 'amenities', []),
            "images": getattr(hall, 'images', []),
            "created_at": hall.created_at.isoformat() if hasattr(hall, 'created_at') and hall.created_at else None,
            "updated_at": hall.updated_at.isoformat() if hasattr(hall, 'updated_at') and hall.updated_at else None
        }
        
        return jsonify({"success": True, "party_hall": hall_details}), 200
    
    except Exception as e:
        logging.error(f"Erreur récupération détails salle {hall_id}: {str(e)}")
        return jsonify({"success": False, "error": f"Erreur lors de la récupération des détails de la salle: {str(e)}"}), 500

@party_halls_bp.route('/<int:hall_id>/change-status', methods=['PUT'])
@jwt_required()
def change_hall_status(hall_id):
    """
    Permet à l'admin de changer le statut d'une salle de fête
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()
    hall = PartyHall.query.get_or_404(hall_id)

    # Vérifier que c'est bien l'admin de l'hôtel propriétaire
    if current_user.role != 'admin' or not current_user.hotel or current_user.hotel.id != hall.hotel_id:
        return jsonify({"error": "Accès refusé: seul l'admin de l'hôtel peut changer le statut"}), 403

    data = request.get_json()
    if not data or "status" not in data:
        return jsonify({"error": "Le champ 'status' est requis"}), 400

    new_status = data["status"]

    # Vérifier que le statut demandé est valide
    allowed_statuses = ["Disponible", "Réservée", "En préparation", "En maintenance"]
    if new_status not in allowed_statuses:
        return jsonify({"error": f"Statut invalide. Valeurs possibles: {allowed_statuses}"}), 400

    try:
        hall.status = new_status
        db.session.commit()

        return jsonify({
            "message": f"Statut de la salle {hall.reference} mis à jour avec succès",
            "party_hall": hall.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Erreur lors de la mise à jour du statut: {str(e)}"}), 500
    
    

@party_halls_bp.route('/count', methods=['GET'])
@jwt_required()
def get_party_halls_count():
    """
    Retourne le nombre total de salles de fête pour l'hôtel de l'admin/receptionniste
    """
    current_user = User.query.filter_by(email=get_jwt_identity()).first()

    # Vérifier l'accès en fonction du rôle
    if current_user.role == 'admin':
        hotel_id = current_user.hotel.id if current_user.hotel else None
    elif current_user.role == 'receptionist':
        hotel_id = current_user.admin.hotel.id if current_user.admin and current_user.admin.hotel else None
    else:
        return jsonify({"error": "Accès refusé"}), 403

    if not hotel_id:
        return jsonify({"error": "Aucun hôtel associé"}), 404

    try:
        total_halls = PartyHall.query.filter_by(hotel_id=hotel_id).count()
        return jsonify({
            "total_party_halls": total_halls
        }), 200

    except Exception as e:
        return jsonify({
            "success": False,
            "error": f"Erreur lors du comptage des salles: {str(e)}"
        }), 500
    