"""Configuración: datos del taller y variables de entorno.

Ninguna clave vive en el código. Todo lo sensible se lee del entorno.
"""
from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

# --- Variables de entorno -------------------------------------------------

# Railway inyecta DATABASE_URL al referenciar el servicio Postgres.
# Si no existe, se usa SQLite local (leads.db).
DATABASE_URL: str = os.getenv("DATABASE_URL", "").strip()

# Si existe, el MCP se monta en /mcp-<secreto> en vez de /mcp.
MCP_PATH_SECRET: str = os.getenv("MCP_PATH_SECRET", "").strip()

# Carga automática de inscripciones ficticias si la tabla está vacía (por defecto: sí).
AUTO_SEED: bool = os.getenv("AUTO_SEED", "true").strip().lower() not in {"0", "false", "no", "off"}

# URL pública de la landing (opcional; solo se usa en las respuestas del MCP).
PUBLIC_URL: str = os.getenv("PUBLIC_URL", "").strip().rstrip("/")

# --- Datos de la institución y el taller (todo ficticio) ------------------

TZ = ZoneInfo("America/Costa_Rica")

NEGOCIO = "Sonda Académica"
NEGOCIO_DESCRIPCION = "Educación médica continua"
CIUDAD = "San José, Costa Rica"
OFERTA = "Taller POCUS: Ultrasonido en el Punto de Atención"
OFERTA_CORTA = "Taller POCUS"
HORARIO = "Sábados de 8:00 a. m. a 5:00 p. m."
INCLUYE = [
    "8 horas de práctica con equipos de ultrasonido y modelos",
    "Protocolos e-FAST, pulmonar, cardiaco básico y vascular",
    "1 instructor por cada 4 participantes",
    "Certificado de 8 horas de educación médica continua",
    "Material digital de consulta y refrigerio",
]
PRECIO_ANCLA = 180_000
PRECIO_OFERTA = 120_000
CUPOS_POR_SESION = 12
SESIONES = [
    date(2027, 1, 9),
    date(2027, 1, 16),
    date(2027, 1, 23),
    date(2027, 1, 30),
    date(2027, 2, 6),
    date(2027, 2, 13),
]
FECHA_LIMITE = date(2026, 12, 31)  # último día para inscribirse con precio de preventa (inclusive)

PROFESIONES = {
    "medico_general": "Médico general",
    "especialista": "Médico especialista",
    "residente": "Residente",
    "enfermeria": "Enfermería",
}

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def sesiones() -> list[date]:
    return list(SESIONES)


def ahora() -> datetime:
    return datetime.now(TZ)


def hoy() -> date:
    return ahora().date()


def limite_dt() -> datetime:
    """Fin del día límite en hora de Costa Rica."""
    return datetime.combine(FECHA_LIMITE, datetime.max.time(), tzinfo=TZ).replace(microsecond=0)


def colones(monto: int) -> str:
    return "₡" + f"{monto:,}".replace(",", ".")


def fecha_larga(d: date) -> str:
    texto = f"{DIAS_SEMANA[d.weekday()]} {d.day} de {MESES[d.month - 1]}"
    return texto + (f" de {d.year}" if d.year != FECHA_LIMITE.year else "")


def fecha_corta(d: date) -> str:
    return f"{d.day} {MESES_CORTOS[d.month - 1]}"


def mcp_path() -> str:
    return f"/mcp-{MCP_PATH_SECRET}" if MCP_PATH_SECRET else "/mcp"
