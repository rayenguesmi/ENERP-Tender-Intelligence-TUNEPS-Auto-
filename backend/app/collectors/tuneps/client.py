import json
import logging
import ssl
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from app.collectors.base import (
    CollectorBlockedError,
    CollectorUnexpectedPayloadError,
)
from app.collectors.tuneps.schemas import (
    TunepsConsultationDetailResponse,
    TunepsConsultationListResponse,
    TunepsCriteriaSearch,
    TunepsDetailResponse,
    TunepsListResponse,
    TunepsPaginationRequest,
    TunepsSearchRequest,
    TunepsSortItem,
)
from app.core.config import settings

logger = logging.getLogger(__name__)

DEFAULT_INTERMEDIATE_PEM = (
    Path(__file__).resolve().parent / "certs" / "tuneps_intermediate.pem"
)
CAPTCHA_INDICATORS = ("g-recaptcha", "recaptcha", "cf-turnstile", "hcaptcha", "captcha")
MAX_NETWORK_RETRIES = 2


def build_tuneps_ssl_context(ca_file: Path | None = None) -> ssl.SSLContext:
    """
    Build a strict TLS context loading the bundled TUNEPS intermediate CA certificate
    on top of the system/certifi default trust store. Never disables certificate verification.
    """
    resolved_ca = (
        ca_file
        if ca_file is not None
        else (
            Path(settings.TUNEPS_CA_BUNDLE_PATH)
            if settings.TUNEPS_CA_BUNDLE_PATH
            else DEFAULT_INTERMEDIATE_PEM
        )
    )
    if not resolved_ca.is_file():
        raise FileNotFoundError(
            f"TUNEPS intermediate CA bundle not found: {resolved_ca}"
        )

    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=str(resolved_ca))
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    return ctx


