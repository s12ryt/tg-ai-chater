"""LLM 客戶端共用基底：HTTP 送出、錯誤遮蔽（AC-3.7、NF-3、NF-5）。

功能實作位置：
1. BaseClient.__init__   L22  共用組態與 httpx 生命週期
2. BaseClient._post      L41  POST + 狀態碼/傳輸/JSON 錯誤轉 LLMError
3. BaseClient._mask      L58  訊息遮蔽 api_key
4. BaseClient.close      L64  釋放自建 httpx client
5. BaseClient._check     HTTP 狀態碼檢查，串流與非串流共用；錯誤帶狀態碼並遮蔽 api_key
"""

from __future__ import annotations

from typing import Any

import httpx

from .types import LLMError

MAX_ERROR_BODY = 500


class BaseClient:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        base_url: str,
        timeout: float,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._api_key = api_key
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=timeout)

    async def _post(self, path: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = await self._http.post(url, json=payload, headers=headers, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise LLMError(self._mask(f"LLM 連線失敗: {exc}")) from None
        await self._check(response)
        try:
            data = response.json()
        except ValueError:
            raise LLMError("LLM 回應不是合法 JSON") from None
        if not isinstance(data, dict):
            raise LLMError("LLM 回應格式非物件")
        return data

    def _mask(self, text: str) -> str:
        if self._api_key and self._api_key in text:
            return text.replace(self._api_key, "***")
        return text

    async def close(self) -> None:
        if self._owns_http and not self._http.is_closed:
            await self._http.aclose()

    async def _check(self, response: httpx.Response) -> None:
        """HTTP 狀態碼檢查，串流與非串流共用；4xx / 5xx 一律轉成帶狀態碼的 LLMError。"""
        if response.status_code >= 400:
            await response.aread()
            body = response.text[:MAX_ERROR_BODY]
            raise LLMError(
                self._mask(f"LLM 回應 HTTP {response.status_code}: {body}"), response.status_code
            )
