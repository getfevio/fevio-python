import inspect
import json

import httpx
import pytest

from fevio import SITES, Fevio, FevioError, _OPS

# method name -> operationId
METHODS = {
    "credits": "get_credits", "search": "search_companies", "company": "get_company",
    "batch": "get_companies_batch", "financials": "get_financials", "resolve": "resolve_company",
    "officers": "get_officers", "owners": "get_owners", "screening": "get_screening",
    "beneficial_owners": "get_beneficial_owners", "score": "get_score", "filings": "get_filings",
    "location": "get_location", "contacts": "get_contacts", "changes": "get_changes", "countries": "get_countries",
    "anaf": "get_anaf", "administrators": "get_administrators", "activities": "get_activities",
    "efactura": "get_efactura", "monitor_oficial": "get_monitor_oficial",
}


def client(site="uk", status=200, body=None, seen=None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body if body is not None else {"cost": 0.2, "credits": 9.8, "data": {}})
    return Fevio("hf_test", site=site, http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_every_endpoint_has_a_method():
    every_op = {op for v in _OPS.values() for op in v["operations"]}
    assert every_op == set(METHODS.values())


def test_method_params_match_the_spec():
    for name, op in METHODS.items():
        spec_params = {p for v in _OPS.values() if op in v["operations"]
                       for p in v["operations"][op]["query"] + v["operations"][op]["body"]}
        params = inspect.signature(getattr(Fevio, name)).parameters.values()
        sig = {p.name for p in params if p.kind == p.KEYWORD_ONLY}  # positional = path id or batch list
        if name == "search":
            sig.add("q")
        if op == "get_companies_batch":
            spec_params -= {"numbers", "cuis"}
        assert sig == spec_params, (name, sig, spec_params)


@pytest.mark.parametrize("site", ["uk", "ro", "co"])
def test_each_endpoint_hits_the_right_url(site):
    for name, op in METHODS.items():
        spec = _OPS[site]["operations"].get(op)
        seen = []
        c = client(site, seen=seen)
        args = []
        if "{" in (spec or {}).get("path", ""):
            args = ["12345678"]
        if name == "batch":
            args = [["12345678"]]
        if spec is None:
            positional = [p for p in inspect.signature(getattr(Fevio, name)).parameters.values()
                          if p.kind == p.POSITIONAL_OR_KEYWORD and p.name != "self"]
            with pytest.raises(ValueError):
                getattr(c, name)(*(["12345678"] if positional else []))
            continue
        kwargs = {"q": "tesco"} if name in ("search", "resolve") else {}
        getattr(c, name)(*args, **kwargs)
        req = seen[0]
        assert req.method == spec["method"]
        assert req.url.path == "/api/v1" + spec["path"].replace("{number}", "12345678").replace("{cui}", "12345678")
        assert str(req.url).startswith(SITES[site])
        assert (req.headers.get("x-api-key") == "hf_test") == spec["auth"]


def test_query_params_and_years_list():
    seen = []
    client("uk", seen=seen).financials("00445790", years=[2024, 2025])
    assert seen[0].url.params["years"] == "2024,2025"
    seen.clear()
    client("ro", seen=seen).search("dedeman", judet="Bacău", per_page=25)
    assert dict(seen[0].url.params) == {"q": "dedeman", "judet": "Bacău", "per_page": "25"}


def test_batch_body_key_per_site():
    for site, key in (("uk", "numbers"), ("ro", "cuis"), ("co", "numbers")):
        seen = []
        client(site, seen=seen).batch(["1", "2"])
        assert json.loads(seen[0].content) == {key: ["1", "2"]}


def test_param_not_on_site_is_refused():
    with pytest.raises(ValueError):
        client("uk").search("tesco", judet="Cluj")
    with pytest.raises(ValueError):
        client("uk").company("00445790", country="ro")


def test_cc_id_keeps_colon():
    seen = []
    client("co", seen=seen).company("ro:3094980")
    assert seen[0].url.raw_path == b"/api/v1/companies/ro:3094980"


def test_error_raises_with_code():
    body = {"detail": {"error": "COMPANY_NOT_FOUND", "message": "No company found with number 99999999."}}
    with pytest.raises(FevioError) as e:
        client("uk", status=404, body=body).company("99999999")
    assert e.value.status == 404 and e.value.code == "COMPANY_NOT_FOUND"


def test_pending_answer_is_returned():
    body = {"state": "pending", "message": "retry", "cost": 0.0}
    assert client("uk", status=202, body=body).officers("00445790")["state"] == "pending"


def test_key_from_env(monkeypatch):
    monkeypatch.setenv("FEVIO_API_KEY", "hf_env")
    assert Fevio().api_key == "hf_env"


def test_missing_key():
    c = Fevio(api_key=None, site="co", http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))))
    c.api_key = None
    assert c.countries() == {}  # free endpoint, no key needed
    with pytest.raises(ValueError):
        c.credits()
