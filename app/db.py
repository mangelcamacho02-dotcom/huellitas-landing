"""Conexión a la base de datos (Postgres en Railway, SQLite en local)."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from sqlalchemy import (
    Column, Date, DateTime, Integer, MetaData, String, Table, create_engine, func, select, text,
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
)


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


def init_db() -> None:
    metadata.create_all(engine())


def total_inscripciones() -> int:
    with engine().connect() as c:
        return c.execute(select(func.count()).select_from(inscripciones)).scalar_one()


def inscritos_por_sesion() -> dict[date, int]:
    with engine().connect() as c:
        filas = c.execute(
            select(inscripciones.c.sesion, func.count()).group_by(inscripciones.c.sesion)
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


def crear_inscripcion(nombre: str, whatsapp: str, profesion: str, lugar_trabajo: str, sesion: date) -> int:
    """Inserta una inscripción verificando cupo dentro de la misma transacción."""
    with engine().begin() as c:
        if es_postgres():
            # Serializa inscripciones de la misma sesión para no sobrevender cupos.
            c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": sesion.toordinal()})
        ocupados = c.execute(
            select(func.count()).select_from(inscripciones).where(inscripciones.c.sesion == sesion)
        ).scalar_one()
        if ocupados >= config.CUPOS_POR_SESION:
            raise SesionLlena()
        repetido = c.execute(
            select(func.count()).select_from(inscripciones).where(
                inscripciones.c.sesion == sesion,
                inscripciones.c.whatsapp == whatsapp,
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
            )
        )
        return int(res.inserted_primary_key[0])
