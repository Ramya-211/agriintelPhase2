from app.db.repositories import farms, users

PW = "Sunrise2026x"


def make_user_and_farm(email):
    uid = users.create(email, "Other", "hash")
    return uid, farms.upsert(uid, {"name": f"Farm of {email}"}, 10)


def register(client, email="farmer@example.com", name="Asha Rao", password=PW):
    return client.post("/api/auth/register", json={"email": email, "name": name, "password": password})
