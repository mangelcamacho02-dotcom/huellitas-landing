"""Lógica compartida por la landing y el MCP (solo lectura)."""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select

from . import config, db


def inscripciones_abiertas() -> bool:
    return config.hoy() <= config.FECHA_LIMITE


def sesion_disponible(d: date, hoy: date | None = None) -> bool:
    hoy = hoy or config.hoy()
    return d in config.sesiones() and d > hoy and hoy <= config.FECHA_LIMITE


def calendario() -> list[dict]:
    """Cada sesión con inscritos, cupos libres y si se puede elegir."""
    ocupacion = db.inscritos_por_sesion()
    espera = db.espera_por_sesion()
    hoy = config.hoy()
    out = []
    for d in config.sesiones():
        inscritos = min(ocupacion.get(d, 0), config.CUPOS_POR_SESION)
        libres = config.CUPOS_POR_SESION - inscritos
        out.append({
            "fecha": d,
            "fecha_iso": d.isoformat(),
            "dia_semana": config.DIAS_SEMANA[d.weekday()],
            "etiqueta": config.fecha_larga(d),
            "corta": config.fecha_corta(d),
            "inscritos": inscritos,
            "libres": libres,
            "llena": libres == 0,
            "en_espera": espera.get(d, 0),
            "disponible": libres > 0 and sesion_disponible(d, hoy),
        })
    return out


def normalizar_whatsapp(valor: str) -> str | None:
    """Acepta 8888-8888, 88888888, +506 8888 8888, 506-8888-8888. Devuelve 8 dígitos."""
    if not valor:
        return None
    limpio = valor.strip()
    if re.search(r"[^\d\s\-+().]", limpio):
        return None
    digitos = re.sub(r"\D", "", limpio)
    if len(digitos) == 11 and digitos.startswith("506"):
        digitos = digitos[3:]
    if len(digitos) != 8:
        return None
    return digitos


def enmascarar_whatsapp(wa: str) -> str:
    """88123412 -> 8***-**12"""
    if not wa or len(wa) != 8:
        return "****-****"
    return f"{wa[0]}***-**{wa[-2:]}"


def dias_restantes_limite() -> int:
    return max((config.FECHA_LIMITE - config.hoy()).days, 0)


def _activas() -> list[dict]:
    t = db.inscripciones
    with db.engine().connect() as c:
        filas = c.execute(
            select(t.c.profesion, t.c.creado_en, t.c.estado, t.c.codigo, t.c.precio).where(db.ACTIVA)
        ).mappings().all()
    return [dict(f) for f in filas]


def _finanzas(activas: list[dict]) -> dict:
    pagadas = [f for f in activas if f["estado"] == "pagado"]
    return {
        "pagados": len(pagadas),
        "pendientes_de_pago": len(activas) - len(pagadas),
        "ingresos_confirmados": sum(db.precio_de(f) for f in pagadas),
        "ingresos_proyectados": sum(db.precio_de(f) for f in activas),
    }


def estado() -> dict:
    cal = calendario()
    total = len(cal) * config.CUPOS_POR_SESION
    inscritos = sum(d["inscritos"] for d in cal)
    fin = _finanzas(_activas())
    return {
        "institucion": config.NEGOCIO,
        "taller": config.OFERTA,
        "incluye": config.INCLUYE,
        "modalidad": f"Presencial en {config.CIUDAD}. {config.HORARIO}",
        "precio_regular": config.colones(config.PRECIO_ANCLA),
        "precio_preventa": config.colones(config.PRECIO_OFERTA),
        "descuento_pct": round(100 * (1 - config.PRECIO_OFERTA / config.PRECIO_ANCLA)),
        "codigos_descuento": {c: f"{pct} %" + (f" (solo {config.PROFESIONES[req].lower()})" if req else "")
                              for c, (pct, req) in config.CODIGOS.items()},
        "sesiones": [d["fecha_iso"] for d in cal],
        "fecha_limite_inscripcion": config.FECHA_LIMITE.isoformat(),
        "hoy": config.hoy().isoformat(),
        "dias_restantes_hasta_limite": dias_restantes_limite(),
        "inscripciones_abiertas": inscripciones_abiertas(),
        "cupos_por_sesion": config.CUPOS_POR_SESION,
        "cupos_totales": total,
        "inscritos": inscritos,
        "libres": total - inscritos,
        "ocupacion_pct": round(100 * inscritos / total, 1) if total else 0.0,
        "pagados": fin["pagados"],
        "pendientes_de_pago": fin["pendientes_de_pago"],
        "ingresos_confirmados": config.colones(fin["ingresos_confirmados"]),
        "ingresos_proyectados": config.colones(fin["ingresos_proyectados"]),
        "personas_en_lista_de_espera": sum(d["en_espera"] for d in cal),
        "landing_url": config.PUBLIC_URL or None,
    }


def listar(sesion: date | None = None, profesion: str | None = None, estado: str | None = None,
           limite: int = 20) -> list[dict]:
    t = db.inscripciones
    limite = max(1, min(int(limite or 20), 50))
    q = select(t).order_by(t.c.creado_en.desc()).limit(limite)
    if sesion:
        q = q.where(t.c.sesion == sesion)
    if profesion:
        q = q.where(t.c.profesion == profesion)
    if estado:
        q = q.where(t.c.estado == estado)
    with db.engine().connect() as c:
        filas = c.execute(q).mappings().all()
    return [
        {
            "id": f["id"],
            "inscrito_en": f["creado_en"].isoformat() if f["creado_en"] else None,
            "nombre": f["nombre"],
            "whatsapp": enmascarar_whatsapp(f["whatsapp"]),
            "profesion": config.PROFESIONES.get(f["profesion"], f["profesion"]),
            "lugar_trabajo": f["lugar_trabajo"],
            "sesion": db.a_fecha(f["sesion"]).isoformat(),
            "estado": config.ESTADOS.get(f["estado"], f["estado"]),
            "codigo_descuento": f["codigo"],
            "precio": config.colones(db.precio_de(f)),
        }
        for f in filas
    ]


