"""Servidor MCP de Sonda Académica (FastMCP). Todas las herramientas son de SOLO LECTURA."""
from __future__ import annotations

import unicodedata
from datetime import date
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from . import campana, config

mcp = FastMCP(
    name="Sonda Académica",
    instructions=(
        "Datos en vivo del 'Taller POCUS: Ultrasonido en el Punto de Atención' de Sonda Académica "
        "(institución ficticia de educación médica continua en San José, Costa Rica; precios en colones). "
        "Usa estas herramientas para consultar cupos por sesión, inscripciones y armar reportes "
        "o ideas de publicaciones. Todo es de solo lectura y los WhatsApp vienen enmascarados."
    ),
)

SOLO_LECTURA = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}

_ALIAS_PROFESION = {
    "medico general": "medico_general", "medico_general": "medico_general", "general": "medico_general",
    "especialista": "especialista", "medico especialista": "especialista",
    "residente": "residente", "residentes": "residente",
    "enfermeria": "enfermeria", "enfermera": "enfermeria", "enfermero": "enfermeria",
}


def _sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _parse_sesion(sesion: str | None) -> date | None:
    if not sesion:
        return None
    try:
        d = date.fromisoformat(sesion.strip())
    except ValueError as e:
        raise ToolError("La sesión debe tener formato AAAA-MM-DD, por ejemplo 2027-01-16.") from e
    if d not in config.sesiones():
        fechas = ", ".join(s.isoformat() for s in config.sesiones())
        raise ToolError(f"{d.isoformat()} no es una sesión del taller. Sesiones: {fechas}.")
    return d


def _parse_profesion(profesion: str | None) -> str | None:
    if not profesion:
        return None
    clave = _ALIAS_PROFESION.get(_sin_tildes(profesion.strip().lower()))
    if not clave:
        raise ToolError("Profesión inválida. Usa: médico general, especialista, residente o enfermería.")
    return clave


@mcp.tool(annotations=SOLO_LECTURA)
def estado_campana() -> dict:
    """Estado general de la campaña del Taller POCUS: nombre del taller, qué incluye, precio regular y
    precio de preventa, códigos de descuento, sesiones, días que faltan para la fecha límite de inscripción,
    cupos totales, inscritos, libres, % de ocupación, pagos e ingresos, y personas en lista de espera.
    Úsala para una vista rápida de cómo va la campaña."""
    return campana.estado()


@mcp.tool(annotations=SOLO_LECTURA)
def cupos_por_sesion(
    solo_con_cupo: Annotated[bool, Field(description="Si es true, devuelve solo las sesiones que aún tienen cupos libres.")] = False,
) -> list[dict]:
    """Lista cada sesión del taller con fecha, día de la semana, inscritos, cupos libres y si todavía
    se puede elegir. Úsala para saber qué sesiones promocionar o cuáles están llenas."""
    filas = campana.calendario()
    if solo_con_cupo:
        filas = [d for d in filas if d["libres"] > 0]
    return [
        {"sesion": d["fecha_iso"], "dia": d["etiqueta"], "inscritos": d["inscritos"],
         "libres": d["libres"], "en_lista_de_espera": d["en_espera"], "disponible": d["disponible"]}
        for d in filas
    ]


_ALIAS_ESTADO = {"pagado": "pagado", "pagados": "pagado", "pendiente": "nuevo", "pendientes": "nuevo",
                 "nuevo": "nuevo", "pendiente de pago": "nuevo", "cancelado": "cancelado", "cancelados": "cancelado"}


def _parse_estado(estado: str | None) -> str | None:
    if not estado:
        return None
    clave = _ALIAS_ESTADO.get(_sin_tildes(estado.strip().lower()))
    if not clave:
        raise ToolError("Estado inválido. Usa: pagado, pendiente o cancelado.")
    return clave


@mcp.tool(annotations=SOLO_LECTURA)
def listar_inscritos(
    sesion: Annotated[str | None, Field(description="Filtra por sesión, formato AAAA-MM-DD (ej. 2027-01-16).")] = None,
    profesion: Annotated[str | None, Field(description="Filtra por profesión: médico general, especialista, residente o enfermería.")] = None,
    estado: Annotated[str | None, Field(description="Filtra por estado de pago: pagado, pendiente o cancelado.")] = None,
    limite: Annotated[int, Field(ge=1, le=50, description="Máximo de inscritos a devolver (1 a 50).")] = 20,
) -> dict:
    """Lista las inscripciones más recientes con nombre, profesión, lugar de trabajo, sesión, estado de pago,
    código de descuento y precio. El WhatsApp siempre viene enmascarado (ej. 8***-**12) para proteger la privacidad."""
    s = _parse_sesion(sesion)
    p = _parse_profesion(profesion)
    e = _parse_estado(estado)
    filas = campana.listar(sesion=s, profesion=p, estado=e, limite=limite)
    return {"cantidad": len(filas),
            "filtros": {"sesion": sesion, "profesion": profesion, "estado": estado, "limite": limite},
            "inscritos": filas}


@mcp.tool(annotations=SOLO_LECTURA)
def lista_de_espera(
    sesion: Annotated[str | None, Field(description="Filtra por sesión, formato AAAA-MM-DD (ej. 2027-01-09).")] = None,
) -> dict:
    """Personas anotadas en la lista de espera de sesiones llenas, con la sesión que les interesa.
    Úsala para saber si conviene abrir una sesión extra o a quién ofrecer un cupo liberado. WhatsApp enmascarado."""
    s = _parse_sesion(sesion)
    filas = campana.lista_espera(s)
    return {"cantidad": len(filas), "personas": filas}


@mcp.tool(annotations=SOLO_LECTURA)
def resumen_campana() -> dict:
    """Reporte completo de la campaña del Taller POCUS: totales, pagos (pagados, pendientes, ingresos
    confirmados y proyectados), inscritos y lista de espera por sesión, inscritos por profesión, uso de códigos
    de descuento, sesión más llena y más vacía, inscritos de los últimos 7 días y 2–3 sugerencias de acción.
    Úsala cuando pidan un reporte, análisis o ideas para un post."""
    return campana.resumen()
