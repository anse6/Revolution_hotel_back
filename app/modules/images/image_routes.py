from flask import Blueprint, request, jsonify, current_app, send_from_directory
from flask_jwt_extended import jwt_required, get_jwt_identity
from .image_model import ImageModel
from app.modules.auth.models import User
from app.extensions import db
from werkzeug.utils import secure_filename
from PIL import Image
import os
import uuid
import logging
import io

image_bp = Blueprint("image", __name__, url_prefix='/api/images')

# Configuration pour les uploads
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB pour les images
UPLOAD_FOLDER = "uploads/images"

# Créer le dossier si non existant
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    """Vérifie si l'extension du fichier est autorisée"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def resize_image(image_data, max_size=(1200, 1200)):
    """Redimensionne l'image pour optimiser le stockage"""
    try:
        image = Image.open(io.BytesIO(image_data))
        
        # Convertir en RGB si nécessaire
        if image.mode in ('RGBA', 'LA', 'P'):
            if image.mode == 'RGBA':
                # Créer un fond blanc pour les images avec transparence
                background = Image.new('RGB', image.size, (255, 255, 255))
                background.paste(image, mask=image.split()[-1])
                image = background
            else:
                image = image.convert('RGB')
        
        # Redimensionner en gardant les proportions si nécessaire
        if image.size[0] > max_size[0] or image.size[1] > max_size[1]:
            image.thumbnail(max_size, Image.Resampling.LANCZOS)
        
        # Sauvegarder en JPEG optimisé
        output = io.BytesIO()
        image.save(output, format='JPEG', quality=90, optimize=True)
        return output.getvalue()
    except Exception as e:
        logging.error(f"Erreur redimensionnement image: {str(e)}")
        return None

def generate_unique_filename(original_filename):
    """Génère un nom de fichier unique"""
    file_extension = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else 'jpg'
    unique_filename = f"{uuid.uuid4().hex}.jpg"
    return unique_filename

# Route pour servir les fichiers statiques
@image_bp.route("/uploads/images/<filename>")
def serve_image(filename):
    """Servir les images depuis le dossier uploads/images"""
    try:
        return send_from_directory(UPLOAD_FOLDER, filename)
    except Exception as e:
        logging.error(f"Erreur lors de l'accès à l'image {filename}: {str(e)}")
        return jsonify({"error": "Image non trouvée"}), 404

