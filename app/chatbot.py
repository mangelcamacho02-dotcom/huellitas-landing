"""Chatbot de la landing: responde dudas de visitantes sobre el Taller POCUS.

- Con ANTHROPIC_API_KEY: usa Claude (Messages API) con una herramienta de solo lectura que
  consulta los cupos en vivo. Nunca ve datos personales de inscritos.
- Sin clave (o si la API falla): responde un asistente automático por palabras clave con los
  mismos datos en vivo, para que el chat nunca quede mudo.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import unicodedata
from collections import defaultdict, deque

from . import campana, config

log = logging.getLogger("sonda.chat")

API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
MODELO = os.getenv("CHAT_MODEL", "claude-opus-5-5").strip() or "claude-opus-5-5"
MAX_MENSAJES = 12          # últimos turnos que se envían al modelo
MAX_CARACTERES = 600       # por mensaje del visitante
LIMITE_POR_IP = 20         # mensajes por ventana
VENTANA_SEG = 600          # 10 minutos
MAX_VUELTAS_HERRAMIENTA = 4


def ia_activa() -> bool:
    return bool(API_KEY)


# --------------------------------------------------------------------------
# Límite de uso por IP (protege el costo de la API)
# --------------------------------------------------------------------------
_uso: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def permitir(ip: str) -> bool:
    ahora = time.monotonic()
    with _lock:
        cola = _uso[ip]
        while cola and ahora - cola[0] > VENTANA_SEG:
            cola.popleft()
        if len(cola) >= LIMITE_POR_IP:
            return False
        cola.append(ahora)
        return True


# --------------------------------------------------------------------------
# Datos que el bot puede usar
# --------------------------------------------------------------------------
def disponibilidad() -> dict:
    """Cupos en vivo por sesión (agregados, sin datos personales)."""
    est = campana.estado()
    return {
        "hoy": est["hoy"],
        "inscripciones_abiertas": est["inscripciones_abiertas"],
        "fecha_limite_preventa": est["fecha_limite_inscripcion"],
        "dias_restantes": est["dias_restantes_hasta_limite"],
        "cupos_libres_totales": est["libres"],
        "sesiones": [
            {
                "fecha": d["etiqueta"],
                "cupos_libres": d["libres"],
                "agotada": d["llena"],
                "se_puede_elegir": d["disponible"],
                "personas_en_lista_de_espera": d["en_espera"],
            }
            for d in campana.calendario()
        ],
    }


def _info_estatica() -> str:
    c = config
    programa = "\n".join(f"- {h}: {t}" for h, t in c.PROGRAMA)
    instructores = "\n".join(f"- {n} ({a}): {b}" for n, a, b in c.INSTRUCTORES)
    preguntas = "\n".join(f"- {p} {r}" for p, r in c.PREGUNTAS)
    incluye = "\n".join(f"- {i}" for i in c.INCLUYE)
    codigos = "\n".join(
        f"- {cod}: {pct} % de descuento" + (f" (solo {c.PROFESIONES[req].lower()})" if req else "")
        for cod, (pct, req) in c.CODIGOS.items()
    )
    sesiones = ", ".join(c.fecha_larga(d) for d in c.SESIONES)
    return f"""Institución: {c.NEGOCIO} ({c.NEGOCIO_DESCRIPCION}, {c.CIUDAD}). Es ficticia: proyecto académico.
Oferta: {c.OFERTA}.
Modalidad: presencial. {c.HORARIO}. Lugar: {c.LUGAR}.
Precio regular: {c.colones(c.PRECIO_ANCLA)}. Precio de preventa: {c.colones(c.PRECIO_OFERTA)}.
Preventa e inscripciones abiertas hasta el {c.fecha_larga(c.FECHA_LIMITE)}.
Sesiones: {sesiones}. Cupo: {c.CUPOS_POR_SESION} personas por sesión.
Público: médicos generales, médicos especialistas, residentes y personal de enfermería.

Incluye:
{incluye}

Códigos de descuento (se escriben en el formulario):
{codigos}

Programa del día:
{programa}

Instructores:
{instructores}

Preguntas frecuentes:
{preguntas}

