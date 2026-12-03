"""Conexión a la base de datos (Postgres en Railway, SQLite en local)."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import logging

from sqlalchemy import (
    Column, Date, DateTime, Integer, MetaData, String, Table, create_engine, func, inspect, select, text,
)
from sqlalchemy.engine import Engine

from . import config

metadata = MetaData()

inscripciones = Table(
    "inscripciones",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("creado_en", DateTime(timezone=True), nullable=False),
    Column("nombre", String(80), nullable=False),
    Column("whatsapp", String(8), nullable=False),
    Column("profesion", String(20), nullable=False),
    Column("lugar_trabajo", String(80), nullable=False),
    Column("sesion", Date, nullable=False, index=True),
    Column("estado", String(20), nullable=False, server_default="nuevo"),
    Column("codigo", String(20), nullable=True),
    Column("precio", Integer, nullable=True),  # precio final cobrado (con descuento si aplica)
)

lista_espera = Table(
    "lista_espera",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("creado_en", DateTime(timezone=True), nullable=False),
    Column("nombre", String(80), nullable=False),
    Column("whatsapp", String(8), nullable=False),
    Column("sesion", Date, nullable=False, index=True),
)

log = logging.getLogger("sonda")

# Inscripciones que ocupan cupo (las canceladas liberan su lugar).
ACTIVA = inscripciones.c.estado != "cancelado"


def _url() -> str:
    url = config.DATABASE_URL
    if not url:
        ruta = Path(__file__).resolve().parent.parent / "leads.db"
        return f"sqlite:///{ruta}"
    # Railway entrega postgresql:// (o postgres://); usamos el driver psycopg 3.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


_engine: Engine | None = None


def engine() -> Engine:
    global _engine
    if _engine is None:
        url = _url()
        kwargs = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(url, **kwargs)
    return _engine


def es_postgres() -> bool:
    return engine().dialect.name == "postgresql"


def init_db() -> list[str]:
    """Crea tablas y agrega columnas nuevas a tablas existentes. Devuelve columnas agregadas."""
    metadata.create_all(engine())
    existentes = {c["name"] for c in inspect(engine()).get_columns("inscripciones")}
    agregadas = []
    with engine().begin() as c:
        for nombre, tipo in (("codigo", "VARCHAR(20)"), ("precio", "INTEGER")):
            if nombre not in existentes:
                c.execute(text(f"ALTER TABLE inscripciones ADD COLUMN {nombre} {tipo}"))
                agregadas.append(nombre)
    if agregadas:
        log.warning("Migración: columnas agregadas a inscripciones: %s", ", ".join(agregadas))
    return agregadas


def precio_de(fila) -> int:
    return fila["precio"] if fila.get("precio") is not None else config.PRECIO_OFERTA


def total_inscripciones() -> int:
    with engine().connect() as c:
        return c.execute(select(func.count()).select_from(inscripciones)).scalar_one()


def inscritos_por_sesion() -> dict[date, int]:
    with engine().connect() as c:
        filas = c.execute(
            select(inscripciones.c.sesion, func.count()).where(ACTIVA).group_by(inscripciones.c.sesion)
        ).all()
    return {a_fecha(d): n for d, n in filas}


def a_fecha(valor) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor))


class SesionLlena(Exception):
    pass


class Duplicado(Exception):
    pass


def crear_inscripcion(nombre: str, whatsapp: str, profesion: str, lugar_trabajo: str, sesion: date,
                      codigo: str | None = None, precio: int | None = None) -> int:
    """Inserta una inscripción verificando cupo dentro de la misma transacción."""
    with engine().begin() as c:
        if es_postgres():
            # Serializa inscripciones de la misma sesión para no sobrevender cupos.
            c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": sesion.toordinal()})
        ocupados = c.execute(
            select(func.count()).select_from(inscripciones).where(inscripciones.c.sesion == sesion, ACTIVA)
        ).scalar_one()
        if ocupados >= config.CUPOS_POR_SESION:
            raise SesionLlena()
        repetido = c.execute(
            select(func.count()).select_from(inscripciones).where(
                inscripciones.c.sesion == sesion,
                inscripciones.c.whatsapp == whatsapp,
                ACTIVA,
            )
        ).scalar_one()
        if repetido:
            raise Duplicado()
        res = c.execute(
            inscripciones.insert().values(
                creado_en=config.ahora(),
                nombre=nombre,
                whatsapp=whatsapp,
                profesion=profesion,
                lugar_trabajo=lugar_trabajo,
                sesion=sesion,
                estado="nuevo",
                codigo=codigo,
                precio=precio if precio is not None else config.PRECIO_OFERTA,
            )
        )
        return int(res.inserted_primary_key[0])


def cambiar_estado(inscripcion_id: int, estado: str) -> bool:
    """Solo para el panel del organizador (el MCP nunca escribe)."""
    if estado not in config.ESTADOS:
        raise ValueError("estado inválido")
    with engine().begin() as c:
        fila = c.execute(select(inscripciones).where(inscripciones.c.id == inscripcion_id)).mappings().first()
        if not fila:
            return False
        if fila["estado"] == "cancelado" and estado != "cancelado":
            # Reactivar solo si todavía hay cupo en esa sesión.
            if es_postgres():
                c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": a_fecha(fila["sesion"]).toordinal()})
            ocupados = c.execute(
                select(func.count()).select_from(inscripciones).where(
                    inscripciones.c.sesion == fila["sesion"], ACTIVA)
            ).scalar_one()
            if ocupados >= config.CUPOS_POR_SESION:
                raise SesionLlena()
        c.execute(inscripciones.update().where(inscripciones.c.id == inscripcion_id).values(estado=estado))
    return True


def agregar_espera(nombre: str, whatsapp: str, sesion: date) -> bool:
    """Agrega a la lista de espera. Devuelve False si ya estaba anotado para esa sesión."""
    with engine().begin() as c:
        ya = c.execute(
            select(func.count()).select_from(lista_espera).where(
                lista_espera.c.sesion == sesion, lista_espera.c.whatsapp == whatsapp)
        ).scalar_one()
        if ya:
            return False
        c.execute(lista_espera.insert().values(
            creado_en=config.ahora(), nombre=nombre, whatsapp=whatsapp, sesion=sesion))
    return True


def espera_por_sesion() -> dict[date, int]:
    with engine().connect() as c:
        filas = c.execute(
            select(lista_espera.c.sesion, func.count()).group_by(lista_espera.c.sesion)
        ).all()
    return {a_fecha(d): n for d, n in filas}
