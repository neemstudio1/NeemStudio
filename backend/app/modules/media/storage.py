"""Stockage des fichiers : une interface, deux implémentations choisies par la configuration.

- SupabaseStorage : API Storage de Supabase (URL signées natives, utilisables depuis le navigateur).
- S3Storage : tout service compatible S3 — Cloudflare R2, AWS S3, Supabase en mode S3.

Le reste de l'application ne connaît que StorageBackend : changer de fournisseur = changer
STORAGE_BACKEND (et ses variables), sans toucher au code.
"""

import asyncio
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from app.core.config import Settings, get_settings


@dataclass(frozen=True, slots=True)
class UploadTarget:
    """Où et comment le navigateur envoie le fichier."""

    url: str
    method: str = "PUT"
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ObjectInfo:
    size: int
    content_type: str | None


class StorageError(Exception):
    """Le service de stockage a refusé ou n'a pas répondu."""


class StorageBackend(Protocol):
    async def create_upload_url(
        self, key: str, *, content_type: str, size: int, expires_in: int
    ) -> UploadTarget: ...

    async def create_read_urls(self, keys: list[str], *, expires_in: int) -> dict[str, str]:
        """URL de lecture signées, valables `expires_in` secondes, par clé."""
        ...

    async def stat(self, key: str) -> ObjectInfo | None:
        """Taille et type du fichier, ou None s'il n'existe pas."""
        ...

    async def read(self, key: str) -> bytes: ...

    async def write(self, key: str, data: bytes, *, content_type: str) -> None: ...

    async def write_public(self, key: str, data: bytes, *, content_type: str) -> None:
        """Écrit dans le bucket public (visuels du catalogue)."""
        ...

    async def delete(self, keys: list[str]) -> None: ...

    def public_url(self, key: str) -> str:
        """Adresse publique d'un fichier du bucket public (visuels du catalogue)."""
        ...


# ── Supabase Storage ─────────────────────────────────────────────────────────


class SupabaseStorage:
    """API REST de Supabase Storage, authentifiée par la clé secrète (serveur uniquement).

    Limite de Supabase : une URL d'upload signée est valable 2 h, durée non réglable.
    La taille et le type sont donc revérifiés à la fin de l'envoi (voir service.complete_upload),
    et le bucket lui-même limite la taille et les types acceptés.
    """

    def __init__(
        self,
        base_url: str,
        secret_key: str,
        bucket: str,
        public_bucket: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base = f"{base_url.rstrip('/')}/storage/v1"
        self.bucket = bucket
        self.public_bucket = public_bucket
        self._headers = {"apikey": secret_key, "Authorization": f"Bearer {secret_key}"}
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(headers=self._headers, timeout=30, transport=self._transport)

    def _path(self, key: str, bucket: str | None = None) -> str:
        return f"{bucket or self.bucket}/{quote(key)}"

    @staticmethod
    def _check(response: httpx.Response, action: str) -> None:
        if response.is_error:
            raise StorageError(f"{action} : HTTP {response.status_code} {response.text[:200]}")

    async def create_upload_url(
        self, key: str, *, content_type: str, size: int, expires_in: int
    ) -> UploadTarget:
        async with self._client() as client:
            response = await client.post(f"{self.base}/object/upload/sign/{self._path(key)}")
        self._check(response, "URL d'upload")
        return UploadTarget(
            url=f"{self.base}{response.json()['url']}",
            headers={"Content-Type": content_type},
        )

    async def create_read_urls(self, keys: list[str], *, expires_in: int) -> dict[str, str]:
        if not keys:
            return {}
        async with self._client() as client:
            response = await client.post(
                f"{self.base}/object/sign/{self.bucket}",
                json={"expiresIn": expires_in, "paths": keys},
            )
        self._check(response, "URL de lecture")
        return {
            item["path"]: f"{self.base}{item['signedURL']}"
            for item in response.json()
            if item.get("signedURL")
        }

    async def stat(self, key: str) -> ObjectInfo | None:
        async with self._client() as client:
            response = await client.head(f"{self.base}/object/authenticated/{self._path(key)}")
        if response.status_code in (400, 404):
            return None
        self._check(response, "Lecture des informations")
        return ObjectInfo(
            size=int(response.headers.get("content-length", 0)),
            content_type=response.headers.get("content-type"),
        )

    async def read(self, key: str) -> bytes:
        async with self._client() as client:
            response = await client.get(f"{self.base}/object/authenticated/{self._path(key)}")
        self._check(response, "Lecture")
        return response.content

    async def write(self, key: str, data: bytes, *, content_type: str) -> None:
        await self._write(key, data, content_type=content_type, bucket=self.bucket)

    async def write_public(self, key: str, data: bytes, *, content_type: str) -> None:
        await self._write(key, data, content_type=content_type, bucket=self.public_bucket)

    async def _write(self, key: str, data: bytes, *, content_type: str, bucket: str) -> None:
        async with self._client() as client:
            response = await client.post(
                f"{self.base}/object/{self._path(key, bucket)}",
                content=data,
                headers={"Content-Type": content_type, "x-upsert": "true"},
            )
        self._check(response, "Écriture")

    async def delete(self, keys: list[str]) -> None:
        if not keys:
            return
        async with self._client() as client:
            response = await client.request(
                "DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": keys}
            )
        self._check(response, "Suppression")

    def public_url(self, key: str) -> str:
        return f"{self.base}/object/public/{self._path(key, self.public_bucket)}"


