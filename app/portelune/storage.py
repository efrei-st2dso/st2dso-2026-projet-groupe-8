import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

RETENTION_DAYS = 30


class VaultStorage:
    """Stockage abstrait : Azure Blob Storage (Managed Identity) en prod, dossier local en test/CI."""

    def __init__(self) -> None:
        self.account_url = os.getenv("STORAGE_ACCOUNT_URL", "").strip()
        self.container_name = os.getenv("STORAGE_CONTAINER_NAME", "dossiers")
        self.local_root = Path(os.getenv("LOCAL_VAULT_DIR", "/tmp/portelune_vault"))
        self._blob_service = None

        if self.account_url:
            from azure.identity import DefaultAzureCredential
            from azure.storage.blob import BlobServiceClient

            credential = DefaultAzureCredential()
            self._blob_service = BlobServiceClient(
                account_url=self.account_url, credential=credential
            )
            container_client = self._blob_service.get_container_client(self.container_name)
            if not container_client.exists():
                container_client.create_container()
        else:
            (self.local_root / "meta").mkdir(parents=True, exist_ok=True)
            (self.local_root / "tokens").mkdir(parents=True, exist_ok=True)
            (self.local_root / "files").mkdir(parents=True, exist_ok=True)

    def _put_bytes(self, blob_path: str, data: bytes) -> None:
        if self._blob_service:
            client = self._blob_service.get_blob_client(self.container_name, blob_path)
            client.upload_blob(data, overwrite=True)
        else:
            target = self.local_root / blob_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    def _get_bytes(self, blob_path: str) -> Optional[bytes]:
        if self._blob_service:
            client = self._blob_service.get_blob_client(self.container_name, blob_path)
            if not client.exists():
                return None
            return client.download_blob().readall()
        target = self.local_root / blob_path
        if not target.exists():
            return None
        return target.read_bytes()

    def _delete_blob(self, blob_path: str) -> None:
        if self._blob_service:
            client = self._blob_service.get_blob_client(self.container_name, blob_path)
            if client.exists():
                client.delete_blob()
        else:
            target = self.local_root / blob_path
            if target.exists():
                target.unlink()

    def _list_blobs(self, prefix: str) -> List[str]:
        if self._blob_service:
            container = self._blob_service.get_container_client(self.container_name)
            return [b.name for b in container.list_blobs(name_starts_with=prefix)]
        base = self.local_root / prefix
        if not base.exists():
            return []
        return [
            str(p.relative_to(self.local_root)).replace("\\", "/")
            for p in base.rglob("*")
            if p.is_file()
        ]

    def save_dossier(self, dossier: Dict[str, Any]) -> None:
        payload = json.dumps(dossier, ensure_ascii=False).encode("utf-8")
        self._put_bytes(f"meta/{dossier['dossier_id']}.json", payload)
        token_payload = json.dumps({"dossier_id": dossier["dossier_id"]}).encode("utf-8")
        self._put_bytes(f"tokens/{dossier['deposit_token']}.json", token_payload)

    def get_dossier(self, dossier_id: str) -> Optional[Dict[str, Any]]:
        raw = self._get_bytes(f"meta/{dossier_id}.json")
        if raw is None:
            return None
        return json.loads(raw.decode("utf-8"))

    def get_dossier_by_token(self, token: str) -> Optional[Dict[str, Any]]:
        raw = self._get_bytes(f"tokens/{token}.json")
        if raw is None:
            return None
        mapping = json.loads(raw.decode("utf-8"))
        return self.get_dossier(mapping["dossier_id"])

    def save_document(
        self, dossier_id: str, doc_id: str, filename: str, content: bytes
    ) -> str:
        safe_name = os.path.basename(filename) or "document.bin"
        blob_path = f"files/{dossier_id}/{doc_id}_{safe_name}"
        self._put_bytes(blob_path, content)
        return blob_path

    def get_document(self, blob_path: str) -> Optional[bytes]:
        return self._get_bytes(blob_path)

    def is_expired(self, dossier: Dict[str, Any], now: Optional[datetime] = None) -> bool:
        decision_at = dossier.get("decision_at")
        if not decision_at:
            return False
        ref_now = now or datetime.now(timezone.utc)
        decided = datetime.fromisoformat(decision_at)
        return ref_now >= decided + timedelta(days=RETENTION_DAYS)

    def delete_dossier_and_files(self, dossier: Dict[str, Any]) -> None:
        for doc in dossier.get("documents", []):
            self._delete_blob(doc["blob_path"])
        self._delete_blob(f"tokens/{dossier['deposit_token']}.json")
        self._delete_blob(f"meta/{dossier['dossier_id']}.json")

    def purge_expired_dossiers(self, now: Optional[datetime] = None) -> List[str]:
        purged: List[str] = []
        for meta_path in self._list_blobs("meta/"):
            raw = self._get_bytes(meta_path)
            if not raw:
                continue
            dossier = json.loads(raw.decode("utf-8"))
            if self.is_expired(dossier, now=now):
                self.delete_dossier_and_files(dossier)
                purged.append(dossier["dossier_id"])
        return purged
