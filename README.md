# Sonda Académica — Landing + MCP + Zernio 🩺

Proyecto académico: landing de captación para el **Taller POCUS: Ultrasonido en el Punto de Atención** de **Sonda Académica** (institución ficticia de educación médica continua en San José, Costa Rica). Precio regular ₡180.000 → **preventa ₡120.000**, **12 cupos por sesión**, 6 sesiones los sábados de enero y febrero de 2027, preventa hasta el 31 de diciembre de 2026. Incluye un **servidor MCP** que expone los datos de la campaña a Claude para analizarlos y preparar publicaciones que luego se programan con **Zernio**.

> Institución y datos ficticios — proyecto académico.

**Landing:** https://huellitas-landing-production-8ef4023e.up.railway.app *(el dominio conserva el nombre del primer prototipo)*

## Flujo

**Landing capta inscripciones → MCP las expone → Claude analiza y escribe → Zernio publica → más tráfico a la landing.**

```
Landing (FastAPI + HTML)  ──guarda inscripciones──▶  Postgres (Railway)
                                                         ▲
Servidor MCP (FastMCP, en /mcp-<secreto>) ───────────────┘  lee los datos (solo lectura)
        ▲
Claude (conector personalizado)  +  Zernio (segundo conector) ──▶ publica en red de prueba
```

## Qué incluye

- **Landing** (una sola oferta): precio regular tachado y precio de preventa, qué incluye, cuenta regresiva al cierre de la preventa, selector de sesiones con **cupos reales** desde la base de datos (sesiones llenas = "Agotado"), formulario (nombre, WhatsApp, profesión, lugar de trabajo, sesión) con validación en servidor (WhatsApp CR de 8 dígitos con o sin +506, sesión llena, fecha límite, duplicados) y honeypot anti‑spam.
- **Base de datos:** Postgres en Railway (`DATABASE_URL`); SQLite (`leads.db`) en local si no hay `DATABASE_URL`. Tabla `inscripciones`.
- **Inscripciones ficticias automáticas:** al arrancar, si la tabla está vacía, se cargan 31 inscripciones ficticias repartidas de forma desigual. `scripts/seed.py` hace lo mismo a mano y es idempotente.
- **MCP** (FastMCP, HTTP streamable) montado en la misma app.
- `GET /health` → `{"ok": true}`.

## Herramientas MCP (todas de solo lectura)

| Herramienta | Qué devuelve |
|---|---|
| `estado_campana` | Taller, qué incluye, precios, sesiones, días restantes a la fecha límite, cupos totales, inscritos, libres y % de ocupación |
| `cupos_por_sesion` | Cada sesión: fecha, inscritos, libres y si está disponible. Parámetro opcional `solo_con_cupo` |
| `listar_inscritos` | Inscritos con filtros `sesion` (AAAA‑MM‑DD), `profesion`, `limite` (máx. 50). WhatsApp enmascarado (`8***-**12`) |
| `resumen_campana` | Totales, ingresos estimados, inscritos por sesión y por profesión, sesión más llena y más vacía, inscritos de los últimos 7 días y sugerencias de qué promocionar |

URL del conector: `https://huellitas-landing-production-8ef4023e.up.railway.app/mcp-<MCP_PATH_SECRET>` (con o sin barra final). Sin `MCP_PATH_SECRET`, queda en `/mcp`.

## Variables de entorno (sin valores en el repo)

| Variable | Para qué |
|---|---|
| `DATABASE_URL` | Conexión a Postgres. En Railway: `${{Postgres.DATABASE_URL}}`. Vacía = SQLite local |
| `MCP_PATH_SECRET` | Cadena aleatoria larga; el MCP queda en `/mcp-<secreto>/` |
| `AUTO_SEED` | `true` por defecto: carga inscripciones ficticias si la tabla está vacía |
| `PUBLIC_URL` | Opcional: URL pública de la landing (el MCP la devuelve para los posts) |
| `PORT` | La define Railway sola |

Ver `.env.example`.

## Correr en local

Requiere Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app                    # http://localhost:8000  ·  MCP en http://localhost:8000/mcp/
```

Pruebas:

```bash
pip install pytest httpx
python -m pytest -q
```

## Despliegue en Railway

1. New Project → Deploy from GitHub repo → este repo.
2. Agregar un servicio **Postgres**.
3. En el servicio web, variables: `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `MCP_PATH_SECRET=<cadena aleatoria>`, `PUBLIC_URL=https://<dominio>`.
4. Comando de arranque: `python -m app` (ya está en `railway.json` y `Procfile`). Healthcheck: `/health`.
5. Settings → Networking → **Generate Domain**.

No hace falta correr el seed: la app lo hace sola al primer arranque.

## Estructura

```
app/
  main.py         FastAPI: landing, /inscribirme, /gracias, /health y monta el MCP
  mcp_server.py   Herramientas FastMCP (solo lectura)
  campana.py      Lógica de cupos por sesión, validación y reportes
  db.py           Conexión Postgres/SQLite y tabla inscripciones
  seed_data.py    Inscripciones ficticias + carga automática
  config.py       Datos del taller y variables de entorno
  templates/      index.html, gracias.html, base.html
  static/         styles.css
scripts/seed.py   Carga manual de inscripciones ficticias (opcional)
tests/            Pruebas con pytest
```
