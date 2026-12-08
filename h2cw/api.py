"""Small HTTP clients with bounded retries and explicit pagination."""

from __future__ import annotations

import base64
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class ApiError(RuntimeError):
    pass


class JsonTransport:
    def __init__(self, opener=urlopen, sleep=time.sleep):
        self.opener = opener
        self.sleep = sleep

    def request(self, method: str, url: str, headers: dict, body: object = None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(url, method=method, headers=headers, data=data)
        for attempt in range(4):
            try:
                with self.opener(request, timeout=30) as response:
                    payload = response.read()
                    return json.loads(payload) if payload else None
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                    raise ApiError(f"{method} failed: HTTP {exc.code}") from None
                delay = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    seconds = min(30, max(0, float(delay))) if delay else 2**attempt
                except ValueError:
                    seconds = 2**attempt
                self.sleep(seconds)
            except (URLError, TimeoutError) as exc:
                if attempt == 3:
                    raise ApiError(f"{method} failed: network unavailable") from exc
                self.sleep(2**attempt)
        raise AssertionError("retry loop exited")


class HubSpot:
    BASE = "https://api.hubapi.com/crm/v3/objects/companies"

    def __init__(self, token: str, transport: JsonTransport):
        if not token:
            raise ValueError("HUBSPOT_TOKEN is required")
        self.transport = transport
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def companies(self):
        after = None
        seen = set()
        while True:
            query = {"limit": 100, "properties": "name,domain,phone"}
            if after:
                query["after"] = after
            page = self.transport.request("GET", self.BASE + "?" + urlencode(query), self.headers)
            if not isinstance(page, dict) or not isinstance(page.get("results"), list):
                raise ApiError("HubSpot returned an invalid companies page")
            yield from page["results"]
            after = ((page.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                return
            if after in seen:
                raise ApiError("HubSpot repeated a pagination cursor")
            seen.add(after)


class ConnectWise:
    def __init__(self, base_url: str, company: str, public_key: str, private_key: str,
                 client_id: str, transport: JsonTransport):
        if not all((base_url, company, public_key, private_key, client_id)):
            raise ValueError("ConnectWise URL, company, keys, and client ID are required")
        parsed = urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("ConnectWise URL must be an HTTPS API root without embedded credentials")
        self.base = base_url.rstrip("/") + "/company/companies"
        encoded = base64.b64encode(f"{company}+{public_key}:{private_key}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {encoded}", "clientId": client_id,
            "Accept": "application/json", "Content-Type": "application/json",
        }
        self.transport = transport

    def companies(self):
        page = 1
        while True:
            url = self.base + "?" + urlencode({"page": page, "pageSize": 1000})
            rows = self.transport.request("GET", url, self.headers)
            if not isinstance(rows, list):
                raise ApiError("ConnectWise returned an invalid companies page")
            yield from rows
            if len(rows) < 1000:
                return
            page += 1
            if page > 10000:
                raise ApiError("ConnectWise pagination exceeded 10,000 pages")

    def company(self, company_id: int):
        return self.transport.request("GET", f"{self.base}/{company_id}", self.headers)

    def patch(self, company_id: int, changes: list[dict]):
        payload = [{"op": "replace", "path": "/" + change["field"], "value": change["after"]}
                   for change in changes]
        return self.transport.request("PATCH", f"{self.base}/{company_id}", self.headers, payload)
