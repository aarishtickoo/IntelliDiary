from dotenv import load_dotenv

load_dotenv()

from backend.otp_service import generate_otp, hash_otp, verify_otp

user_id = 1
otp = generate_otp()
otp_hash = hash_otp(user_id, otp)

assert len(otp) == 6
assert otp.isdigit()
assert otp_hash != otp
assert verify_otp(user_id, otp, otp_hash)
assert not verify_otp(user_id, "invalid", otp_hash)
assert not verify_otp(2, otp, otp_hash)

email_hash = hash_otp(user_id, otp, "email_verification")
reset_hash = hash_otp(user_id, otp, "password_reset")

assert email_hash == otp_hash
assert email_hash != reset_hash
assert verify_otp(user_id, otp, reset_hash, "password_reset")
assert not verify_otp(user_id, otp, reset_hash, "email_verification")
assert not verify_otp(user_id, otp, email_hash, "password_reset")

print("OTP:", otp)
print("Hash:", otp_hash)
print("OTP purpose separation passed.")
print("All OTP smoke tests passed.")