@image_bp.route("/create", methods=["POST"])
@jwt_required()
def create_image():
    """Créer une nouvelle image avec upload"""
    try:
        # Récupérer l'utilisateur actuel
        current_user = User.query.filter_by(email=get_jwt_identity()).first()
        
        if not current_user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404
        
        # Vérifier les permissions (superadmin uniquement)
        if current_user.role != "superadmin":
            return jsonify({"error": "Accès refusé : Superadmin uniquement"}), 403

        # Récupérer les données du formulaire
        title = request.form.get("title")
        description = request.form.get("description", "")
        image_file = request.files.get("image")

        # Validation des champs obligatoires
        if not title or not title.strip():
            return jsonify({"error": "Le titre est obligatoire"}), 400
        
        if not image_file or image_file.filename == '':
            return jsonify({"error": "Aucune image sélectionnée"}), 400

        # Vérifier l'extension du fichier
        if not allowed_file(image_file.filename):
            return jsonify({
                "error": f"Extension de fichier non autorisée. Extensions autorisées: {', '.join(ALLOWED_EXTENSIONS)}"
            }), 400

        # Vérifier la taille du fichier
        image_file.seek(0, os.SEEK_END)
        file_size = image_file.tell()
        image_file.seek(0)
        
        if file_size > MAX_FILE_SIZE:
            return jsonify({"error": f"Le fichier est trop volumineux (max {MAX_FILE_SIZE // (1024*1024)}MB)"}), 400
        
        if file_size == 0:
            return jsonify({"error": "Le fichier est vide"}), 400

        # Générer un nom de fichier unique
        unique_filename = generate_unique_filename(image_file.filename)
        
        # Lire et traiter l'image
        image_data = image_file.read()
        processed_data = resize_image(image_data)
        
        if processed_data is None:
            return jsonify({"error": "Erreur lors du traitement de l'image"}), 500

        # Créer le chemin complet
        filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
        
        # Sauvegarder le fichier traité
        with open(filepath, 'wb') as f:
            f.write(processed_data)

        # Construire l'URL complète pour l'image
        image_url = f"{request.scheme}://{request.host}/uploads/images/{unique_filename}"

        data = {
            "title": title.strip(),
            "description": description.strip(),
            "filename": unique_filename,
            "filepath": image_url,  # Stocker l'URL complète
            "original_filename": secure_filename(image_file.filename),
            "file_size": len(processed_data),
            "created_by": current_user.id
        }

        # Sauvegarder en base de données
        try:
            image_model = ImageModel(db)
            created_image = image_model.create_image(data)
            
            logging.info(f"Image créée: {unique_filename} par {current_user.email}")
            
            return jsonify({
                "message": "Image enregistrée avec succès",
                "data": {
                    "id": created_image.get("id") if created_image else None,
                    "title": data["title"],
                    "description": data["description"],
                    "filename": data["filename"],
                    "filepath": data["filepath"],  # Retourner l'URL complète
                    "file_size": data["file_size"]
                }
            }), 201
            
        except Exception as db_error:
            # Supprimer le fichier si l'enregistrement en base échoue
            try:
                if os.path.exists(filepath):
                    os.remove(filepath)
            except:
                pass
            
            logging.error(f"Erreur base de données: {str(db_error)}")
            return jsonify({"error": "Erreur lors de l'enregistrement en base de données"}), 500

    except Exception as e:
        logging.error(f"Erreur création image: {str(e)}")
        return jsonify({"error": f"Erreur lors de la création de l'image: {str(e)}"}), 500

@image_bp.route("/upload-multiple", methods=["POST"])
@jwt_required()
def upload_multiple_images():
    """Upload multiple images à la fois"""
    try:
        current_user = User.query.filter_by(email=get_jwt_identity()).first()
        
        if not current_user or current_user.role != "superadmin":
            return jsonify({"error": "Accès refusé : Superadmin uniquement"}), 403

        # Vérifier qu'il y a des fichiers
        if 'images' not in request.files:
            return jsonify({"error": "Aucune image fournie"}), 400
        
        files = request.files.getlist('images')
        if not files or all(f.filename == '' for f in files):
            return jsonify({"error": "Aucune image sélectionnée"}), 400

        uploaded_images = []
        errors = []

        for i, image_file in enumerate(files):
            if not image_file or image_file.filename == '':
                continue
                
            try:
                # Utiliser le titre fourni ou générer un titre par défaut
                title = request.form.get(f'title_{i}') or request.form.get('title') or f"Image {i+1}"
                description = request.form.get(f'description_{i}') or request.form.get('description', '')

                # Vérifications
                if not allowed_file(image_file.filename):
                    errors.append(f"{image_file.filename}: Extension non autorisée")
                    continue

                # Vérifier la taille
                image_file.seek(0, os.SEEK_END)
                file_size = image_file.tell()
                image_file.seek(0)
                
                if file_size > MAX_FILE_SIZE:
                    errors.append(f"{image_file.filename}: Fichier trop volumineux")
                    continue

                # Traitement de l'image
                unique_filename = generate_unique_filename(image_file.filename)
                image_data = image_file.read()
                processed_data = resize_image(image_data)
                
                if processed_data is None:
                    errors.append(f"{image_file.filename}: Erreur de traitement")
                    continue

                # Sauvegarder
                filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
                with open(filepath, 'wb') as f:
                    f.write(processed_data)

                # Construire l'URL complète
                image_url = f"{request.scheme}://{request.host}/uploads/images/{unique_filename}"

                # Base de données
                data = {
                    "title": title.strip(),
                    "description": description.strip(),
                    "filename": unique_filename,
                    "filepath": image_url,  # Stocker l'URL complète
                    "original_filename": secure_filename(image_file.filename),
                    "file_size": len(processed_data),
                    "created_by": current_user.id
                }

                image_model = ImageModel(db)
                created_image = image_model.create_image(data)
                uploaded_images.append({
                    "title": data["title"],
                    "filename": unique_filename,
                    "filepath": image_url  # Retourner l'URL complète
                })

            except Exception as e:
                errors.append(f"{image_file.filename}: {str(e)}")

        return jsonify({
            "message": f"{len(uploaded_images)} image(s) uploadée(s) avec succès",
            "uploaded_images": uploaded_images,
            "errors": errors
        }), 200 if uploaded_images else 400

    except Exception as e:
        logging.error(f"Erreur upload multiple: {str(e)}")
        return jsonify({"error": str(e)}), 500

