from dotenv import load_dotenv

load_dotenv()

from backend.email_service import send_verification_email

send_verification_email("intellidiary@gmail.com", "482916")

print("Verification email sent successfully.")