# ── S3 (Cloudflare R2, AWS S3…) ─────────────────────────────────────────────


class S3Storage:
    """Service compatible S3 via boto3 (appels bloquants exécutés hors de la boucle asyncio).

    L'URL d'upload signe Content-Type et Content-Length : un fichier d'un autre type ou d'une
    autre taille que ceux annoncés est refusé par le service. Le bucket doit autoriser le CORS
    (PUT depuis l'adresse du frontend).
    """

    def __init__(
        self, client: Any, bucket: str, public_bucket: str, public_base_url: str = ""
    ) -> None:
        self.client = client
        self.bucket = bucket
        self.public_bucket = public_bucket
        self.public_base_url = public_base_url.rstrip("/")

    async def create_upload_url(
        self, key: str, *, content_type: str, size: int, expires_in: int
    ) -> UploadTarget:
        url = await asyncio.to_thread(
            self.client.generate_presigned_url,
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size,
            },
            ExpiresIn=expires_in,
        )
        return UploadTarget(url=url, headers={"Content-Type": content_type})

    async def create_read_urls(self, keys: list[str], *, expires_in: int) -> dict[str, str]:
        def sign() -> dict[str, str]:
            return {
                key: self.client.generate_presigned_url(
                    "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_in
                )
                for key in keys
            }

        return await asyncio.to_thread(sign)

    async def stat(self, key: str) -> ObjectInfo | None:
        from botocore.exceptions import ClientError

        try:
            head = await asyncio.to_thread(self.client.head_object, Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise StorageError(str(exc)) from exc
        return ObjectInfo(size=int(head["ContentLength"]), content_type=head.get("ContentType"))

    async def read(self, key: str) -> bytes:
        obj = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        body: bytes = await asyncio.to_thread(obj["Body"].read)
        return body

    async def write(self, key: str, data: bytes, *, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object, Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
        )

    async def write_public(self, key: str, data: bytes, *, content_type: str) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.public_bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    async def delete(self, keys: list[str]) -> None:
        if keys:
            await asyncio.to_thread(
                self.client.delete_objects,
                Bucket=self.bucket,
                Delete={"Objects": [{"Key": key} for key in keys]},
            )

    def public_url(self, key: str) -> str:
        return f"{self.public_base_url}/{quote(key)}"


def build_storage(settings: Settings) -> SupabaseStorage | S3Storage:
    if settings.STORAGE_BACKEND == "s3":
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL or None,
            region_name=settings.S3_REGION,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY.get_secret_value(),
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        return S3Storage(
            client,
            settings.STORAGE_BUCKET,
            settings.STORAGE_PUBLIC_BUCKET,
            settings.S3_PUBLIC_BASE_URL,
        )
    return SupabaseStorage(
        settings.SUPABASE_URL,
        settings.SUPABASE_SECRET_KEY.get_secret_value(),
        settings.STORAGE_BUCKET,
        settings.STORAGE_PUBLIC_BUCKET,
    )


@lru_cache
def get_storage() -> StorageBackend:
    """Stockage de l'application (dépendance FastAPI, remplaçable dans les tests)."""
    return build_storage(get_settings())
