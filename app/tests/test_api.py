from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from portelune.api import _expected_agent_token, app, get_storage


def _agent_headers(agent_id: str) -> dict:
    return {
        "X-Agent-Id": agent_id,
        "X-Agent-Token": _expected_agent_token(agent_id),
    }


def test_health():
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_workflow_complet_et_isolation_agents(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_VAULT_DIR", str(tmp_path))
    monkeypatch.setenv("AGENT_AUTH_SECRET", "test-secret-unit")
    client = TestClient(app)

    # 1. Agent Alice crée une demande de dossier
    res_create = client.post(
        "/api/dossiers",
        json={"candidat_nom": "Camille Martin", "bien_reference": "APT-PARIS-12"},
        headers=_agent_headers("agent-alice"),
    )
    assert res_create.status_code == 201
    data = res_create.json()
    dossier_id = data["dossier_id"]
    token = data["deposit_token"]
    assert len(token) >= 32

    # 2. Le candidat dépose un justificatif PDF sans créer de compte
    res_upload = client.post(
        f"/api/depot/{token}",
        files={"file": ("cni_test.pdf", b"%PDF-1.4 contenu factice", "application/pdf")},
    )
    assert res_upload.status_code == 201
    doc_id = res_upload.json()["doc_id"]

    # 3. Le lien candidat est en écriture seule : GET ne retourne aucun document
    res_status = client.get(f"/api/depot/{token}")
    assert res_status.status_code == 200
    assert "documents" not in res_status.json()

    # 4. Agent Bob tente d'accéder au dossier d'Alice -> 403 Forbidden (blocage IDOR)
    res_idor = client.get(
        f"/api/dossiers/{dossier_id}",
        headers=_agent_headers("agent-bob"),
    )
    assert res_idor.status_code == 403

    # 5. Agent Alice consulte et télécharge le document -> 200 OK
    res_doc = client.get(
        f"/api/dossiers/{dossier_id}/documents/{doc_id}",
        headers=_agent_headers("agent-alice"),
    )
    assert res_doc.status_code == 200
    assert res_doc.content == b"%PDF-1.4 contenu factice"

    # 6. Agent Alice rend sa décision -> retenu
    res_dec = client.post(
        f"/api/dossiers/{dossier_id}/decision",
        json={"decision": "retenu"},
        headers=_agent_headers("agent-alice"),
    )
    assert res_dec.status_code == 200
    assert res_dec.json()["decision"] == "retenu"

    # 7. Après 30 jours, la purge supprime le dossier et ses fichiers -> 404 après suppression
    storage = get_storage()
    future = datetime.now(timezone.utc) + timedelta(days=31)
    purged = storage.purge_expired_dossiers(now=future)
    assert dossier_id in purged

    res_after_purge = client.get(
        f"/api/dossiers/{dossier_id}",
        headers=_agent_headers("agent-alice"),
    )
    assert res_after_purge.status_code == 404
