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

# Contraseña del panel /admin (usuario: admin). Si no existe, el panel queda desactivado.
ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "").strip()

# WhatsApp de contacto del organizador (8 dígitos). Si no existe, no se muestra el botón.
WHATSAPP_CONTACTO: str = "".join(ch for ch in os.getenv("WHATSAPP_CONTACTO", "") if ch.isdigit())[-8:]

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

LUGAR = "San José, Costa Rica (la dirección exacta se envía por WhatsApp al confirmar)"
HORA_INICIO = (8, 0)
HORA_FIN = (17, 0)

PROGRAMA = [
    ("8:00", "Bienvenida y principios físicos del ultrasonido: perillas que sí importan"),
    ("9:00", "e-FAST en trauma: líquido libre y neumotórax"),
    ("10:30", "Refrigerio"),
    ("10:45", "Ultrasonido pulmonar: líneas B, consolidación y derrame"),
    ("12:15", "Almuerzo libre"),
    ("13:15", "Cardiaco básico: ventanas, función global y derrame pericárdico"),
    ("14:45", "Vascular: TVP en 2 puntos y acceso venoso guiado"),
    ("16:00", "Casos integrados y evaluación práctica"),
    ("16:45", "Cierre y entrega de certificados"),
]

INSTRUCTORES = [
    ("Dra. Valeria Ortiz", "Medicina de emergencias", "12 años de experiencia en POCUS y formación de residentes."),
    ("Dr. Esteban Rojas", "Medicina interna", "Instructor de ultrasonido pulmonar y vascular desde 2017."),
    ("Lic. Andrea Brenes", "Enfermería en cuidados críticos", "Especialista en accesos venosos guiados por ultrasonido."),
]

DATOS_CLAVE = [
    ("8 h", "de práctica guiada"),
    ("1:4", "instructor por participante"),
    ("12", "cupos por sesión"),
    ("4", "protocolos clínicos"),
]

PARA_QUIEN = [
    ("🚑", "Médicos generales", "En emergencias, EBAIS o consulta: decisiones más rápidas junto a la camilla."),
    ("🎓", "Residentes", "Refuerza lo que ves en guardia con práctica supervisada y 20 % de descuento."),
    ("🩺", "Especialistas", "Medicina interna, anestesia, geriatría y más: suma POCUS a tu valoración diaria."),
    ("💉", "Enfermería", "Accesos venosos guiados y valoración básica en cuidados críticos."),
]

RESULTADOS = [
    "Configurar el equipo y elegir el transductor correcto en segundos",
    "Detectar líquido libre y neumotórax con el protocolo e-FAST",
    "Reconocer líneas B, consolidaciones y derrame pleural",
    "Valorar función cardiaca global y derrame pericárdico",
    "Descartar TVP con la técnica de 2 puntos",
    "Canalizar una vía venosa guiada por ultrasonido",
]

TESTIMONIOS = [
    ("Me llevé técnica real, no solo teoría. El lunes siguiente ya estaba usando e-FAST en la guardia.",
     "Médica general", "Emergencias"),
    ("Los grupos pequeños hacen la diferencia: escaneé más en 8 horas que en meses de residencia.",
     "Residente", "Medicina interna"),
    ("La parte de accesos venosos guiados me cambió la práctica en la UCI.",
     "Enfermero", "Cuidados intensivos"),
]

PREGUNTAS = [
    ("¿Necesito experiencia previa con ultrasonido?",
     "No. El taller empieza desde lo básico y la mayor parte del tiempo es práctica guiada en grupos de 4."),
    ("¿Cómo y cuándo pago?",
     "Al inscribirte apartas el cupo. Te escribimos por WhatsApp para coordinar el pago por SINPE Móvil o transferencia."),
    ("¿Qué pasa si no puedo asistir?",
     "Avísanos con al menos 7 días de anticipación y te pasamos sin costo a otra sesión con cupo."),
    ("¿Entregan certificado?",
     "Sí, certificado de 8 horas de educación médica continua al completar el taller y la evaluación práctica."),
    ("¿Qué debo llevar?",
     "Solo ropa cómoda y tu celular cargado. Nosotros ponemos equipos, gel, modelos y el material digital."),
    ("¿Tienen descuentos?",
     "Residentes: 20 % con el código RESIDENTE20. Grupos de 3 o más colegas: 10 % con el código GRUPO3."),
]

# Códigos de descuento promocionales (no son secretos: se publican en la página).
# código -> (porcentaje, profesión requerida o None)
CODIGOS = {
    "RESIDENTE20": (20, "residente"),
    "GRUPO3": (10, None),
}


def aplicar_codigo(codigo: str, profesion: str) -> tuple[int, str | None, str | None]:
    """Devuelve (precio final, código normalizado o None, mensaje de error o None)."""
    codigo = (codigo or "").strip().upper()
    if not codigo:
        return PRECIO_OFERTA, None, None
    if codigo not in CODIGOS:
        return PRECIO_OFERTA, None, "Ese código no existe o ya no está vigente."
    pct, requiere = CODIGOS[codigo]
    if requiere and profesion != requiere:
        return PRECIO_OFERTA, None, f"El código {codigo} es solo para {PROFESIONES[requiere].lower()}s."
    precio = round(PRECIO_OFERTA * (100 - pct) / 100)
    return precio, codigo, None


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


ESTADOS = {"nuevo": "Pendiente de pago", "pagado": "Pagado", "cancelado": "Cancelado"}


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
