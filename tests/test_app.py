"""Pruebas: python -m pytest -q   (usa una base SQLite temporal)."""
import json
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


# --- Funciones nuevas ---------------------------------------------------------

def test_codigo_residente(client):
    r = client.post("/inscribirme", data=form(whatsapp="61230001", profesion="residente", codigo="residente20",
                                              sesion="2027-01-30"), follow_redirects=False)
    assert r.status_code == 303 and "precio=96000" in r.headers["location"]
    fila = campana.listar(sesion=date(2027, 1, 30), limite=1)[0]
    assert fila["codigo_descuento"] == "RESIDENTE20" and fila["precio"] == "₡96.000"


def test_codigo_invalido_o_no_aplica(client):
    r = client.post("/inscribirme", data=form(whatsapp="61230002", codigo="RESIDENTE20", sesion="2027-01-30"))
    assert r.status_code == 400 and "solo para residentes" in r.text
    r = client.post("/inscribirme", data=form(whatsapp="61230003", codigo="GRATIS", sesion="2027-01-30"))
    assert r.status_code == 400 and "no existe" in r.text


def test_lista_espera(client):
    r = client.post("/lista-espera", data={"nombre": "Eva Espera", "whatsapp": "8999-0000", "sesion": "2027-01-09"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert any(p["nombre"] == "Eva Espera" for p in campana.lista_espera(date(2027, 1, 9)))
    r = client.post("/lista-espera", data={"nombre": "Eva Espera", "whatsapp": "89990000", "sesion": "2027-01-09"})
    assert r.status_code == 400 and "Ya estás" in r.text


def test_ics(client):
    r = client.get("/calendario/2027-01-16.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "DTSTART:20270116T140000Z" in r.text and "\r\n" in r.text
    assert client.get("/calendario/2027-01-17.ics").status_code == 404


def test_gracias_whatsapp(client, monkeypatch):
    monkeypatch.setattr(config, "WHATSAPP_CONTACTO", "70000000")
    r = client.get("/gracias?nombre=Ana&sesion=2027-01-16&precio=96000&codigo=RESIDENTE20")
    assert "wa.me/50670000000" in r.text and "₡96.000" in r.text and ".ics" in r.text
    r = client.get("/gracias?nombre=Ana&sesion=2027-01-16&precio=1")  # precio manipulado
    assert "₡120.000" in r.text
    monkeypatch.setattr(config, "WHATSAPP_CONTACTO", "")
    assert "wa.me" not in client.get("/gracias?nombre=Ana&sesion=2027-01-16").text


def test_landing_secciones(client):
    html = client.get("/").text
    for texto in ("Programa del día", "Instructores", "Preguntas frecuentes", "Lista de espera",
                  "og:image", "RESIDENTE20"):
        assert texto in html


def test_admin(client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    assert client.get("/admin").status_code == 404
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "clave-prueba")
    assert client.get("/admin").status_code == 401
    assert client.get("/admin", auth=("admin", "mal")).status_code == 401
    r = client.get("/admin", auth=("admin", "clave-prueba"))
    assert r.status_code == 200 and "Pendientes de pago" in r.text
    csv = client.get("/admin/inscritos.csv", auth=("admin", "clave-prueba"))
    assert csv.status_code == 200 and "whatsapp" in csv.text


def test_admin_cancelar_libera_cupo(client, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "clave-prueba")
    llena = "2027-01-09"
    assert libres(llena) == 0
    fila = campana.listar(sesion=date(2027, 1, 9), limite=1)[0]
    # Sin Origin del mismo sitio: rechazado (CSRF)
    r = client.post("/admin/estado", data={"id": fila["id"], "estado": "cancelado"}, auth=("admin", "clave-prueba"),
                    headers={"origin": "https://otro-sitio.com"}, follow_redirects=False)
    assert r.status_code == 403
    r = client.post("/admin/estado", data={"id": fila["id"], "estado": "cancelado"}, auth=("admin", "clave-prueba"),
                    headers={"origin": "http://testserver"}, follow_redirects=False)
    assert r.status_code == 303 and libres(llena) == 1
    # Ocupamos el cupo liberado y luego intentar reactivar debe fallar
    client.post("/inscribirme", data=form(whatsapp="61239999", sesion=llena))
    r = client.post("/admin/estado", data={"id": fila["id"], "estado": "pagado"}, auth=("admin", "clave-prueba"),
                    headers={"origin": "http://testserver"}, follow_redirects=False)
    assert "llena" in r.headers["location"]


def test_mcp_herramientas_nuevas(client):
    hdr = {**MCP_HEADERS, "Content-Type": "application/json"}
    r = client.post("/mcp/", json=INIT, headers=hdr)
    sid = r.headers.get("mcp-session-id")
    h = {**hdr, **({"mcp-session-id": sid} if sid else {}), "mcp-protocol-version": "2025-06-18"}
    client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=h)
    r = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, headers=h)
    for nombre in ("estado_campana", "cupos_por_sesion", "listar_inscritos", "lista_de_espera", "resumen_campana"):
        assert nombre in r.text
    res = campana.resumen()
    assert {"pagos", "uso_codigos_descuento"} <= res.keys()


# --- Chatbot ------------------------------------------------------------------
from types import SimpleNamespace  # noqa: E402

from app import chatbot  # noqa: E402


def test_chat_local_cupos_y_precio(client, monkeypatch):
    monkeypatch.setattr(chatbot, "API_KEY", "")
    r = client.post("/api/chat", json={"mensajes": [{"rol": "user", "texto": "¿Quedan cupos?"}]})
    assert r.status_code == 200 and r.json()["fuente"] == "automatico"
    assert "cupos" in r.json()["respuesta"] and "agotada" in r.json()["respuesta"]
    r = client.post("/api/chat", json={"mensajes": [{"rol": "user", "texto": "cuanto cuesta"}]})
    assert "₡120.000" in r.json()["respuesta"]
    assert "RESIDENTE20" in chatbot.responder_local("hay descuento para residentes?")


def test_chat_validacion_y_limite(client, monkeypatch):
    monkeypatch.setattr(chatbot, "API_KEY", "")
    assert client.post("/api/chat", json={"mensajes": [{"rol": "user", "texto": "x" * 700}]}).status_code == 400
    assert client.post("/api/chat", json={"mensajes": [{"rol": "assistant", "texto": "hola"}]}).status_code == 400
    assert client.post("/api/chat", json={"mensajes": [{"rol": "system", "texto": "hola"}]}).status_code == 422
    monkeypatch.setattr(chatbot, "LIMITE_POR_IP", 2)
    chatbot._uso.clear()
    cuerpo = {"mensajes": [{"rol": "user", "texto": "hola"}]}
    codigos = [client.post("/api/chat", json=cuerpo, headers={"x-forwarded-for": "9.9.9.9"}).status_code for _ in range(3)]
    assert codigos == [200, 200, 429]
    chatbot._uso.clear()


class _ClienteFalso:
    """Simula la API: primero pide la herramienta, luego responde con texto."""

    def __init__(self):
        self.llamadas = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.llamadas.append(kw)
        if len(self.llamadas) == 1:
            return SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="tool_use", id="tu_1", name="consultar_cupos", input={})])
        resultado = kw["messages"][-1]["content"][0]
        assert resultado["type"] == "tool_result" and "sesiones" in resultado["content"]
        return SimpleNamespace(stop_reason="end_turn", content=[
            SimpleNamespace(type="text", text="Quedan cupos el 13 de febrero.")])


def test_chat_claude_usa_herramienta():
    falso = _ClienteFalso()
    texto = chatbot.responder_con_claude([{"role": "user", "content": "¿Hay cupos?"}], cliente=falso)
    assert texto == "Quedan cupos el 13 de febrero."
    primera = falso.llamadas[0]
    assert primera["model"] == "claude-opus-5-5" and primera["tools"][0]["name"] == "consultar_cupos"
    assert primera["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in primera["betas"]
    assert "inscritos" not in json.dumps(chatbot.disponibilidad())  # sin datos personales


def test_chat_cae_a_automatico_si_falla_la_api(client, monkeypatch):
    monkeypatch.setattr(chatbot, "API_KEY", "clave-falsa")
    monkeypatch.setattr(chatbot, "responder_con_claude", lambda h: (_ for _ in ()).throw(RuntimeError("caída")))
    chatbot._uso.clear()
    r = client.post("/api/chat", json={"mensajes": [{"rol": "user", "texto": "¿Qué incluye?"}]})
    assert r.status_code == 200 and r.json()["fuente"] == "automatico" and "Incluye" in r.json()["respuesta"]
