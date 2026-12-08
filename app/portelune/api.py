import hashlib
import hmac
import json
import logging
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from portelune.storage import VaultStorage

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("portelune.security")

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 Mo max par pièce justificative
ALLOWED_CONTENT_TYPES = {"application/pdf", "image/jpeg", "image/png"}

app = FastAPI(title="Coffre de documents Portelune", version="1.0.0")


def get_storage() -> VaultStorage:
    return VaultStorage()


def audit_log(
    event_type: str,
    severity: str,
    request: Optional[Request] = None,
    agent_id: Optional[str] = None,
    dossier_id: Optional[str] = None,
    detail: str = "",
) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": "portelune-vault",
        "event_type": event_type,
        "severity": severity,
        "agent_id": agent_id,
        "dossier_id": dossier_id,
        "client_ip": request.client.host if (request and request.client) else "unknown",
        "detail": detail,
    }
    logger.info(json.dumps(record, ensure_ascii=False))


def _expected_agent_token(agent_id: str) -> str:
    secret = os.getenv("AGENT_AUTH_SECRET", "dev-local-secret-change-in-kv").encode("utf-8")
    return hmac.new(secret, agent_id.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_agent(
    request: Request,
    x_agent_id: Optional[str] = Header(default=None),
    x_agent_token: Optional[str] = Header(default=None),
) -> str:
    if not x_agent_id or not x_agent_token:
        audit_log(
            "SECURITY_AUTH_MISSING",
            "HIGH",
            request=request,
            detail="En-tetes d'authentification agent manquants",
        )
        raise HTTPException(status_code=401, detail="Authentification agent requise")

    expected = _expected_agent_token(x_agent_id)
    if not hmac.compare_digest(expected, x_agent_token):
        audit_log(
            "SECURITY_AUTH_FAILURE",
            "HIGH",
            request=request,
            agent_id=x_agent_id,
            detail="Jeton agent invalide",
        )
        raise HTTPException(status_code=401, detail="Jeton agent invalide")

    return x_agent_id


class DossierCreateRequest(BaseModel):
    candidat_nom: str = Field(..., min_length=2, max_length=120)
    bien_reference: str = Field(..., min_length=2, max_length=80)


class DecisionRequest(BaseModel):
    decision: Literal["retenu", "non_retenu"]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "portelune-vault"}


@app.post("/api/dossiers", status_code=201)
def create_dossier(
    payload: DossierCreateRequest,
    request: Request,
    agent_id: str = Depends(verify_agent),
    storage: VaultStorage = Depends(get_storage),
) -> dict:
    dossier_id = str(uuid.uuid4())
    deposit_token = secrets.token_urlsafe(32)  # 256 bits d'entropie
    dossier = {
        "dossier_id": dossier_id,
        "agent_id": agent_id,
        "candidat_nom": payload.candidat_nom,
        "bien_reference": payload.bien_reference,
        "deposit_token": deposit_token,
        "status": "en_attente",
        "decision": None,
        "decision_at": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "documents": [],
    }
    storage.save_dossier(dossier)
    audit_log(
        "DOSSIER_CREATED",
        "INFO",
        request=request,
        agent_id=agent_id,
        dossier_id=dossier_id,
        detail="Creation demande de dossier candidat",
    )
    return {
        "dossier_id": dossier_id,
        "lien_depot": f"/api/depot/{deposit_token}",
        "deposit_token": deposit_token,
    }


@app.get("/api/depot/{token}")
def get_deposit_status(
    token: str,
    request: Request,
    storage: VaultStorage = Depends(get_storage),
) -> dict:
    """Lien en écriture seule : informe le candidat si le dépôt est ouvert sans jamais exposer les pièces."""
    dossier = storage.get_dossier_by_token(token)
    if not dossier:
        audit_log(
            "SECURITY_INVALID_DEPOSIT_TOKEN",
            "MEDIUM",
            request=request,
            detail="Tentative d'acces avec un jeton de depot inconnu",
        )
        raise HTTPException(status_code=404, detail="Lien de dépôt invalide ou expiré")

    if dossier["decision"] is not None:
        raise HTTPException(status_code=410, detail="Ce dossier est clôturé")

    return {
        "statut": "ouvert",
        "bien_reference": dossier["bien_reference"],
        "message": "Lien en écriture seule : déposez vos pièces via POST.",
    }


