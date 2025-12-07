import secrets
from flask_mail import Message
from app.extensions import mail

def generate_reset_token():
    return secrets.token_urlsafe(32)

def send_password_reset_email(email, token):
    reset_url = f"http://localhost:5173/reset-password?token={token}"
    
    msg = Message(
        subject="Réinitialisation de votre mot de passe",
        recipients=[email],
        sender="noreply@yourapp.com"
    )
    
    msg.html = f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Réinitialisation de mot de passe</title>
    </head>
    <body style="margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #ffffff; color: #000000;">
        <table width="100%" border="0" cellpadding="0" cellspacing="0" style="padding: 20px;">
            <tr>
                <td align="center">
                    <table width="600" border="0" cellpadding="0" cellspacing="0" style="background-color: #ffffff; border: 1px solid #D1D5DB; border-radius: 8px;">
                        <!-- Header -->
                        <tr>
                            <td style="background-color: #6D28D9; padding: 20px; text-align: center; border-radius: 8px 8px 0 0;">
                                <h1 style="color: #ffffff; margin: 0; font-size: 24px; font-weight: bold;">
                                    ANSE DEV
                                </h1>
                            </td>
                        </tr>
                        
                        <!-- Content -->
                        <tr>
                            <td style="padding: 30px;">
                                <h2 style="color: #000000; margin: 0 0 15px 0; font-size: 20px; font-weight: bold;">
                                    Bonjour,
                                </h2>
                                
                                <p style="color: #000000; font-size: 16px; line-height: 1.5; margin: 0 0 15px 0;">
                                    Nous avons reçu une demande de réinitialisation de mot de passe pour votre compte. 
                                    Si vous n'êtes pas à l'origine de cette demande, ignorez cet email.
                                </p>
                                
                                <p style="color: #000000; font-size: 16px; line-height: 1.5; margin: 0 0 20px 0;">
                                    Pour réinitialiser votre mot de passe, cliquez sur le bouton ci-dessous :
                                </p>
                                
                                <!-- Button -->
                                <table width="100%" border="0" cellpadding="0" cellspacing="0" style="margin: 20px 0;">
                                    <tr>
                                        <td align="center">
                                            <a href="{reset_url}" 
                                               style="background-color: #6D28D9; 
                                                      color: #ffffff; 
                                                      text-decoration: none; 
                                                      padding: 12px 24px; 
                                                      border-radius: 4px; 
                                                      font-weight: bold; 
                                                      font-size: 16px; 
                                                      display: inline-block;">
                                                Réinitialiser mon mot de passe
                                            </a>
                                        </td>
                                    </tr>
                                </table>
                                
                                <p style="color: #000000; font-size: 14px; line-height: 1.5; margin: 20px 0 0 0;">
                                    Ce lien expirera dans 24 heures pour des raisons de sécurité.
                                </p>
                                
                                <p style="color: #000000; font-size: 14px; line-height: 1.5; margin: 15px 0 0 0;">
                                    Si le bouton ne fonctionne pas, copiez ce lien :<br>
                                    <a href="{reset_url}" style="color: #6D28D9; text-decoration: underline;">{reset_url}</a>
                                </p>
                            </td>
                        </tr>
                        
                        <!-- Footer -->
                        <tr>
                            <td style="background-color: #F3F4F6; padding: 20px; text-align: center; border-radius: 0 0 8px 8px;">
                                <p style="color: #000000; font-size: 12px; margin: 0;">
                                    © 2025 ANSE DEV. Tous droits réservés.<br>
                                    Cet email est automatique, ne pas répondre.
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    mail.send(msg)

