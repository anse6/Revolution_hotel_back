from datetime import datetime
from app.extensions import db

class ImageModel(db.Model):
    __tablename__ = 'images'
    
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    filename = db.Column(db.String(255), nullable=False, unique=True)
    filepath = db.Column(db.String(500), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relation avec l'utilisateur
    creator = db.relationship('User', backref='images', lazy=True)
    
    def __init__(self, title=None, description=None, filename=None, filepath=None, 
                 original_filename=None, file_size=None, created_by=None, **kwargs):
        super().__init__(**kwargs)
        if title:
            self.title = title
        if description:
            self.description = description
        if filename:
            self.filename = filename
        if filepath:
            self.filepath = filepath
        if original_filename:
            self.original_filename = original_filename
        if file_size:
            self.file_size = file_size
        if created_by:
            self.created_by = created_by
    
    @classmethod
    def create_image(cls, data):
        """Créer une nouvelle image"""
        try:
            new_image = cls(
                title=data['title'],
                description=data.get('description', ''),
                filename=data['filename'],
                filepath=data['filepath'],
                original_filename=data['original_filename'],
                file_size=data['file_size'],
                created_by=data['created_by']
            )
            
            db.session.add(new_image)
            db.session.commit()
            
            return {
                'id': new_image.id,
                'title': new_image.title,
                'description': new_image.description,
                'filename': new_image.filename,
                'filepath': new_image.filepath,
                'original_filename': new_image.original_filename,
                'file_size': new_image.file_size,
                'created_by': new_image.created_by,
                'created_at': new_image.created_at.isoformat()
            }
        except Exception as e:
            db.session.rollback()
            raise e
    
    @classmethod
    def get_all_images(cls):
        """Récupérer toutes les images"""
        try:
            images = cls.query.order_by(cls.created_at.desc()).all()
            return [
                {
                    'id': img.id,
                    'title': img.title,
                    'description': img.description,
                    'filename': img.filename,
                    'filepath': f"/uploads/images/{img.filename}",  # URL relative pour le frontend
                    'original_filename': img.original_filename,
                    'file_size': img.file_size,
                    'created_by': img.created_by,
                    'creator_email': img.creator.email if img.creator else None,
                    'created_at': img.created_at.isoformat(),
                    'updated_at': img.updated_at.isoformat() if img.updated_at else None
                }
                for img in images
            ]
        except Exception as e:
            raise e
    
    @classmethod
    def get_image_by_id(cls, image_id):
        """Récupérer une image par son ID"""
        try:
            image = cls.query.get(image_id)
            if not image:
                return None
                
            return {
                'id': image.id,
                'title': image.title,
                'description': image.description,
                'filename': image.filename,
                'filepath': image.filepath,  # Chemin complet pour les opérations serveur
                'original_filename': image.original_filename,
                'file_size': image.file_size,
                'created_by': image.created_by,
                'creator_email': image.creator.email if image.creator else None,
                'created_at': image.created_at.isoformat(),
                'updated_at': image.updated_at.isoformat() if image.updated_at else None
            }
        except Exception as e:
            raise e
    
    @classmethod
    def update_image(cls, image_id, data):
        """Mettre à jour une image"""
        try:
            image = cls.query.get(image_id)
            if not image:
                return None
            
            # Mettre à jour les champs modifiables
            if 'title' in data:
                image.title = data['title']
            if 'description' in data:
                image.description = data['description']
            
            image.updated_at = datetime.utcnow()
            
            db.session.commit()
            
            return {
                'id': image.id,
                'title': image.title,
                'description': image.description,
                'filename': image.filename,
                'filepath': image.filepath,
                'original_filename': image.original_filename,
                'file_size': image.file_size,
                'created_by': image.created_by,
                'created_at': image.created_at.isoformat(),
                'updated_at': image.updated_at.isoformat()
            }
        except Exception as e:
            db.session.rollback()
            raise e
    
    @classmethod
    def delete_image(cls, image_id):
        """Supprimer une image"""
        try:
            image = cls.query.get(image_id)
            if not image:
                return False
            
            db.session.delete(image)
            db.session.commit()
            return True
        except Exception as e:
            db.session.rollback()
            raise e
    
    @classmethod
    def get_images_by_user(cls, user_id):
        """Récupérer toutes les images d'un utilisateur"""
        try:
            images = cls.query.filter_by(created_by=user_id).order_by(cls.created_at.desc()).all()
            return [
                {
                    'id': img.id,
                    'title': img.title,
                    'description': img.description,
                    'filename': img.filename,
                    'filepath': f"/uploads/images/{img.filename}",
                    'original_filename': img.original_filename,
                    'file_size': img.file_size,
                    'created_at': img.created_at.isoformat(),
                    'updated_at': img.updated_at.isoformat() if img.updated_at else None
                }
                for img in images
            ]
        except Exception as e:
            raise e
    
    def to_dict(self):
        """Convertir l'objet en dictionnaire"""
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'filename': self.filename,
            'filepath': self.filepath,
            'original_filename': self.original_filename,
            'file_size': self.file_size,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }