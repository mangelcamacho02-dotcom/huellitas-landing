"""Pruebas: python -m pytest -q   (usa una base SQLite temporal)."""
import os
import tempfile
from datetime import date

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ.pop("MCP_PATH_SECRET", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import campana, config  # noqa: E402
from app.main import app  # noqa: E402
from app.seed_data import INSCRIPCIONES_FICTICIAS, sembrar  # noqa: E402

HOY_DEMO = date(2026, 12, 3)
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture(autouse=True)
def hoy_fijo(monkeypatch):
    monkeypatch.setattr(config, "hoy", lambda: HOY_DEMO)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # arranca el lifespan -> auto-seed
        yield c


def form(**kw):
    base = {"nombre": "Ana Prueba", "whatsapp": "8888-1234", "profesion": "medico_general",
            "lugar_trabajo": "Emergencias", "sesion": "2027-02-13"}
    base.update(kw)
    return base


def libres(fecha):
    return {d["fecha_iso"]: d["libres"] for d in campana.calendario()}[fecha]


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def test_auto_seed_e_idempotencia(client):
    assert len(campana.listar(limite=50)) == len(INSCRIPCIONES_FICTICIAS)
    assert sembrar() == 0


def test_landing(client):
    html = client.get("/").text
    assert "<s>₡180.000</s>" in html and "₡120.000" in html
    assert "Taller POCUS" in html and "Institución y datos ficticios" in html


def test_whatsapp():
    assert campana.normalizar_whatsapp("+506 8888-1234") == "88881234"
    assert campana.normalizar_whatsapp("506-8888-1234") == "88881234"
    assert campana.normalizar_whatsapp("1234567") is None
    assert campana.normalizar_whatsapp("8888abcd") is None
    assert campana.enmascarar_whatsapp("88881234") == "8***-**34"


def test_inscripcion_baja_cupos(client):
    antes = libres("2027-02-13")
    r = client.post("/inscribirme", data=form(), follow_redirects=False)
    assert r.status_code == 303
    assert libres("2027-02-13") == antes - 1


def test_duplicado(client):
    r = client.post("/inscribirme", data=form())
    assert r.status_code == 400 and "Ya hay una inscripción" in r.text


def test_sesion_llena(client):
    faltan = libres("2027-02-06")
    for i in range(faltan):
        client.post("/inscribirme", data=form(whatsapp=f"700000{i:02d}", sesion="2027-02-06"))
    r = client.post("/inscribirme", data=form(whatsapp="60000000", sesion="2027-02-06"))
    assert r.status_code == 400 and "llenar" in r.text


def test_validaciones(client):
    r = client.post("/inscribirme", data=form(whatsapp="123", profesion="", sesion="2027-01-10"))
    assert r.status_code == 400
    assert "8 dígitos" in r.text and "Elige tu profesión" in r.text and "no es una sesión" in r.text


def test_honeypot_no_guarda(client):
    n = len(campana.listar(limite=50))
    r = client.post("/inscribirme", data=form(whatsapp="61110000", sitio_web="x"), follow_redirects=False)
    assert r.status_code == 303 and len(campana.listar(limite=50)) == n


def test_fecha_limite(client, monkeypatch):
    monkeypatch.setattr(config, "hoy", lambda: date(2027, 1, 2))
    r = client.post("/inscribirme", data=form(whatsapp="61112222", sesion="2027-01-30"))
    assert r.status_code == 400 and "cerraron" in r.text


def test_resumen():
    r = campana.resumen()
    maximo = max(x["inscritos"] for x in r["inscritos_por_sesion"])
    assert r["sesion_mas_llena"]["inscritos"] == maximo
    assert len(r["sugerencias"]) >= 2


@pytest.mark.parametrize("ruta", ["/mcp/", "/mcp"])
def test_mcp_montado(client, ruta):
    r = client.post(ruta, json=INIT, headers=MCP_HEADERS, follow_redirects=False)
    assert r.status_code == 200 and "Sonda Acad" in r.text