def send_admin_credentials_email(email, password):
    login_url = "http://localhost:5173/login"
    
    msg = Message(
        subject="Création de votre compte administrateur",
        recipients=[email],
        sender="noreply@yourapp.com"
    )
    
    msg.html = f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Création de compte administrateur</title>
    </head>
    <body style="margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #ffffff; color: #000000;">
        <table width="100%" border="0" cellpadding="0" cellspacing="0" style="padding: 20px;">
            <tr>
                <td align="center">
                    <table width="600" border="0" cellpadding="0" cellspacing="0" style="background-color: #ffffff; border: 1px solid #D1D5DB; border-radius: 8px;">
                        <!-- Header -->
                        <tr>
                            <td style="background-color: #6D28D9; padding: 20px; text-align: center; border-radius: 8px 8px 0 0;">
                                <h1 style="color: #ffffff; margin: 0; font-size: 24px; font-weight: bold;">
                                    ANSE DEV
                                </h1>
                            </td>
                        </tr>
                        
                        <!-- Content -->
                        <tr>
                            <td style="padding: 30px;">
                                <h2 style="color: #000000; margin: 0 0 15px 0; font-size: 20px; font-weight: bold;">
                                    Félicitations !
                                </h2>
                                
                                <p style="color: #000000; font-size: 16px; line-height: 1.5; margin: 0 0 20px 0;">
                                    Votre compte administrateur a été créé avec succès. Vous pouvez maintenant 
                                    accéder à votre tableau de bord administrateur.
                                </p>
                                
                                <!-- Credentials -->
                                <table width="100%" border="0" cellpadding="0" cellspacing="0" style="margin: 20px 0; border: 1px solid #D1D5DB; border-radius: 4px;">
                                    <tr>
                                        <td style="padding: 15px; background-color: #F3F4F6;">
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 10px 0; font-weight: bold;">
                                                Vos identifiants de connexion
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 5px 0;">
                                                Email : <span style="font-family: 'Courier New', monospace; background-color: #E5E7EB; padding: 2px 4px;">{email}</span>
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0;">
                                                Mot de passe : <span style="font-family: 'Courier New', monospace; background-color: #E5E7EB; padding: 2px 4px;">{password}</span>
                                            </p>
                                        </td>
                                    </tr>
                                </table>
                                
                                <!-- Button -->
                                <table width="100%" border="0" cellpadding="0" cellspacing="0" style="margin: 20px 0;">
                                    <tr>
                                        <td align="center">
                                            <a href="{login_url}" 
                                               style="background-color: #6D28D9; 
                                                      color: #ffffff; 
                                                      text-decoration: none; 
                                                      padding: 12px 24px; 
                                                      border-radius: 4px; 
                                                      font-weight: bold; 
                                                      font-size: 16px; 
                                                      display: inline-block;">
                                                Se connecter maintenant
                                            </a>
                                        </td>
                                    </tr>
                                </table>
                                
                                <!-- Security Warning -->
                                <div style="background-color: #FEF3C7; border: 1px solid #F59E0B; border-radius: 4px; padding: 15px; margin: 20px 0;">
                                    <p style="color: #92400E; font-size: 14px; margin: 0 0 10px 0; font-weight: bold;">
                                        Consignes de sécurité importantes
                                    </p>
                                    <ul style="color: #92400E; font-size: 14px; margin: 0; padding-left: 20px; line-height: 1.5;">
                                        <li>Changez votre mot de passe lors de votre première connexion</li>
                                        <li>Utilisez un mot de passe fort et unique</li>
                                        <li>Ne partagez jamais vos identifiants</li>
                                        <li>Déconnectez-vous après chaque session</li>
                                    </ul>
                                </div>
                                
                                <p style="color: #000000; font-size: 14px; line-height: 1.5; margin: 15px 0 0 0;">
                                    Si le bouton ne fonctionne pas, copiez ce lien :<br>
                                    <a href="{login_url}" style="color: #6D28D9; text-decoration: underline;">{login_url}</a>
                                </p>
                            </td>
                        </tr>
                        
                        <!-- Footer -->
                        <tr>
                            <td style="background-color: #F3F4F6; padding: 20px; text-align: center; border-radius: 0 0 8px 8px;">
                                <p style="color: #000000; font-size: 12px; margin: 0;">
                                    © 2025 ANSE DEV. Tous droits réservés.<br>
                                    Cet email est automatique, ne pas répondre.
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    mail.send(msg)