def lista_espera(sesion: date | None = None) -> list[dict]:
    t = db.lista_espera
    q = select(t).order_by(t.c.sesion, t.c.creado_en)
    if sesion:
        q = q.where(t.c.sesion == sesion)
    with db.engine().connect() as c:
        filas = c.execute(q).mappings().all()
    return [
        {"nombre": f["nombre"], "whatsapp": enmascarar_whatsapp(f["whatsapp"]),
         "sesion": db.a_fecha(f["sesion"]).isoformat(),
         "anotado_en": f["creado_en"].isoformat() if f["creado_en"] else None}
        for f in filas
    ]


def resumen() -> dict:
    est = estado()
    cal = calendario()
    activas = _activas()
    fin = _finanzas(activas)

    por_profesion = {nombre: 0 for nombre in config.PROFESIONES.values()}
    codigos = {c: 0 for c in config.CODIGOS}
    hace_7 = config.ahora() - timedelta(days=7)
    ultimos_7 = 0
    for f in activas:
        nombre = config.PROFESIONES.get(f["profesion"], f["profesion"])
        por_profesion[nombre] = por_profesion.get(nombre, 0) + 1
        if f["codigo"]:
            codigos[f["codigo"]] = codigos.get(f["codigo"], 0) + 1
        creado = f["creado_en"]
        if creado is not None:
            if creado.tzinfo is None:  # SQLite devuelve fechas sin zona
                creado = creado.replace(tzinfo=config.TZ)
            if creado >= hace_7:
                ultimos_7 += 1

    mas_llena = max(cal, key=lambda d: (d["inscritos"], d["fecha"]))
    mas_vacia = min(cal, key=lambda d: (d["inscritos"], d["fecha"]))

    return {
        "totales": {
            "inscritos": len(activas),
            "cupos_totales": est["cupos_totales"],
            "libres": est["libres"],
            "ocupacion_pct": est["ocupacion_pct"],
            "dias_restantes_hasta_limite": est["dias_restantes_hasta_limite"],
        },
        "pagos": {
            "pagados": fin["pagados"],
            "pendientes_de_pago": fin["pendientes_de_pago"],
            "ingresos_confirmados": config.colones(fin["ingresos_confirmados"]),
            "ingresos_proyectados": config.colones(fin["ingresos_proyectados"]),
        },
        "inscritos_por_sesion": [
            {"sesion": d["fecha_iso"], "dia": d["etiqueta"], "inscritos": d["inscritos"],
             "libres": d["libres"], "en_lista_de_espera": d["en_espera"]}
            for d in cal
        ],
        "inscritos_por_profesion": por_profesion,
        "uso_codigos_descuento": codigos,
        "sesion_mas_llena": {"sesion": mas_llena["fecha_iso"], "dia": mas_llena["etiqueta"], "inscritos": mas_llena["inscritos"]},
        "sesion_mas_vacia": {"sesion": mas_vacia["fecha_iso"], "dia": mas_vacia["etiqueta"], "inscritos": mas_vacia["inscritos"]},
        "inscritos_ultimos_7_dias": ultimos_7,
        "sugerencias": sugerencias(cal, por_profesion, fin),
    }


def sugerencias(cal: list[dict], por_profesion: dict[str, int], fin: dict | None = None) -> list[str]:
    abiertas = [d for d in cal if d["disponible"]] or [d for d in cal if not d["llena"]]
    out: list[str] = []
    if not abiertas:
        return ["Todas las sesiones están llenas: abre una sesión adicional para la lista de espera."]

    vacias = sorted(abiertas, key=lambda d: (d["inscritos"], d["fecha"]))[:2]
    out.append(
        "Promociona " + " y ".join(d["etiqueta"] for d in vacias)
        + ": son las sesiones con más cupos libres ("
        + ", ".join(str(d["libres"]) for d in vacias) + " disponibles)."
    )

    con_espera = [d for d in cal if d["llena"] and d["en_espera"]]
    if con_espera:
        d = con_espera[0]
        out.append(
            f"La sesión del {d['etiqueta']} está llena y tiene {d['en_espera']} personas en lista de espera: "
            "ofréceles las sesiones con cupo o abre una sesión extra."
        )
    else:
        casi_llenas = [d for d in abiertas if 0 < d["libres"] <= 3]
        if casi_llenas:
            out.append("Usa urgencia real con " + ", ".join(d["etiqueta"] for d in casi_llenas)
                       + ": quedan muy pocos cupos.")

    if fin and fin["pendientes_de_pago"]:
        out.append(f"Hay {fin['pendientes_de_pago']} inscritos pendientes de pago: envíales un recordatorio por WhatsApp.")
    elif por_profesion:
        menor = min(por_profesion, key=por_profesion.get)
        out.append(f"Hay pocos inscritos de {menor.lower()} ({por_profesion[menor]}): "
                   "un post dirigido a ese público puede abrir un segmento nuevo.")
    return out[:3]
