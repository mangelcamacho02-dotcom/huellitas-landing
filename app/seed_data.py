"""Inscripciones ficticias para demostrar el taller. Todos los datos son inventados."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from . import config, db

E9, E16, E23, E30, F6 = (date(2027, 1, 9), date(2027, 1, 16), date(2027, 1, 23),
                         date(2027, 1, 30), date(2027, 2, 6))

# (nombre, whatsapp, profesión, lugar de trabajo, sesión, hace cuántos días se inscribió)
INSCRIPCIONES_FICTICIAS = [
    # Sábado 9 de enero: lleno
    ("María Fernanda Solís", "88123401", "medico_general", "Servicio de emergencias, hospital público", E9, 1),
    ("José Pablo Araya", "87234512", "especialista", "Medicina interna, clínica privada", E9, 2),
    ("Daniela Vargas", "60345623", "residente", "Residencia de medicina de emergencias", E9, 2),
    ("Andrés Mora", "71456734", "medico_general", "Área de salud (EBAIS)", E9, 3),
    ("Sofía Jiménez", "83567845", "enfermeria", "Unidad de cuidados intensivos", E9, 4),
    ("Luis Diego Rojas", "62678956", "medico_general", "Consulta privada", E9, 5),
    ("Valeria Chaves", "89789067", "residente", "Residencia de medicina interna", E9, 6),
    ("Esteban Quesada", "70890178", "especialista", "Anestesiología, hospital regional", E9, 8),
    ("Natalia Brenes", "85901289", "medico_general", "Servicio de emergencias, hospital público", E9, 9),
    ("Carlos Alvarado", "86012390", "medico_general", "Medicina de empresa", E9, 11),
    ("Gabriela Ureña", "61123401", "enfermeria", "Servicio de emergencias, clínica privada", E9, 14),
    ("Héctor Campos", "72345612", "especialista", "Cardiología, clínica privada", E9, 16),
    # Sábado 16 de enero: bastante lleno
    ("Fabián Castro", "72234512", "medico_general", "Área de salud (EBAIS)", E16, 1),
    ("Paola Méndez", "84345623", "residente", "Residencia de medicina familiar", E16, 2),
    ("Ricardo Salas", "63456734", "especialista", "Medicina familiar, consulta privada", E16, 3),
    ("Adriana Calderón", "88567845", "medico_general", "Servicio de emergencias, hospital regional", E16, 4),
    ("Mauricio Porras", "73678956", "medico_general", "Atención prehospitalaria", E16, 6),
    ("Karla Segura", "87789067", "enfermeria", "Sala de operaciones", E16, 7),
    ("Jorge Hidalgo", "64890178", "residente", "Residencia de cirugía general", E16, 9),
    ("Melissa Ramírez", "85901290", "medico_general", "Consulta privada", E16, 12),
    ("Ana Lucía Cordero", "70012301", "especialista", "Geriatría, hospital público", E16, 15),
    ("Diego Monge", "83123412", "medico_general", "Medicina de empresa", E16, 18),
    # Sábado 23 de enero: a medias
    ("Silvia Arias", "62234523", "medico_general", "Área de salud (EBAIS)", E23, 2),
    ("Rodrigo Fallas", "89345634", "residente", "Residencia de medicina de emergencias", E23, 5),
    ("Tatiana Navarro", "71456745", "enfermeria", "Unidad de cuidados intensivos", E23, 6),
    ("Óscar Villalobos", "86567856", "medico_general", "Consulta privada", E23, 10),
    ("Laura Esquivel", "60678967", "especialista", "Medicina interna, hospital regional", E23, 13),
    # Sábado 30 de enero y 6 de febrero: casi vacíos
    ("Pablo Zúñiga", "72789078", "medico_general", "Atención prehospitalaria", E30, 1),
    ("Carolina Montero", "84890189", "medico_general", "Área de salud (EBAIS)", E30, 4),
    ("Javier Sandí", "63901290", "residente", "Residencia de pediatría", E30, 8),
    ("Mónica Rivera", "88012301", "medico_general", "Consulta privada", F6, 3),
]


GRUPO_EBAIS = {"Fabián Castro", "Adriana Calderón", "Mauricio Porras"}  # inscritos juntos con GRUPO3

ESPERA_FICTICIA = [
    ("Roberto Elizondo", "88234567", E9, 2),
    ("Priscila Mena", "61345678", E9, 1),
    ("Felipe Badilla", "72456789", E9, 0),
]


def _extras(nombre: str, profesion: str, hace: int) -> dict:
    """Estado de pago y código de descuento de cada inscripción ficticia."""
    if profesion == "residente":
        precio, codigo, _ = config.aplicar_codigo("RESIDENTE20", profesion)
    elif nombre in GRUPO_EBAIS:
        precio, codigo, _ = config.aplicar_codigo("GRUPO3", profesion)
    else:
        precio, codigo = config.PRECIO_OFERTA, None
    return {"estado": "pagado" if hace >= 6 else "nuevo", "codigo": codigo, "precio": precio}


def sembrar() -> int:
    """Inserta las inscripciones ficticias que falten. Idempotente: no duplica."""
    db.init_db()
    ahora = config.ahora()
    t = db.inscripciones
    insertados = 0
    with db.engine().begin() as c:
        existentes = {(w, db.a_fecha(s)) for w, s in c.execute(select(t.c.whatsapp, t.c.sesion)).all()}
        for i, (nombre, wa, profesion, lugar, sesion, hace) in enumerate(INSCRIPCIONES_FICTICIAS):
            if (wa, sesion) in existentes:
                continue
            c.execute(
                t.insert().values(
                    creado_en=ahora - timedelta(days=hace, hours=(i * 3) % 9, minutes=(i * 17) % 60),
                    nombre=nombre,
                    whatsapp=wa,
                    profesion=profesion,
                    lugar_trabajo=lugar,
                    sesion=sesion,
                    **_extras(nombre, profesion, hace),
                )
            )
            insertados += 1
    return insertados


def completar_datos() -> int:
    """Completa precio/código/estado en filas creadas antes de existir esas columnas. Idempotente."""
    t = db.inscripciones
    semillas = {wa: (nombre, prof, hace) for nombre, wa, prof, _l, _s, hace in INSCRIPCIONES_FICTICIAS}
    cambios = 0
    with db.engine().begin() as c:
        for fila in c.execute(select(t.c.id, t.c.whatsapp, t.c.estado).where(t.c.precio.is_(None))).mappings().all():
            if fila["whatsapp"] in semillas and fila["estado"] == "nuevo":
                valores = _extras(*semillas[fila["whatsapp"]])
            else:
                valores = {"precio": config.PRECIO_OFERTA}
            c.execute(t.update().where(t.c.id == fila["id"]).values(**valores))
            cambios += 1
    return cambios


def sembrar_espera_si_vacia() -> int:
    t = db.lista_espera
    with db.engine().begin() as c:
        if c.execute(select(t.c.id).limit(1)).first():
            return 0
        ahora = config.ahora()
        for nombre, wa, sesion, hace in ESPERA_FICTICIA:
            c.execute(t.insert().values(creado_en=ahora - timedelta(days=hace, hours=2),
                                        nombre=nombre, whatsapp=wa, sesion=sesion))
    return len(ESPERA_FICTICIA)


def sembrar_si_vacia() -> int:
    """Carga las inscripciones ficticias solo si la tabla está vacía."""
    db.init_db()
    if db.total_inscripciones() > 0:
        return 0
    return sembrar()
