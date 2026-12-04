# Sonda Académica — Landing + MCP + Zernio 🩺

Proyecto académico: landing de captación para el **Taller POCUS: Ultrasonido en el Punto de Atención** de **Sonda Académica** (institución ficticia de educación médica continua en San José, Costa Rica). Precio regular ₡180.000 → **preventa ₡120.000**, **12 cupos por sesión**, 6 sesiones los sábados de enero y febrero de 2027, preventa hasta el 31 de diciembre de 2026. Incluye un **servidor MCP** que expone los datos de la campaña a Claude para analizarlos y preparar publicaciones que luego se programan con **Zernio**.

> Institución y datos ficticios — proyecto académico.

**Landing:** https://taller-pocus-sonda.up.railway.app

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

**Landing** (una sola oferta):
- Precio regular tachado y precio de preventa, qué incluye, **programa del día**, **instructores** y **preguntas frecuentes**.
- Cuenta regresiva al cierre de la preventa (31/12/2026).
- Selector de sesiones con **cupos reales** desde la base de datos (sesiones llenas = "Agotado").
- Formulario (nombre, WhatsApp, profesión, lugar de trabajo, sesión, **código de descuento**) con validación en servidor: WhatsApp CR de 8 dígitos con o sin +506, sesión llena, fecha límite, duplicados y código válido para esa profesión. El precio final se actualiza en vivo.
- **Lista de espera** para sesiones agotadas.
- Honeypot anti‑spam en los dos formularios.
- Página de confirmación con total a pagar, **botón de WhatsApp** con el mensaje ya escrito y **"Agregar a mi calendario"** (archivo .ics con recordatorio).
- Vista previa al compartir el link (Open Graph con imagen).

**Chatbot** (burbuja abajo a la derecha):
- Responde dudas de visitantes (cupos, precio, descuentos, programa, pago, inscripción) en español.
- Con `ANTHROPIC_API_KEY`: usa Claude (`claude-opus-5-5`, esfuerzo bajo) con una herramienta de solo lectura, `consultar_cupos`, que lee los cupos en vivo. No ve datos personales de inscritos.
- Sin clave, o si la API falla: responde un asistente automático por palabras clave con los mismos datos en vivo.
- Límite de 20 mensajes cada 10 minutos por IP y 600 caracteres por pregunta.

**Panel del organizador** (`/admin`, usuario `admin`, contraseña en `ADMIN_PASSWORD`):
- Indicadores: inscritos, pagados, pendientes, ingresos confirmados y proyectados, lista de espera.
- Barras de ocupación por sesión, tabla de inscritos con filtros, marcar **pagado / pendiente / cancelado** (cancelar libera el cupo), lista de espera y **exportar CSV**.
- Protegido con contraseña y contra CSRF. Es la única parte que modifica datos.

**Datos:** Postgres en Railway (`DATABASE_URL`); SQLite (`leads.db`) en local. Tablas `inscripciones` y `lista_espera`, con migración automática de columnas nuevas. Si la tabla está vacía, se cargan inscripciones ficticias al arrancar (`scripts/seed.py` hace lo mismo a mano, idempotente).

**Códigos de descuento:** `RESIDENTE20` (20 %, solo residentes) y `GRUPO3` (10 %).

`GET /health` → `{"ok": true}`.

## Herramientas MCP (todas de solo lectura)

| Herramienta | Qué devuelve |
|---|---|
| `estado_campana` | Taller, precios, códigos, sesiones, días a la fecha límite, cupos, inscritos, % de ocupación, pagos, ingresos y lista de espera |
| `cupos_por_sesion` | Cada sesión: inscritos, libres, personas en espera y si está disponible. Parámetro opcional `solo_con_cupo` |
| `listar_inscritos` | Inscritos con filtros `sesion`, `profesion`, `estado` (pagado/pendiente/cancelado) y `limite` (máx. 50). WhatsApp enmascarado |
| `lista_de_espera` | Personas en lista de espera, filtro opcional `sesion`. WhatsApp enmascarado |
| `resumen_campana` | Totales, pagos e ingresos, inscritos y espera por sesión, por profesión, uso de códigos, sesión más llena y más vacía, últimos 7 días y sugerencias de acción |

URL del conector: `https://taller-pocus-sonda.up.railway.app/mcp-<MCP_PATH_SECRET>` (con o sin barra final). Sin `MCP_PATH_SECRET`, queda en `/mcp`.

## Variables de entorno (sin valores en el repo)

| Variable | Para qué |
|---|---|
| `DATABASE_URL` | Conexión a Postgres. En Railway: `${{Postgres.DATABASE_URL}}`. Vacía = SQLite local |
| `MCP_PATH_SECRET` | Cadena aleatoria larga; el MCP queda en `/mcp-<secreto>/` |
| `ADMIN_PASSWORD` | Contraseña del panel `/admin` (usuario `admin`). Vacía = panel desactivado |
| `WHATSAPP_CONTACTO` | WhatsApp del organizador (8 dígitos) para el botón de la confirmación. Vacío = sin botón |
| `ANTHROPIC_API_KEY` | Opcional: activa el chatbot con IA. Vacía = respuestas automáticas |
| `CHAT_MODEL` | Opcional: modelo del chatbot (por defecto `claude-opus-5-5`) |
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
3. En el servicio web, variables: `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `MCP_PATH_SECRET=<cadena aleatoria>`, `ADMIN_PASSWORD=<contraseña>`, `WHATSAPP_CONTACTO=<8 dígitos>`, `PUBLIC_URL=https://<dominio>`.
4. Comando de arranque: `python -m app` (ya está en `railway.json` y `Procfile`). Healthcheck: `/health`.
5. Settings → Networking → **Generate Domain**.

No hace falta correr el seed: la app lo hace sola al primer arranque.

## Estructura

```
app/
  main.py         FastAPI: landing, /inscribirme, /lista-espera, /gracias, .ics, /health y monta el MCP
  admin.py        Panel del organizador (/admin)
  chatbot.py      Chatbot de la landing (Claude + respaldo automático)
  mcp_server.py   Herramientas FastMCP (solo lectura)
  campana.py      Lógica de cupos por sesión, validación y reportes
  db.py           Conexión Postgres/SQLite y tabla inscripciones
  seed_data.py    Inscripciones ficticias + carga automática
  config.py       Datos del taller y variables de entorno
  templates/      index.html, gracias.html, admin.html, base.html
  static/         styles.css, og.png
scripts/seed.py   Carga manual de inscripciones ficticias (opcional)
tests/            Pruebas con pytest
```
