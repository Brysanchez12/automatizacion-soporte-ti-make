# ⚙️ Automatización de Soporte TI con Make + Python

![Make](https://img.shields.io/badge/Make-escenarios-6D00CC?logo=make&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Regex](https://img.shields.io/badge/Regex-extracción-F5A623)
![Tests](https://img.shields.io/badge/tests-28%20pasando-brightgreen)

Automatiza la mesa de ayuda de TI de una empresa. Cuando un empleado reporta un problema en un formulario, **Make** recibe la solicitud y la envía a un **microservicio en Python**. El microservicio la **clasifica** (categoría y prioridad), le asigna un **código y un tiempo de atención (SLA)** y extrae datos clave con **expresiones regulares**. Con esa respuesta, Make **registra el ticket en Google Sheets**, **confirma por correo** al usuario y **avisa por Telegram** al equipo de TI si es urgente. Cada tarde envía un **resumen automático** del día.

![Flujo de la automatización](docs/flujo.png)

## 💡 Problema que resuelve

En muchas empresas los pedidos a TI llegan por WhatsApp, correo o de palabra: se pierden, no tienen prioridad y nadie sabe cuántos hay pendientes. Con esta automatización:

- **Todo pedido queda registrado** con un código único (`TI-2026-0001`).
- **Lo urgente se atiende primero:** un servidor caído avisa al equipo en segundos; una instalación de software puede esperar.
- **El usuario sabe que su pedido llegó** y cuándo esperar respuesta.
- **El jefe de TI recibe métricas diarias** sin armar reportes a mano.

## ✨ Qué hace cada parte

**Make (orquestación no-code)**: ver la guía completa en [`make/ESCENARIOS.md`](make/ESCENARIOS.md)
- Escenario 1: Formulario → HTTP al microservicio → Router → Google Sheets + Gmail + Telegram (con filtro por prioridad).
- Escenario 2: todos los días a las 18:00 → reporte del día → Telegram + correo al jefe si hay tickets vencidos.
- Manejo de errores con reintentos si el servicio no responde.

**Microservicio Python (lógica de negocio)**
- **Clasificación por reglas:** 6 categorías por palabras clave (ignora tildes y mayúsculas) y 4 niveles de prioridad con patrones regex: *"servidor caído"*, *"nadie puede trabajar"*, *"phishing"* → Crítica.
- **Contexto:** "no es urgente" no se confunde con "urgente", y las solicitudes de departamentos críticos (Gerencia, Facturación…) suben un nivel de prioridad.
- **Extracción con regex:** códigos de equipo (`PC-1042`, `LAP-207`), IPs válidas, correos y extensiones telefónicas.
- **SLA por prioridad:** Crítica 2 h · Alta 8 h · Media 24 h · Baja 72 h, con fecha límite en hora local.
- **Respuesta lista para Make:** campos planos y textos ya redactados para el correo y para Telegram, así los módulos solo mapean valores.
- **Reporte diario:** tickets por prioridad y categoría, resueltos, vencidos y tiempo promedio de resolución (consultas SQL).
- API protegida con API key, validación con Pydantic y 28 tests.

## 🏗️ Arquitectura

```mermaid
flowchart LR
    F[Formulario de soporte] --> M1
    subgraph Make
        M1[Watch Responses / Webhook] --> H[HTTP: POST /api/tickets]
        H --> R{Router}
        R -->|siempre| GS[Google Sheets]
        R -->|siempre| GM[Gmail al usuario]
        R -->|notify_team = true| TG[Telegram a TI]
        S[Schedule 18:00] --> H2[HTTP: GET /api/reports/daily]
        H2 --> TG2[Telegram / Gmail]
    end
    H <-->|JSON + X-API-Key| API[Microservicio FastAPI]
    H2 <--> API
    API --> DB[(SQLite)]
```

```
app/
├── classifier.py   # Reglas de categoría y prioridad + extracción con regex
├── main.py         # Endpoints: tickets, estado, reporte diario
├── models.py       # Tabla de tickets (SQLAlchemy)
└── config.py
make/
├── ESCENARIOS.md   # Guía módulo por módulo de los dos escenarios
└── ejemplos/       # Tickets de prueba y respuestas reales de la API
scripts/send_samples.py   # Envía los tickets de prueba a Make o a la API
tests/
```

## 🚀 Cómo ejecutarlo

```bash
git clone https://github.com/Brysanchez12/automatizacion-soporte-ti-make.git
cd automatizacion-soporte-ti-make
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # define API_KEY
uvicorn app.main:app --reload
```

O con Docker: `docker compose up --build`.

Probar sin Make:
```bash
python -m scripts.send_samples http://localhost:8000/api/tickets --api-key TU_API_KEY
```
```
[201] Sistema de facturación caído     TI-2026-0001 Crítica · Software
[201] Usuario bloqueado                TI-2026-0002 Alta · Accesos y cuentas
[201] Impresora con atasco             TI-2026-0003 Media · Impresoras
[201] Internet lento                   TI-2026-0004 Media · Red e Internet
[201] Instalar programa                TI-2026-0005 Baja · Software
```

Documentación interactiva: http://localhost:8000/docs. Para conectarlo con Make, publícalo con HTTPS (Render, Railway o `ngrok http 8000`) y sigue [`make/ESCENARIOS.md`](make/ESCENARIOS.md).

## 📚 API

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/api/tickets` | Crea y clasifica un ticket ([ejemplo de respuesta](make/ejemplos/respuesta-api.json)) |
| GET | `/api/tickets?status=&priority=` | Lista tickets, indicando si están vencidos |
| PATCH | `/api/tickets/{code}` | Cambia el estado (Abierto, En proceso, Resuelto) |
| GET | `/api/reports/daily?day=AAAA-MM-DD` | Resumen del día ([ejemplo](make/ejemplos/reporte-diario.json)) |

Todas requieren la cabecera `X-API-Key`.

## 🧠 Decisiones técnicas

- **¿Por qué no hacer todo en Make?** Las reglas de clasificación con regex, el SLA y los reportes se vuelven inmanejables con decenas de filtros en Make, y no se pueden testear. En Python quedan en un solo archivo, con tests y control de versiones. Make se encarga de lo que mejor hace: conectar aplicaciones.
- **Reglas antes que IA:** son gratuitas, instantáneas, predecibles y explicables (cada ticket devuelve `reasons` con el porqué de su prioridad). Una mejora natural es usar un modelo de IA solo para los casos que quedan en "Otros".
- **Textos generados en la API:** si cambia el formato del correo, se edita en un solo lugar y no en cada escenario.

## 🗺️ Mejoras futuras

- Clasificación con IA para los tickets que las reglas no reconocen.
- Cerrar tickets respondiendo al bot de Telegram.
- Dashboard en Looker Studio sobre la hoja de Google Sheets.

## 👤 Autor

**Bryan Sánchez Parra**, estudiante de Ingeniería de Software (Universidad de Guayaquil) y profesor independiente de automatización con Make.
[LinkedIn](https://linkedin.com/in/bryan-sanchez-4045bb314) · [GitHub](https://github.com/Brysanchez12)

Licencia MIT.
