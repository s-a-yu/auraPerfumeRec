"""Fast tests: no database, no model download, no network."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql://test@localhost/test")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")

from fastapi.testclient import TestClient  # noqa: E402

from app.embeddings import perfume_document  # noqa: E402
from app.main import Perfume, app  # noqa: E402
from scripts.load_fragrantica import GENDER_SUFFIX_RE, norm, split_list  # noqa: E402

# No `with` block: the lifespan (DB pool, model load) doesn't run.
client = TestClient(app)


def test_perfume_document_skips_empty_sections():
    doc = perfume_document(top=["bergamot"], base=["musk", "amber"])
    assert doc == "Top notes: bergamot. Base notes: musk, amber."


def test_split_list_dedupes_and_drops_unknown():
    assert split_list("Rose, rose , unknown, , Oud") == ["Rose", "Oud"]
    assert split_list("unknown") == []


def test_display_name_helpers():
    assert GENDER_SUFFIX_RE.sub("", "Le Mâle Jean Paul Gaultierfor men") == "Le Mâle Jean Paul Gaultier"
    assert GENDER_SUFFIX_RE.sub("", "Al Majmua Areej Le Doréfor women and men") == "Al Majmua Areej Le Doré"
    assert norm("Areej Le Doré") == norm("Areej-Le-Dore".replace("-", " "))


def test_perfume_exposes_legacy_fields_for_react():
    p = Perfume(id=1, name="Tihota", brand="Indult", top_notes=["vanilla", "musk"], base_notes=["musk"])
    assert (p.Name, p.Brand, p.Notes) == ("Tihota", "Indult", "vanilla, musk")


def test_favorites_require_a_token():
    assert client.get("/favorites").status_code == 401
    assert client.post("/favorites", json={"perfume_id": 1}).status_code == 401
    assert client.delete("/favorites/1").status_code == 401


def test_garbage_token_is_rejected_without_calling_supabase(monkeypatch):
    import app.auth as auth

    class Boom:
        def get_signing_key_from_jwt(self, token):
            raise auth.jwt.PyJWTError("bad token")

    monkeypatch.setattr(auth, "_jwks_client", lambda: Boom())
    r = client.get("/favorites", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_recommend_validates_input():
    assert client.get("/recommend").status_code == 422
    assert client.get("/recommend", params={"notes": "rose", "n": 500}).status_code == 422
    assert client.get("/recommend", params={"notes": "rose", "gender": "robot"}).status_code == 422
