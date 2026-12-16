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

print("OTP:", otp)
print("Hash:", otp_hash)
print("All OTP smoke tests passed.")