@image_bp.route("/list", methods=["GET"])
@jwt_required()
def list_images():
    """Lister toutes les images"""
    try:
        current_user = User.query.filter_by(email=get_jwt_identity()).first()
        
        if not current_user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404

        image_model = ImageModel(db)
        images = image_model.get_all_images()
        
        # Assurer que les URLs sont complètes
        for image in images:
            if image.get("filepath") and not image["filepath"].startswith("http"):
                image["filepath"] = f"{request.scheme}://{request.host}/uploads/images/{image['filename']}"

        return jsonify({
            "images": images,
            "total": len(images)
        }), 200

    except Exception as e:
        logging.error(f"Erreur liste images: {str(e)}")
        return jsonify({"error": str(e)}), 500

@image_bp.route("/<int:image_id>", methods=["GET"])
@jwt_required()
def get_image(image_id):
    """Récupérer une image spécifique"""
    try:
        current_user = User.query.filter_by(email=get_jwt_identity()).first()
        
        if not current_user:
            return jsonify({"error": "Utilisateur non trouvé"}), 404

        image_model = ImageModel(db)
        image = image_model.get_image_by_id(image_id)
        
        if not image:
            return jsonify({"error": "Image non trouvée"}), 404

        # Assurer que l'URL est complète
        if image.get("filepath") and not image["filepath"].startswith("http"):
            image["filepath"] = f"{request.scheme}://{request.host}/uploads/images/{image['filename']}"
            
        return jsonify({"image": image}), 200

    except Exception as e:
        logging.error(f"Erreur récupération image: {str(e)}")
        return jsonify({"error": str(e)}), 500

@image_bp.route("/<int:image_id>", methods=["DELETE"])
@jwt_required()
def delete_image(image_id):
    """Supprimer une image"""
    try:
        current_user = User.query.filter_by(email=get_jwt_identity()).first()
        
        if not current_user or current_user.role != "superadmin":
            return jsonify({"error": "Accès refusé : Superadmin uniquement"}), 403

        image_model = ImageModel(db)
        image = image_model.get_image_by_id(image_id)
        
        if not image:
            return jsonify({"error": "Image non trouvée"}), 404

        # Supprimer le fichier physique
        filepath = image.get('filepath')
        if filepath and os.path.exists(os.path.join(UPLOAD_FOLDER, image.get('filename'))):
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, image.get('filename')))
            except Exception as e:
                logging.warning(f"Impossible de supprimer le fichier {filepath}: {str(e)}")

        # Supprimer de la base de données
        image_model.delete_image(image_id)
        
        logging.info(f"Image supprimée: {image.get('filename')} par {current_user.email}")
        return jsonify({"message": "Image supprimée avec succès"}), 200

    except Exception as e:
        logging.error(f"Erreur suppression image: {str(e)}")
        return jsonify({"error": str(e)}), 500