def send_receptionist_credentials_email(email, password, phone_number, district, salary):
    login_url = "http://localhost:5173/login"
    
    msg = Message(
        subject="Création de votre compte réceptionniste",
        recipients=[email],
        sender="noreply@yourapp.com"
    )
    
    msg.html = f"""
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Création de compte réceptionniste</title>
    </head>
    <body style="margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #ffffff; color: #000000;">
        <table width="100%" border="0" cellpadding="0" cellspacing="0" style="padding: 20px;">
            <tr>
                <td align="center">
                    <table width="600" border="0" cellpadding="0" cellspacing="0" style="background-color: #ffffff; border: 1px solid #D1D5DB; border-radius: 8px;">
                        <!-- Header -->
                        <tr>
                            <td style="background-color: #6D28D9; padding: 20px; text-align: center; border-radius: 8px 8px 0 0;">
                                <h1 style="color: #ffffff; margin: 0; font-size: 24px; font-weight: bold;">
                                    ANSE DEV
                                </h1>
                            </td>
                        </tr>
                        
                        <!-- Content -->
                        <tr>
                            <td style="padding: 30px;">
                                <h2 style="color: #000000; margin: 0 0 15px 0; font-size: 20px; font-weight: bold;">
                                    Votre compte est prêt !
                                </h2>
                                
                                <p style="color: #000000; font-size: 16px; line-height: 1.5; margin: 0 0 20px 0;">
                                    Votre compte réceptionniste a été créé avec succès. Vous pouvez maintenant 
                                    accéder à votre espace personnel et commencer à utiliser nos services.
                                </p>
                                
                                <!-- Credentials -->
                                <table width="100%" border="0" cellpadding="0" cellspacing="0" style="margin: 20px 0; border: 1px solid #D1D5DB; border-radius: 4px;">
                                    <tr>
                                        <td style="padding: 15px; background-color: #F3F4F6;">
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 10px 0; font-weight: bold;">
                                                Vos identifiants et informations
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 5px 0;">
                                                Email : <span style="font-family: 'Courier New', monospace; background-color: #E5E7EB; padding: 2px 4px;">{email}</span>
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 5px 0;">
                                                Mot de passe : <span style="font-family: 'Courier New', monospace; background-color: #E5E7EB; padding: 2px 4px;">{password}</span>
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 5px 0;">
                                                Téléphone : <span style="background-color: #E5E7EB; padding: 2px 4px;">{phone_number or 'Non spécifié'}</span>
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0 0 5px 0;">
                                                Quartier : <span style="background-color: #E5E7EB; padding: 2px 4px;">{district or 'Non spécifié'}</span>
                                            </p>
                                            <p style="color: #000000; font-size: 14px; margin: 0;">
                                                Salaire : <span style="background-color: #E5E7EB; padding: 2px 4px; font-weight: bold;">{salary or 'Non spécifié'}</span>
                                            </p>
                                        </td>
                                    </tr>
                                </table>
                                
                                <!-- Button -->
                                <table width="100%" border="0" cellpadding="0" cellspacing="0" style="margin: 20px 0;">
                                    <tr>
                                        <td align="center">
                                            <a href="{login_url}" 
                                               style="background-color: #6D28D9; 
                                                      color: #ffffff; 
                                                      text-decoration: none; 
                                                      padding: 12px 24px; 
                                                      border-radius: 4px; 
                                                      font-weight: bold; 
                                                      font-size: 16px; 
                                                      display: inline-block;">
                                                Accéder à mon compte
                                            </a>
                                        </td>
                                    </tr>
                                </table>
                                
                                <!-- Tips -->
                                <div style="background-color: #DBEAFE; border: 1px solid #3B82F6; border-radius: 4px; padding: 15px; margin: 20px 0;">
                                    <p style="color: #1E40AF; font-size: 14px; margin: 0 0 10px 0; font-weight: bold;">
                                        Conseils pour commencer
                                    </p>
                                    <ul style="color: #1E40AF; font-size: 14px; margin: 0; padding-left: 20px; line-height: 1.5;">
                                        <li>Complétez votre profil pour une meilleure expérience</li>
                                        <li>Changez votre mot de passe si vous le souhaitez</li>
                                        <li>Explorez les différentes fonctionnalités disponibles</li>
                                        <li>Consultez notre aide en ligne si vous avez des questions</li>
                                    </ul>
                                </div>
                                
                                <p style="color: #000000; font-size: 14px; line-height: 1.5; margin: 15px 0 0 0;">
                                    Si le bouton ne fonctionne pas, copiez ce lien :<br>
                                    <a href="{login_url}" style="color: #6D28D9; text-decoration: underline;">{login_url}</a>
                                </p>
                            </td>
                        </tr>
                        
                        <!-- Footer -->
                        <tr>
                            <td style="background-color: #F3F4F6; padding: 20px; text-align: center; border-radius: 0 0 8px 8px;">
                                <p style="color: #000000; font-size: 12px; margin: 0;">
                                    © 2025 ANSE DEV. Tous droits réservés.<br>
                                    Cet email est automatique, ne pas répondre.
                                </p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """
    
    mail.send(msg)