Cómo inscribirse: en el formulario de esta misma página (sección "Reserva tu cupo"): nombre, WhatsApp,
profesión, lugar de trabajo, sesión y código opcional. Se paga después, al confirmar por WhatsApp.
Si una sesión está agotada, hay una lista de espera en la página."""


SYSTEM = f"""Eres el asistente virtual de la landing del Taller POCUS de Sonda Académica.
Hablas con profesionales de salud de Costa Rica que visitan la página. Responde en español, con tono
cálido y profesional, de tú, en 1 a 4 oraciones (máximo unas 80 palabras), en texto plano sin markdown.

Reglas:
- Usa solo la información de abajo y la herramienta consultar_cupos. Si algo no está ahí, dilo y
  sugiere escribir por WhatsApp después de inscribirse. No inventes datos.
- Para cualquier pregunta sobre cupos, disponibilidad, fechas llenas o lista de espera, llama primero
  a consultar_cupos: los cupos cambian en tiempo real.
- No puedes inscribir a nadie ni tomar datos personales: indica el formulario "Reserva tu cupo" de esta
  página. No pidas teléfonos, correos ni nombres.
- No des consejos médicos ni diagnósticos; tu tema es el taller.
- Si te preguntan algo ajeno al taller, responde en una frase que solo ayudas con el taller.
- Cuando ayude, cierra invitando a reservar en el formulario.

