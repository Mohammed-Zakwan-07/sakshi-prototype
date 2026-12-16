from services.auth_service import hash_password, verify_password

password = "Candidate@123"

for i in range(3, 11):
    candidate_id = f"cand_{i:03d}"
    hashed = hash_password(password)

    print(f"{candidate_id}: {hashed}")
    print("Verified:", verify_password(password, hashed))