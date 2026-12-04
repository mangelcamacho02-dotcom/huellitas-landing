"""App FastAPI: landing del Taller POCUS + servidor MCP montado en la misma app."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from pydantic import BaseModel, Field
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import admin, campana, chatbot, config, db
from .mcp_server import mcp
from .seed_data import completar_datos, sembrar_espera_si_vacia, sembrar_si_vacia

log = logging.getLogger("sonda")
BASE = Path(__file__).resolve().parent

# App MCP (transporte HTTP streamable). path="/" porque la montamos en un prefijo.
mcp_app = mcp.http_app(path="/")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if config.AUTO_SEED:
        n = sembrar_si_vacia()
        if n:
            log.warning("Tabla inscripciones vacía: se cargaron %s inscripciones ficticias.", n)
        if sembrar_espera_si_vacia():
            log.warning("Lista de espera vacía: se cargaron registros ficticios.")
    completar_datos()
    # El lifespan del MCP es obligatorio para que funcione su gestor de sesiones.
    async with mcp_app.lifespan(app):
        yield


app = FastAPI(title="Sonda Académica — Taller POCUS", lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount(config.mcp_path(), mcp_app)


class MCPSinBarraFinal:
    """Acepta la URL del MCP con o sin barra final, sin redirección 307.

    Algunos clientes (como el conector de claude.ai) no siguen la redirección
    de /mcp-xxx a /mcp-xxx/, así que reescribimos la ruta internamente.
    """

    def __init__(self, asgi_app):
        self.app = asgi_app
        self.ruta = config.mcp_path()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == self.ruta:
            scope = dict(scope, path=self.ruta + "/", raw_path=(self.ruta + "/").encode())
        await self.app(scope, receive, send)


app.add_middleware(MCPSinBarraFinal)

templates = Jinja2Templates(directory=BASE / "templates")
templates.env.globals.update(
    colones=config.colones,
    fecha_larga=config.fecha_larga,
    fecha_corta=config.fecha_corta,
    cfg=config,
)


def _contexto(request: Request, errores: dict | None = None, valores: dict | None = None,
              espera: dict | None = None) -> dict:
    sesiones = campana.calendario()
    return {
        "request": request,
        "sesiones": sesiones,
        "llenas": [d for d in sesiones if d["llena"] and d["fecha"] > config.hoy()],
        "estado": campana.estado(),
        "limite_iso": config.limite_dt().isoformat(),
        "abiertas": campana.inscripciones_abiertas(),
        "errores": errores or {},
        "v": valores or {},
        "espera": espera or {},
        "base_url": _base_url(request),
        "chat_ia": chatbot.ia_activa(),
        "codigos_js": json.dumps({c: {"pct": pct, "requiere": req} for c, (pct, req) in config.CODIGOS.items()}),
    }


def _base_url(request: Request) -> str:
    return config.PUBLIC_URL or str(request.base_url).rstrip("/")


def _validar_basicos(nombre: str, whatsapp: str, errores: dict, prefijo: str = "") -> tuple[str, str | None]:
    nombre_l = " ".join(nombre.split())
    if not (2 <= len(nombre_l) <= 80):
        errores[prefijo + "nombre"] = "Escribe tu nombre completo (entre 2 y 80 caracteres)."
    wa = campana.normalizar_whatsapp(whatsapp)
    if not wa:
        errores[prefijo + "whatsapp"] = "Ingresa un WhatsApp de Costa Rica de 8 dígitos (ej. 8888-8888 o +506 8888 8888)."
    elif wa[0] not in "5678":
        errores[prefijo + "whatsapp"] = "Ese número no parece un celular de Costa Rica."
        wa = None
    return nombre_l, wa


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    return templates.TemplateResponse(request, "index.html", _contexto(request))


@app.post("/inscribirme", response_class=HTMLResponse)
def inscribirme(
    request: Request,
    nombre: str = Form(""),
    whatsapp: str = Form(""),
    profesion: str = Form(""),
    lugar_trabajo: str = Form(""),
    sesion: str = Form(""),
    codigo: str = Form(""),
    sitio_web: str = Form(""),  # honeypot: los humanos no lo ven
):
    valores = {"nombre": nombre, "whatsapp": whatsapp, "profesion": profesion,
               "lugar_trabajo": lugar_trabajo, "sesion": sesion, "codigo": codigo}

    # Anti-spam: si un bot llenó el campo oculto, fingimos éxito sin guardar nada.
    if sitio_web.strip():
        return RedirectResponse("/gracias", status_code=303)

    errores: dict[str, str] = {}
    if not campana.inscripciones_abiertas():
        errores["general"] = "Las inscripciones de preventa cerraron el 31 de diciembre. ¡Gracias por tu interés!"

    nombre_l, wa = _validar_basicos(nombre, whatsapp, errores)
    if profesion not in config.PROFESIONES:
        errores["profesion"] = "Elige tu profesión."
    lugar = " ".join(lugar_trabajo.split())
    if not (2 <= len(lugar) <= 80):
        errores["lugar_trabajo"] = "Cuéntanos dónde trabajas o tu especialidad."

    precio, codigo_ok, error_codigo = config.aplicar_codigo(codigo, profesion)
    if error_codigo and "profesion" not in errores:
        errores["codigo"] = error_codigo

    fecha: date | None = None
    try:
        fecha = date.fromisoformat(sesion)
    except ValueError:
        errores["sesion"] = "Elige una sesión del taller."
    if fecha and "sesion" not in errores and "general" not in errores:
        if fecha not in config.sesiones():
            errores["sesion"] = "Esa fecha no es una sesión del taller."
        elif not campana.sesion_disponible(fecha):
            errores["sesion"] = "Esa sesión ya no está disponible. Elige otra, por favor."

    if not errores:
        try:
            db.crear_inscripcion(nombre_l, wa, profesion, lugar, fecha, codigo_ok, precio)
        except db.SesionLlena:
            errores["sesion"] = "¡Uy! Esa sesión se acaba de llenar. Elige otra o anótate en la lista de espera."
        except db.Duplicado:
            errores["sesion"] = "Ya hay una inscripción con este WhatsApp para esa sesión."

    if errores:
        return templates.TemplateResponse(
            request, "index.html", _contexto(request, errores, valores), status_code=400
        )

    qs = urlencode({"nombre": nombre_l.split()[0], "sesion": fecha.isoformat(), "precio": precio,
                    "codigo": codigo_ok or ""})
    return RedirectResponse(f"/gracias?{qs}", status_code=303)


@app.post("/lista-espera", response_class=HTMLResponse)
def lista_espera(
    request: Request,
    nombre: str = Form(""),
    whatsapp: str = Form(""),
    sesion: str = Form(""),
    sitio_web: str = Form(""),
):
    if sitio_web.strip():
        return RedirectResponse("/?espera=ok#espera", status_code=303)
    errores: dict[str, str] = {}
    nombre_l, wa = _validar_basicos(nombre, whatsapp, errores, prefijo="e_")
    fecha = None
    try:
        fecha = date.fromisoformat(sesion)
    except ValueError:
        errores["e_sesion"] = "Elige la sesión que te interesa."
    if fecha and fecha not in config.sesiones():
        errores["e_sesion"] = "Esa fecha no es una sesión del taller."
    elif fecha and fecha <= config.hoy():
        errores["e_sesion"] = "Esa sesión ya pasó."
    if not errores and not db.agregar_espera(nombre_l, wa, fecha):
        errores["e_sesion"] = "Ya estás en la lista de espera de esa sesión."
    if errores:
        valores = {"e_nombre": nombre, "e_whatsapp": whatsapp, "e_sesion": sesion}
        return templates.TemplateResponse(
            request, "index.html", _contexto(request, errores, valores), status_code=400
        )
    return RedirectResponse(f"/?{urlencode({'espera': fecha.isoformat()})}#espera", status_code=303)


@app.get("/gracias", response_class=HTMLResponse)
def gracias(request: Request, nombre: str = "", sesion: str = "", precio: str = "", codigo: str = ""):
    try:
        d = date.fromisoformat(sesion) if sesion else None
    except ValueError:
        d = None
    if d not in config.sesiones():
        d = None
    try:
        monto = int(precio)
    except ValueError:
        monto = config.PRECIO_OFERTA
    if monto not in {config.aplicar_codigo(c, p)[0] for c in ["", *config.CODIGOS] for p in config.PROFESIONES}:
        monto = config.PRECIO_OFERTA
    codigo = codigo.upper() if codigo.upper() in config.CODIGOS else ""
    nombre = nombre[:40]
    wa_link = None
    if config.WHATSAPP_CONTACTO and d:
        texto = (f"Hola, soy {nombre}. Me inscribí al Taller POCUS del {config.fecha_larga(d)} "
                 f"({config.colones(monto)}{' con código ' + codigo if codigo else ''}). "
                 "¿Cómo hago el pago?")
        wa_link = f"https://wa.me/506{config.WHATSAPP_CONTACTO}?{urlencode({'text': texto})}"
    return templates.TemplateResponse(
        request, "gracias.html",
        {"request": request, "nombre": nombre, "sesion": d, "precio": monto, "codigo": codigo,
         "wa_link": wa_link, "base_url": _base_url(request)},
    )


@app.get("/calendario/{sesion}.ics")
def calendario_ics(sesion: str):
    try:
        d = date.fromisoformat(sesion)
    except ValueError:
        d = None
    if d not in config.sesiones():
        return Response("Sesión no encontrada", status_code=404, media_type="text/plain")
    inicio_utc = datetime.combine(d, time(*config.HORA_INICIO), tzinfo=config.TZ).astimezone(timezone.utc)
    fin_utc = datetime.combine(d, time(*config.HORA_FIN), tzinfo=config.TZ).astimezone(timezone.utc)
    fmt = "%Y%m%dT%H%M%SZ"

    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")

    lineas = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sonda Academica//Taller POCUS//ES", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "BEGIN:VEVENT",
        f"UID:pocus-{d.isoformat()}@sonda-academica",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime(fmt)}",
        f"DTSTART:{inicio_utc.strftime(fmt)}",
        f"DTEND:{fin_utc.strftime(fmt)}",
        f"SUMMARY:{esc(config.OFERTA)}",
        f"LOCATION:{esc(config.LUGAR)}",
        f"DESCRIPTION:{esc('Taller práctico de 8 horas. Lleva tu celular cargado y ropa cómoda. Proyecto académico con datos ficticios.')}",
        "BEGIN:VALARM", "TRIGGER:-P1D", "ACTION:DISPLAY", "DESCRIPTION:Mañana es el Taller POCUS", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return Response("\r\n".join(lineas) + "\r\n", media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="taller-pocus-{d.isoformat()}.ics"'})


class MensajeChat(BaseModel):
    rol: str = Field(pattern="^(user|assistant)$")
    texto: str = Field(min_length=1, max_length=3000)


class PeticionChat(BaseModel):
    mensajes: list[MensajeChat] = Field(min_length=1, max_length=40)


@app.post("/api/chat")
def chat(peticion: PeticionChat, request: Request):
    ultimo = peticion.mensajes[-1]
    if ultimo.rol != "user" or len(ultimo.texto) > chatbot.MAX_CARACTERES:
        return JSONResponse({"error": f"Escribe una pregunta de máximo {chatbot.MAX_CARACTERES} caracteres."},
                            status_code=400)
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else "desconocida"))
    if not chatbot.permitir(ip):
        return JSONResponse({"error": "Muchas preguntas seguidas. Espera unos minutos, por favor."},
                            status_code=429)
    # El historial empieza con el visitante; se envían solo los últimos turnos.
    recientes = peticion.mensajes[-chatbot.MAX_MENSAJES:]
    while recientes and recientes[0].rol != "user":
        recientes = recientes[1:]
    historial = [{"role": m.rol, "content": m.texto.strip()[:3000]} for m in recientes]
    respuesta, fuente = chatbot.responder(historial)
    return {"respuesta": respuesta, "fuente": fuente}


@app.get("/health")
def health():
    return JSONResponse({"ok": True})


app.include_router(admin.router)
