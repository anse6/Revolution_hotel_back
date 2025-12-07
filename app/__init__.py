from flask import Flask
from flask_cors import CORS
from app.config import Config
from app.extensions import db, migrate, jwt, mail
 
def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    CORS(app)  

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    mail.init_app(app)


    from app.modules.auth.routes import auth_bp
    app.register_blueprint(auth_bp)
    
    from app.modules.chambre.rooms import rooms_bp
    app.register_blueprint(rooms_bp)
    
    from app.modules.appartement.apartments import apartments_bp
    app.register_blueprint(apartments_bp)
    
    from app.modules.PartyHall.party_halls import party_halls_bp
    app.register_blueprint(party_halls_bp)
     
    from app.modules.images.image_routes import image_bp
    app.register_blueprint(image_bp)
    
    from app.modules.roomreservation.reservation_routes import reservations_bp
    app.register_blueprint(reservations_bp)
    
    from app.modules.apartmentreservation.apartment_reservations import apartment_reservations_bp
    app.register_blueprint(apartment_reservations_bp)
    
    from app.modules.pallyreservation.party_hall_reservations import party_hall_reservations_bp
    app.register_blueprint(party_hall_reservations_bp)
   
    from app.modules.routes.routes import dashboard_bp
    app.register_blueprint(dashboard_bp)
    
    from app.modules.routes.revenu import revenu_bp
    app.register_blueprint(revenu_bp)
    
    from app.modules.routes.paiement import paiement_bp
    app.register_blueprint(paiement_bp)
    
    from app.modules.routes.total import count_bp
    app.register_blueprint(count_bp)
    
    from app.modules.routes.revenuhotel import revenuhotel_bp
    app.register_blueprint(revenuhotel_bp)
    
    from app.modules.routes.users import user_bp
    app.register_blueprint(user_bp)
    


    @app.route('/')
    def index():
        return "API Authentication System"

    return app