class TunepsClient:
    """Sequential, rate-limited HTTPX client for public TUNEPS JSON endpoints."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        rate_limit_seconds: float | None = None,
        user_agent: str | None = None,
        ssl_context: ssl.SSLContext | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        backoff_base_seconds: float = 1.0,
    ) -> None:
        self.base_url = (base_url or settings.TUNEPS_BASE_URL).rstrip("/")
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else float(settings.COLLECTOR_REQUEST_TIMEOUT_SECONDS)
        )
        self.rate_limit_seconds = (
            rate_limit_seconds
            if rate_limit_seconds is not None
            else float(settings.COLLECTOR_RATE_LIMIT_SECONDS)
        )
        self.user_agent = user_agent or settings.TUNEPS_USER_AGENT
        self.sleep_fn = sleep_fn
        self.backoff_base_seconds = backoff_base_seconds
        self._has_requested = False

        verify_ctx: ssl.SSLContext = (
            ssl_context if ssl_context is not None else build_tuneps_ssl_context()
        )
        self._client = httpx.Client(
            base_url=self.base_url,
            verify=verify_ctx,
            timeout=self.timeout_seconds,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
            },
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> TunepsClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def search_tenders(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        data_search: list[TunepsCriteriaSearch] | None = None,
    ) -> TunepsListResponse:
        req_body = TunepsSearchRequest(
            pagination=TunepsPaginationRequest(offSet=offset, limit=limit),
            sort=TunepsSortItem(nameCol="publicDt", direction="desc nulls last"),
            dataSearch=data_search or [],
        )
        data = self._request_json(
            "POST",
            "/api2/portail/bid/master/data",
            json_body=req_body.model_dump(),
        )
        try:
            return TunepsListResponse.model_validate(data)
        except ValidationError as exc:
            raise CollectorUnexpectedPayloadError(
                f"Invalid TUNEPS list payload structure: {exc.errors()[0].get('msg', 'validation error')}"
            ) from exc

    def get_tender_detail(self, ep_bid_master_id: int) -> TunepsDetailResponse:
        data = self._request_json(
            "GET", f"/api2/portail/bid/master/{ep_bid_master_id}"
        )
        try:
            return TunepsDetailResponse.model_validate(data)
        except ValidationError as exc:
            raise CollectorUnexpectedPayloadError(
                f"Invalid TUNEPS detail payload structure (id={ep_bid_master_id}): {exc.errors()[0].get('msg', 'validation error')}"
            ) from exc

    def search_consultations(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        data_search: list[TunepsCriteriaSearch] | None = None,
    ) -> TunepsConsultationListResponse:
        req_body = TunepsSearchRequest(
            pagination=TunepsPaginationRequest(offSet=offset, limit=limit),
            sort=TunepsSortItem(nameCol="publicDt", direction="desc nulls last"),
            dataSearch=data_search or [],
        )
        data = self._request_json(
            "POST",
            "/api2/portail/vSpShopMaster/data",
            json_body=req_body.model_dump(),
        )
        try:
            return TunepsConsultationListResponse.model_validate(data)
        except ValidationError as exc:
            raise CollectorUnexpectedPayloadError(
                f"Invalid TUNEPS consultation list payload structure: {exc.errors()[0].get('msg', 'validation error')}"
            ) from exc

    def get_consultation_detail(
        self, sp_shop_master_id: int
    ) -> TunepsConsultationDetailResponse:
        data = self._request_json(
            "GET", f"/api2/portail/vSpShopMaster/{sp_shop_master_id}"
        )
        try:
            return TunepsConsultationDetailResponse.model_validate(data)
        except ValidationError as exc:
            raise CollectorUnexpectedPayloadError(
                f"Invalid TUNEPS consultation detail payload structure (id={sp_shop_master_id}): {exc.errors()[0].get('msg', 'validation error')}"
            ) from exc

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        if self._has_requested and self.rate_limit_seconds > 0:
            self.sleep_fn(self.rate_limit_seconds)
        self._has_requested = True

        last_exc: Exception | None = None
        for attempt in range(MAX_NETWORK_RETRIES + 1):
            try:
                response = self._client.request(method, path, json=json_body)
            except httpx.TransportError as exc:
                last_exc = exc
                logger.warning(
                    "TUNEPS network error on %s %s (attempt %d/%d): %s",
                    method,
                    path,
                    attempt + 1,
                    MAX_NETWORK_RETRIES + 1,
                    type(exc).__name__,
                )
                if attempt < MAX_NETWORK_RETRIES:
                    self.sleep_fn(self.backoff_base_seconds * (2**attempt))
                    continue
                raise CollectorUnexpectedPayloadError(
                    f"TUNEPS network failure after retries: {type(exc).__name__}"
                ) from exc

            if response.status_code in (403, 429):
                raise CollectorBlockedError(
                    f"TUNEPS access blocked with HTTP {response.status_code} on {path}"
                )

            if self._contains_captcha_marker(response):
                raise CollectorBlockedError(
                    f"TUNEPS CAPTCHA or anti-bot challenge detected on {path}"
                )

            if response.status_code >= 500:
                logger.warning(
                    "TUNEPS server error HTTP %d on %s %s (attempt %d/%d)",
                    response.status_code,
                    method,
                    path,
                    attempt + 1,
                    MAX_NETWORK_RETRIES + 1,
                )
                if attempt < MAX_NETWORK_RETRIES:
                    self.sleep_fn(self.backoff_base_seconds * (2**attempt))
                    continue
                raise CollectorUnexpectedPayloadError(
                    f"TUNEPS server error HTTP {response.status_code} after retries"
                )

            if response.status_code != 200:
                raise CollectorUnexpectedPayloadError(
                    f"Unexpected HTTP {response.status_code} from TUNEPS on {path}"
                )

            try:
                return response.json()
            except json.JSONDecodeError as exc:
                raise CollectorUnexpectedPayloadError(
                    f"Invalid JSON returned by TUNEPS on {path}"
                ) from exc

        raise CollectorUnexpectedPayloadError(
            f"TUNEPS request failed: {last_exc}"
        )

    @staticmethod
    def _contains_captcha_marker(response: httpx.Response) -> bool:
        content_type = (response.headers.get("content-type") or "").lower()
        if "json" in content_type:
            return False
        body_sample = response.text[:4096].lower()
        return any(marker in body_sample for marker in CAPTCHA_INDICATORS)