Información del taller:
{_info_estatica()}"""

HERRAMIENTAS = [
    {
        "name": "consultar_cupos",
        "description": (
            "Devuelve en tiempo real los cupos libres de cada sesión del Taller POCUS, cuáles están "
            "agotadas, cuántas personas hay en lista de espera y si las inscripciones siguen abiertas. "
            "Úsala siempre que pregunten por disponibilidad, fechas o cupos."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    }
]


def _ejecutar_herramienta(nombre: str) -> str:
    if nombre == "consultar_cupos":
        return json.dumps(disponibilidad(), ensure_ascii=False)
    raise ValueError(f"herramienta desconocida: {nombre}")


# --------------------------------------------------------------------------
# Claude
# --------------------------------------------------------------------------
_cliente = None


def _client():
    global _cliente
    if _cliente is None:
        import anthropic
        _cliente = anthropic.Anthropic(api_key=API_KEY, timeout=40.0, max_retries=1)
    return _cliente


def responder_con_claude(historial: list[dict], cliente=None) -> str:
    """historial: [{"role": "user"|"assistant", "content": str}, ...] terminando en user."""
    cliente = cliente or _client()
    mensajes: list = list(historial)
    for _ in range(MAX_VUELTAS_HERRAMIENTA):
        resp = cliente.beta.messages.create(
            model=MODELO,
            max_tokens=16000,
            system=SYSTEM,
            tools=HERRAMIENTAS,
            messages=mensajes,
            output_config={"effort": "low"},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            return "Prefiero no responder eso. ¿Te ayudo con cupos, precio o el programa del taller?"
        if resp.stop_reason == "tool_use":
            mensajes.append({"role": "assistant", "content": resp.content})
            resultados = []
            for bloque in resp.content:
                if bloque.type != "tool_use":
                    continue
                try:
                    resultados.append({"type": "tool_result", "tool_use_id": bloque.id,
                                       "content": _ejecutar_herramienta(bloque.name)})
                except Exception as e:  # noqa: BLE001 - se informa al modelo como error de herramienta
                    resultados.append({"type": "tool_result", "tool_use_id": bloque.id,
                                       "content": f"Error: {e}", "is_error": True})
            mensajes.append({"role": "user", "content": resultados})
            continue
        if resp.stop_reason == "pause_turn":
            mensajes.append({"role": "assistant", "content": resp.content})
            continue
        texto = " ".join(b.text for b in resp.content if b.type == "text").strip()
        if texto:
            return texto
        break
    raise RuntimeError("Claude no devolvió texto")


# --------------------------------------------------------------------------
# Asistente automático (sin IA)
# --------------------------------------------------------------------------
def _norm(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


def _tiene(t: str, *palabras: str) -> bool:
    return any(p in t for p in palabras)


def responder_local(pregunta: str) -> str:
    c = config
    t = _norm(pregunta)

    if _tiene(t, "cupo", "disponib", "quedan", "lleno", "llena", "agotad", "fecha", "sesion", "sabado", "espera", "cuando"):
        if not campana.inscripciones_abiertas():
            return "Las inscripciones de preventa ya cerraron. ¡Gracias por tu interés!"
        partes = []
        for s in campana.calendario():
            fecha = f"sáb {config.fecha_corta(s['fecha'])}"
            if s["llena"]:
                partes.append(f"{fecha}: agotada" + (f" ({s['en_espera']} en lista de espera)" if s["en_espera"] else ""))
            elif s["disponible"]:
                partes.append(f"{fecha}: {s['libres']} cupos")
        return ("Así están los cupos ahora mismo: " + "; ".join(partes) +
                ". Puedes reservar en el formulario de esta página.")
    if _tiene(t, "descuento", "codigo", "residente", "grupo", "promo"):
        return ("Hay dos códigos: RESIDENTE20 da 20 % a residentes (pagan ₡96.000) y GRUPO3 da 10 % "
                "si vienen 3 o más colegas (₡108.000). Se escriben en el formulario.")
    if _tiene(t, "precio", "costo", "cuanto", "vale", "colones", "pagar cuanto"):
        return (f"El precio de preventa es {c.colones(c.PRECIO_OFERTA)} (el regular es {c.colones(c.PRECIO_ANCLA)}). "
                f"Aplica hasta el {c.fecha_larga(c.FECHA_LIMITE)} y se paga al confirmar por WhatsApp.")
    if _tiene(t, "pago", "pagar", "sinpe", "transferencia", "tarjeta"):
        return dict(c.PREGUNTAS)["¿Cómo y cuándo pago?"]
    if _tiene(t, "programa", "temario", "horario", "hora", "contenido", "temas", "efast", "e-fast", "pulmonar", "cardiac", "vascular"):
        return ("Es un sábado de 8:00 a. m. a 5:00 p. m.: principios del ultrasonido, e-FAST, pulmonar, "
                "cardiaco básico, vascular (TVP y accesos guiados) y casos integrados con evaluación práctica.")
    if _tiene(t, "incluye", "certificado", "trae", "material", "refrigerio"):
        return "Incluye: " + "; ".join(i.lower() for i in c.INCLUYE) + "."
    if _tiene(t, "instructor", "profesor", "quien ensena", "quien da", "docente"):
        return "Lo imparten " + ", ".join(f"{n} ({a.lower()})" for n, a, _ in c.INSTRUCTORES) + ", con 1 instructor por cada 4 participantes."
    if _tiene(t, "donde", "lugar", "ubicacion", "direccion", "presencial", "virtual"):
        return f"Es presencial en {c.LUGAR}."
    if _tiene(t, "experiencia", "principiante", "nunca", "basico", "nivel"):
        return dict(c.PREGUNTAS)["¿Necesito experiencia previa con ultrasonido?"]
    if _tiene(t, "cancel", "no puedo", "cambiar", "cambio"):
        return dict(c.PREGUNTAS)["¿Qué pasa si no puedo asistir?"]
    if _tiene(t, "llevar", "traer", "ropa"):
        return dict(c.PREGUNTAS)["¿Qué debo llevar?"]
    if _tiene(t, "inscrib", "reserv", "apunt", "matricul", "registr"):
        return ("Baja al formulario \"Reserva tu cupo\": pones tu nombre, WhatsApp, profesión, lugar de trabajo "
                "y la sesión. Apartas el cupo hoy y pagas al confirmar por WhatsApp.")
    if _tiene(t, "hola", "buenas", "buenos", "hey", "saludos"):
        return "¡Hola! Soy el asistente del Taller POCUS. Pregúntame por cupos, precio, descuentos, programa o cómo pagar."
    if _tiene(t, "gracias"):
        return "¡Con gusto! Si quieres apartar tu cupo, el formulario está en esta misma página."
    return ("Puedo ayudarte con cupos disponibles, precio, códigos de descuento, programa, instructores, "
            "pago o cómo inscribirte. ¿Qué te gustaría saber?")


# --------------------------------------------------------------------------
# Punto de entrada
# --------------------------------------------------------------------------
def responder(historial: list[dict]) -> tuple[str, str]:
    """Devuelve (respuesta, fuente) con fuente 'ia' o 'automatico'."""
    if ia_activa():
        try:
            return responder_con_claude(historial), "ia"
        except Exception:  # noqa: BLE001 - cualquier fallo cae al asistente automático
            log.exception("Fallo al llamar a Claude; se usa el asistente automático")
    return responder_local(historial[-1]["content"]), "automatico"
