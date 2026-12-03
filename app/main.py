"""App FastAPI: landing del Taller POCUS + servidor MCP montado en la misma app."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import campana, config, db
from .mcp_server import mcp
from .seed_data import sembrar_si_vacia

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


def _contexto(request: Request, errores: dict | None = None, valores: dict | None = None) -> dict:
    return {
        "request": request,
        "sesiones": campana.calendario(),
        "estado": campana.estado(),
        "limite_iso": config.limite_dt().isoformat(),
        "abiertas": campana.inscripciones_abiertas(),
        "errores": errores or {},
        "v": valores or {},
    }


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
    sitio_web: str = Form(""),  # honeypot: los humanos no lo ven
):
    valores = {"nombre": nombre, "whatsapp": whatsapp, "profesion": profesion,
               "lugar_trabajo": lugar_trabajo, "sesion": sesion}

    # Anti-spam: si un bot llenó el campo oculto, fingimos éxito sin guardar nada.
    if sitio_web.strip():
        return RedirectResponse("/gracias", status_code=303)

    errores: dict[str, str] = {}
    nombre_l = " ".join(nombre.split())
    lugar = " ".join(lugar_trabajo.split())

    if not campana.inscripciones_abiertas():
        errores["general"] = "Las inscripciones de preventa cerraron el 31 de diciembre. ¡Gracias por tu interés!"

    if not (2 <= len(nombre_l) <= 80):
        errores["nombre"] = "Escribe tu nombre completo (entre 2 y 80 caracteres)."
    wa = campana.normalizar_whatsapp(whatsapp)
    if not wa:
        errores["whatsapp"] = "Ingresa un WhatsApp de Costa Rica de 8 dígitos (ej. 8888-8888 o +506 8888 8888)."
    elif wa[0] not in "5678":
        errores["whatsapp"] = "Ese número no parece un celular de Costa Rica."
    if profesion not in config.PROFESIONES:
        errores["profesion"] = "Elige tu profesión."
    if not (2 <= len(lugar) <= 80):
        errores["lugar_trabajo"] = "Cuéntanos dónde trabajas o tu especialidad."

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
            db.crear_inscripcion(nombre_l, wa, profesion, lugar, fecha)
        except db.SesionLlena:
            errores["sesion"] = "¡Uy! Esa sesión se acaba de llenar. Elige otra, por favor."
        except db.Duplicado:
            errores["sesion"] = "Ya hay una inscripción con este WhatsApp para esa sesión."

    if errores:
        return templates.TemplateResponse(
            request, "index.html", _contexto(request, errores, valores), status_code=400
        )

    qs = urlencode({"nombre": nombre_l.split()[0], "sesion": fecha.isoformat()})
    return RedirectResponse(f"/gracias?{qs}", status_code=303)


@app.get("/gracias", response_class=HTMLResponse)
def gracias(request: Request, nombre: str = "", sesion: str = ""):
    try:
        d = date.fromisoformat(sesion) if sesion else None
    except ValueError:
        d = None
    return templates.TemplateResponse(
        request, "gracias.html", {"request": request, "nombre": nombre[:40], "sesion": d}
    )


@app.get("/health")
def health():
    return JSONResponse({"ok": True})
