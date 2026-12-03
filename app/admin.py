"""Panel privado del organizador: /admin (usuario "admin", contraseña en ADMIN_PASSWORD).

Es la única parte de la app que modifica inscripciones (estado de pago). El MCP sigue siendo de solo lectura.
Si ADMIN_PASSWORD no está definida, el panel no existe (404).
"""
from __future__ import annotations

import csv
import io
import secrets
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from . import campana, config, db

router = APIRouter(prefix="/admin")
_basic = HTTPBasic(auto_error=False, realm="Panel Sonda Academica")
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
templates.env.globals.update(colones=config.colones, fecha_larga=config.fecha_larga,
                             fecha_corta=config.fecha_corta, cfg=config)


def requiere_admin(request: Request, cred: HTTPBasicCredentials | None = Depends(_basic)) -> None:
    if not config.ADMIN_PASSWORD:
        raise HTTPException(status_code=404)
    ok = cred is not None and secrets.compare_digest(cred.username.encode(), b"admin") and \
        secrets.compare_digest(cred.password.encode(), config.ADMIN_PASSWORD.encode())
    if not ok:
        raise HTTPException(status_code=401, detail="Credenciales inválidas",
                            headers={"WWW-Authenticate": 'Basic realm="Panel Sonda Academica"'})
    if request.method == "POST":
        # Protección CSRF: el formulario debe venir de este mismo sitio.
        origen = request.headers.get("origin") or request.headers.get("referer") or ""
        if urlparse(origen).netloc != request.headers.get("host", ""):
            raise HTTPException(status_code=403, detail="Origen no permitido")


def _inscritos() -> list[dict]:
    t = db.inscripciones
    with db.engine().connect() as c:
        filas = c.execute(select(t).order_by(t.c.sesion, t.c.creado_en)).mappings().all()
    return [dict(f, sesion=db.a_fecha(f["sesion"]), precio_final=db.precio_de(f)) for f in filas]


def _espera() -> list[dict]:
    t = db.lista_espera
    with db.engine().connect() as c:
        filas = c.execute(select(t).order_by(t.c.sesion, t.c.creado_en)).mappings().all()
    return [dict(f, sesion=db.a_fecha(f["sesion"])) for f in filas]


@router.get("", response_class=HTMLResponse, dependencies=[Depends(requiere_admin)])
def panel(request: Request, sesion: str = "", estado: str = "", aviso: str = ""):
    filas = _inscritos()
    if sesion:
        filas = [f for f in filas if f["sesion"].isoformat() == sesion]
    if estado in config.ESTADOS:
        filas = [f for f in filas if f["estado"] == estado]
    return templates.TemplateResponse(request, "admin.html", {
        "request": request,
        "filas": filas,
        "espera": _espera(),
        "resumen": campana.resumen(),
        "sesiones": campana.calendario(),
        "f_sesion": sesion,
        "f_estado": estado,
        "aviso": aviso,
    })


@router.post("/estado", dependencies=[Depends(requiere_admin)])
def cambiar_estado(id: int = Form(...), estado: str = Form(...), volver: str = Form("")):
    aviso = ""
    try:
        if not db.cambiar_estado(id, estado):
            aviso = "No se encontró esa inscripción."
    except ValueError:
        aviso = "Estado inválido."
    except db.SesionLlena:
        aviso = "No se puede reactivar: esa sesión ya está llena."
    destino = "/admin" + (volver if volver.startswith("?") else "")
    if aviso:
        destino += ("&" if "?" in destino else "?") + "aviso=" + aviso.replace(" ", "+")
    return RedirectResponse(destino, status_code=303)


@router.get("/inscritos.csv", dependencies=[Depends(requiere_admin)])
def exportar_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "inscrito_en", "nombre", "whatsapp", "profesion", "lugar_trabajo",
                "sesion", "estado", "codigo", "precio"])
    for f in _inscritos():
        w.writerow([f["id"], f["creado_en"].isoformat() if f["creado_en"] else "", f["nombre"], f["whatsapp"],
                    config.PROFESIONES.get(f["profesion"], f["profesion"]), f["lugar_trabajo"],
                    f["sesion"].isoformat(), config.ESTADOS.get(f["estado"], f["estado"]),
                    f["codigo"] or "", f["precio_final"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="inscritos-taller-pocus.csv"'})
