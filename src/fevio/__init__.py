"""Python client for the Fevio company data API (UK, Romania and fevio.co)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Union
from urllib.parse import quote

import httpx

__all__ = ["Fevio", "FevioError", "SITES"]
__version__ = "0.1.0"

# operations.json is generated from the OpenAPI specs (the openapi repo): per site, the base URL and
# every endpoint with its method, path and parameter names.
_OPS: Dict[str, Dict[str, Any]] = json.loads((Path(__file__).parent / "operations.json").read_text("utf-8"))
SITES = {site: v["base_url"] for site, v in _OPS.items()}

Json = Dict[str, Any]
Years = Union[str, Iterable[Union[int, str]], None]


class FevioError(Exception):
    """An error answer from the API. `code` is the stable error code, e.g. COMPANY_NOT_FOUND."""

    def __init__(self, status: int, code: Optional[str], message: str, body: Any = None):
        super().__init__(f"{status} {code or ''}: {message}".strip())
        self.status, self.code, self.message, self.body = status, code, message, body


class Fevio:
    """Client for one Fevio site: "uk" (fevio.co.uk), "ro" (fevio.ro) or "co" (fevio.co).

    Every method returns the decoded JSON answer: {"cost", "credits", "data"}. Officers, owners, screening and
    beneficial owners can answer {"state": "pending", ...} (HTTP 202, free) while Fevio reads the register; call
    again after a few seconds. Errors raise FevioError.
    """

    def __init__(self, api_key: Optional[str] = None, site: str = "uk", *, base_url: Optional[str] = None,
                 timeout: float = 30.0, http: Optional[httpx.Client] = None):
        if site not in _OPS:
            raise ValueError(f"site must be one of {', '.join(_OPS)}")
        self.site = site
        self.api_key = api_key or os.environ.get("FEVIO_API_KEY")
        self.base_url = (base_url or SITES[site]).rstrip("/")
        self._ops = _OPS[site]["operations"]
        self._http = http or httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "Fevio":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ── transport ────────────────────────────────────────────────────────────

    def _call(self, op: str, company: Optional[str] = None, **params: Any) -> Json:
        spec = self._ops.get(op)
        if spec is None:
            raise ValueError(f"{op} is not available on the {self.site} site")
        params = {k: v for k, v in params.items() if v is not None}
        unknown = set(params) - set(spec["query"]) - set(spec["body"])
        if unknown:
            raise ValueError(f"{op} on the {self.site} site does not take: {', '.join(sorted(unknown))}")
        path = spec["path"]
        if "{" in path:
            if not company:
                raise ValueError("a company number is required")
            path = re.sub(r"\{\w+\}", quote(str(company).strip(), safe=":"), path)
        headers = {"Accept": "application/json", "User-Agent": f"fevio-python/{__version__}"}
        if spec["auth"]:
            if not self.api_key:
                raise ValueError("no API key: pass api_key= or set FEVIO_API_KEY")
            headers["X-API-Key"] = self.api_key
        if spec["method"] == "POST":
            r = self._http.request("POST", self.base_url + path, json=params, headers=headers)
        else:
            r = self._http.request(spec["method"], self.base_url + path, params=params, headers=headers)
        try:
            body = r.json()
        except ValueError:
            body = r.text
        if r.status_code >= 400:
            detail = body.get("detail") if isinstance(body, dict) else None
            if isinstance(detail, dict):
                raise FevioError(r.status_code, detail.get("error"), detail.get("message", ""), body)
            raise FevioError(r.status_code, None, str(detail or body), body)
        return body

    @staticmethod
    def _years(years: Years) -> Optional[str]:
        if years is None or isinstance(years, str):
            return years
        return ",".join(str(y) for y in years)

    # ── every site ───────────────────────────────────────────────────────────

    def credits(self) -> Json:
        """Credit balance and active packages. Free."""
        return self._call("get_credits")

    def search(self, q: str, *, status: Optional[str] = None, page: Optional[int] = None,
               per_page: Optional[int] = None, country: Optional[str] = None, judet: Optional[str] = None) -> Json:
        """Search by name or number. country: fevio.co only. judet (county): fevio.ro only."""
        return self._call("search_companies", q=q, status=status, page=page, per_page=per_page,
                          country=country, judet=judet)

    def company(self, number: str, *, country: Optional[str] = None) -> Json:
        """Register profile. number: UK company number, Romanian CUI, or cc:id on fevio.co (ro:3094980)."""
        return self._call("get_company", number, country=country)

    def batch(self, numbers: Iterable[str], *, country: Optional[str] = None) -> Json:
        """Up to 100 profiles in one call; numbers not found are free."""
        body_key = next(k for k in self._ops["get_companies_batch"]["body"] if k != "country")
        return self._call("get_companies_batch", **{body_key: list(numbers)}, country=country)

    def financials(self, number: str, *, years: Years = None, country: Optional[str] = None) -> Json:
        """Figures from the filed accounts, one row per year. years: "2024,2025" or [2024, 2025]."""
        return self._call("get_financials", number, years=self._years(years), country=country)

    def resolve(self, *, q: Optional[str] = None, number: Optional[str] = None, cui: Optional[str] = None,
                domain: Optional[str] = None, postcode: Optional[str] = None, town: Optional[str] = None,
                limit: Optional[int] = None, country: Optional[str] = None) -> Json:
        """Find the company behind a name, a website or a number, with a confidence score.
        number + postcode: UK and fevio.co. cui: fevio.ro. country: fevio.co."""
        return self._call("resolve_company", q=q, number=number, cui=cui, domain=domain, postcode=postcode,
                          town=town, limit=limit, country=country)

    # ── UK and fevio.co ──────────────────────────────────────────────────────

    def officers(self, number: str, *, country: Optional[str] = None) -> Json:
        """Active directors and secretaries (fevio.co: register officers of other countries too)."""
        return self._call("get_officers", number, country=country)

    def owners(self, number: str, *, country: Optional[str] = None) -> Json:
        """Persons with significant control. UK companies."""
        return self._call("get_owners", number, country=country)

    def screening(self, number: str, *, country: Optional[str] = None) -> Json:
        """Sanctions and disqualified-director screening of the company, its officers and owners."""
        return self._call("get_screening", number, country=country)

    def beneficial_owners(self, number: str, *, country: Optional[str] = None) -> Json:
        """Shareholders and beneficial owners down to 0.01%. Needs Fevio Pro or bought credits."""
        return self._call("get_beneficial_owners", number, country=country)

    def score(self, number: str, *, country: Optional[str] = None) -> Json:
        """Fevio score, grade and pillars from the latest accounts."""
        return self._call("get_score", number, country=country)

    def filings(self, number: str, *, country: Optional[str] = None) -> Json:
        """The 20 latest Companies House filings."""
        return self._call("get_filings", number, country=country)

    # ── fevio.co only ────────────────────────────────────────────────────────

    def location(self, number: str, *, country: Optional[str] = None) -> Json:
        """Registered office with a map link."""
        return self._call("get_location", number, country=country)

    def contacts(self, number: str, *, country: Optional[str] = None) -> Json:
        """Website, general emails, phones and social pages. Needs Fevio Pro."""
        return self._call("get_contacts", number, country=country)

    def changes(self, number: str, *, days: Optional[int] = None, country: Optional[str] = None) -> Json:
        """Register, status and court changes in the last 1-365 days (default 90)."""
        return self._call("get_changes", number, days=days, country=country)

    def countries(self) -> Json:
        """The countries fevio.co serves and what each answers. Free, no key."""
        return self._call("get_countries")

    # ── fevio.ro only ────────────────────────────────────────────────────────

    def anaf(self, cui: str) -> Json:
        """Tax debts from the latest ANAF list."""
        return self._call("get_anaf", cui)

    def administrators(self, cui: str) -> Json:
        """Administrators and legal representatives."""
        return self._call("get_administrators", cui)

    def activities(self, cui: str) -> Json:
        """Main and authorised CAEN activities."""
        return self._call("get_activities", cui)

    def efactura(self, cui: str) -> Json:
        """RO e-Factura registration."""
        return self._call("get_efactura", cui)

    def monitor_oficial(self, cui: str, *, limit: Optional[int] = None) -> Json:
        """ANAF status-change history, newest first (limit 1-100, default 20)."""
        return self._call("get_monitor_oficial", cui, limit=limit)