@app.post("/api/depot/{token}", status_code=201)
async def upload_candidate_document(
    token: str,
    request: Request,
    file: UploadFile = File(...),
    storage: VaultStorage = Depends(get_storage),
) -> dict:
    dossier = storage.get_dossier_by_token(token)
    if not dossier:
        audit_log(
            "SECURITY_INVALID_DEPOSIT_TOKEN",
            "HIGH",
            request=request,
            detail="Tentative de depot sur un jeton invalide",
        )
        raise HTTPException(status_code=404, detail="Lien de dépôt invalide ou expiré")

    if dossier["decision"] is not None:
        raise HTTPException(status_code=410, detail="Dossier clôturé, dépôt impossible")

    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415, detail="Format non autorisé (PDF, JPEG ou PNG uniquement)"
        )

    content = await file.read()
    if len(content) == 0 or len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Taille de fichier invalide (max 10 Mo)")

    doc_id = str(uuid.uuid4())
    blob_path = storage.save_document(
        dossier["dossier_id"], doc_id, file.filename or "piece.pdf", content
    )
    dossier["documents"].append(
        {
            "doc_id": doc_id,
            "filename": os.path.basename(file.filename or "piece.pdf"),
            "content_type": file.content_type,
            "size_bytes": len(content),
            "blob_path": blob_path,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    storage.save_dossier(dossier)
    audit_log(
        "DOCUMENT_UPLOADED",
        "INFO",
        request=request,
        dossier_id=dossier["dossier_id"],
        detail=f"Document {doc_id} depose par le candidat",
    )
    return {"doc_id": doc_id, "status": "recu"}


def _load_owned_dossier(
    dossier_id: str, agent_id: str, request: Request, storage: VaultStorage
) -> dict:
    dossier = storage.get_dossier(dossier_id)
    if not dossier:
        raise HTTPException(status_code=404, detail="Dossier introuvable")

    if dossier["agent_id"] != agent_id:
        audit_log(
            "SECURITY_IDOR_ATTEMPT",
            "CRITICAL",
            request=request,
            agent_id=agent_id,
            dossier_id=dossier_id,
            detail="Tentative d'acces au dossier d'un autre agent",
        )
        raise HTTPException(
            status_code=403, detail="Accès refusé : vous n'êtes pas l'agent en charge"
        )

    if storage.is_expired(dossier):
        storage.delete_dossier_and_files(dossier)
        audit_log(
            "DOSSIER_EXPIRED_PURGED",
            "INFO",
            request=request,
            agent_id=agent_id,
            dossier_id=dossier_id,
            detail="Dossier expire (>30j apres decision) supprime",
        )
        raise HTTPException(
            status_code=410, detail="Dossier supprimé (délai légal de 30 jours dépassé)"
        )

    return dossier


@app.get("/api/dossiers/{dossier_id}")
def get_dossier_details(
    dossier_id: str,
    request: Request,
    agent_id: str = Depends(verify_agent),
    storage: VaultStorage = Depends(get_storage),
) -> dict:
    dossier = _load_owned_dossier(dossier_id, agent_id, request, storage)
    audit_log(
        "DOSSIER_CONSULTED",
        "INFO",
        request=request,
        agent_id=agent_id,
        dossier_id=dossier_id,
        detail="Consultation du dossier par son agent proprietaire",
    )
    return {
        "dossier_id": dossier["dossier_id"],
        "candidat_nom": dossier["candidat_nom"],
        "bien_reference": dossier["bien_reference"],
        "decision": dossier["decision"],
        "decision_at": dossier["decision_at"],
        "documents": [
            {
                "doc_id": d["doc_id"],
                "filename": d["filename"],
                "content_type": d["content_type"],
                "size_bytes": d["size_bytes"],
            }
            for d in dossier["documents"]
        ],
    }


@app.get("/api/dossiers/{dossier_id}/documents/{doc_id}")
def download_dossier_document(
    dossier_id: str,
    doc_id: str,
    request: Request,
    agent_id: str = Depends(verify_agent),
    storage: VaultStorage = Depends(get_storage),
) -> Response:
    dossier = _load_owned_dossier(dossier_id, agent_id, request, storage)
    doc = next((d for d in dossier["documents"] if d["doc_id"] == doc_id), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Document introuvable")

    content = storage.get_document(doc["blob_path"])
    if content is None:
        raise HTTPException(status_code=404, detail="Fichier absent du coffre")

    audit_log(
        "DOCUMENT_DOWNLOADED",
        "INFO",
        request=request,
        agent_id=agent_id,
        dossier_id=dossier_id,
        detail=f"Telechargement du document {doc_id}",
    )
    return Response(content=content, media_type=doc["content_type"])


@app.post("/api/dossiers/{dossier_id}/decision")
def set_dossier_decision(
    dossier_id: str,
    payload: DecisionRequest,
    request: Request,
    agent_id: str = Depends(verify_agent),
    storage: VaultStorage = Depends(get_storage),
) -> dict:
    dossier = _load_owned_dossier(dossier_id, agent_id, request, storage)
    now_iso = datetime.now(timezone.utc).isoformat()
    dossier["decision"] = payload.decision
    dossier["decision_at"] = now_iso
    dossier["status"] = "cloture"
    storage.save_dossier(dossier)
    audit_log(
        "DECISION_RECORDED",
        "INFO",
        request=request,
        agent_id=agent_id,
        dossier_id=dossier_id,
        detail=f"Decision enregistree : {payload.decision} (purge J+30)",
    )
    return {"dossier_id": dossier_id, "decision": payload.decision, "decision_at": now_iso}
