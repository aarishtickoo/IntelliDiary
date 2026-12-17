from dotenv import load_dotenv

load_dotenv()

from backend.email_service import send_verification_email

send_verification_email("intellidiary@gmail.com", "482916")

print("Verification email sent successfully.")


from backend.email_service import send_password_reset_email

send_password_reset_email("intellidiary@gmail.com", "482916")

print ("Password reset email sent successfully")