from __future__ import annotations

import ssl
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization

from .signing import A1Certificate


@dataclass(frozen=True)
class ReinfHttpResponse:
    status_code: int
    body: str
    headers: dict[str, str]


class ReinfClient:
    def __init__(self, base_url: str, certificate: A1Certificate, timeout: float = 60.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.ssl_context = self._create_ssl_context(certificate)

    @staticmethod
    def _create_ssl_context(certificate: A1Certificate) -> ssl.SSLContext:
        context = ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH)
        cert_pem = certificate.certificate.public_bytes(serialization.Encoding.PEM)
        key_pem = certificate.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        cert_file = key_file = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pem") as cert_handle:
                cert_file = cert_handle.name
                cert_handle.write(cert_pem)
            with tempfile.NamedTemporaryFile(delete=False, suffix=".pem") as key_handle:
                key_file = key_handle.name
                key_handle.write(key_pem)
            context.load_cert_chain(certfile=cert_file, keyfile=key_file)
        finally:
            for file in (cert_file, key_file):
                if file:
                    Path(file).unlink(missing_ok=True)
        return context

    def submit_batch(self, xml: bytes | str) -> ReinfHttpResponse:
        data = xml.encode("utf-8") if isinstance(xml, str) else xml
        with httpx.Client(verify=self.ssl_context, timeout=self.timeout, http2=False) as client:
            response = client.post(
                f"{self.base_url}/recepcao/lotes",
                content=data,
                headers={"Content-Type": "application/xml; charset=utf-8"},
            )
        return ReinfHttpResponse(response.status_code, response.text, dict(response.headers))

    def query_batch(self, protocol: str) -> ReinfHttpResponse:
        with httpx.Client(verify=self.ssl_context, timeout=self.timeout, http2=False) as client:
            response = client.get(f"{self.base_url}/consulta/lotes/{protocol}")
        return ReinfHttpResponse(response.status_code, response.text, dict(response.headers))

    def query_receipt(self, endpoint_and_parameters: str) -> ReinfHttpResponse:
        safe_path = endpoint_and_parameters.lstrip("/")
        with httpx.Client(verify=self.ssl_context, timeout=self.timeout, http2=False) as client:
            response = client.get(f"{self.base_url}/consulta/reciboevento/{safe_path}")
        return ReinfHttpResponse(response.status_code, response.text, dict(response.headers))
