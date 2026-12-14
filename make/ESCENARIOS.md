# Escenarios de Make: guía de armado

El proyecto usa **dos escenarios** en Make. Esta guía explica módulo por módulo cómo armarlos. Al terminar, exporta cada escenario (**⋯ → Export Blueprint**) y guárdalo en esta carpeta como `blueprint-registro-tickets.json` y `blueprint-resumen-diario.json`. Así cualquiera puede importarlos en su cuenta.

> Antes de empezar, ten el microservicio publicado en una URL con HTTPS (Render, Railway o ngrok para pruebas) y define su `API_KEY` en el `.env`.

---

## Escenario 1 · Registro y clasificación de tickets

```
[Google Forms: Watch Responses]
        │
[HTTP: Make a request]  → POST /api/tickets  (el microservicio clasifica)
        │
[Router]
 ├── Ruta 1 (siempre)         → [Google Sheets: Add a Row]      registro del ticket
 ├── Ruta 2 (siempre)         → [Gmail: Send an Email]          confirmación al usuario
 └── Ruta 3 (notify_team = true) → [Telegram Bot: Send a Text Message]  aviso al equipo de TI
```

### Módulo 1: Google Forms · Watch Responses
Formulario **"Solicitud de soporte TI"** con estas preguntas, todas obligatorias salvo el departamento:

| Pregunta | Tipo |
|---|---|
| Nombre completo | Respuesta corta |
| Correo electrónico | Respuesta corta (validación: correo) |
| Departamento | Desplegable (Contabilidad, Ventas, Gerencia, Bodega, Facturación, Producción, Otro) |
| Asunto | Respuesta corta |
| Describe el problema | Párrafo |

*Alternativa:* si usas Tally, Typeform o tu propio formulario web, reemplaza este módulo por **Webhooks · Custom webhook**. Los ejemplos de `ejemplos/` sirven para enviarle datos de prueba con `scripts/send_samples.py`.

### Módulo 2: HTTP · Make a request
| Campo | Valor |
|---|---|
| URL | `https://TU-SERVICIO/api/tickets` |
| Method | `POST` |
| Headers | `X-API-Key` = tu `API_KEY` |
| Body type | Raw · `application/json` |
| Parse response | **Sí** (para mapear los campos en los módulos siguientes) |

Request content (mapea cada valor desde el módulo 1):
```json
{
  "name": "{{1.Nombre completo}}",
  "email": "{{1.Correo electrónico}}",
  "department": "{{1.Departamento}}",
  "subject": "{{1.Asunto}}",
  "description": "{{1.Describe el problema}}"
}
```

El microservicio responde con campos planos listos para mapear: `code`, `category`, `priority`, `sla_hours`, `due_local`, `notify_team`, `assets`, `requester_reply`, `team_message` (ver `ejemplos/respuesta-api.json`).

**Manejo de errores:** clic derecho en el módulo → **Add error handler → Break**, con 3 reintentos cada 5 minutos. Si el servicio está caído, Make guarda la ejecución y la reintenta sola.

### Módulo 3: Router

**Ruta 1 · Google Sheets · Add a Row**
Hoja **"Tickets TI"** con las columnas: Código · Fecha · Solicitante · Correo · Departamento · Asunto · Categoría · Prioridad · Vence · Equipos · Estado.
Mapea `{{2.data.code}}`, `{{2.data.created_local}}`, `{{1.Nombre completo}}` … y en Estado escribe `Abierto`.
*Tip:* en la hoja, agrega formato condicional en la columna Prioridad (Crítica en rojo, Alta en naranja).

**Ruta 2 · Gmail · Send an Email**
- To: `{{1.Correo electrónico}}`
- Subject: `[{{2.data.code}}] Recibimos tu solicitud: {{1.Asunto}}`
- Content: `{{2.data.requester_reply}}`

**Ruta 3 · Telegram Bot · Send a Text Message**
- **Filtro** de la ruta: `{{2.data.notify_team}}` *Equal to* (Boolean) `true`
- Chat ID: el ID del grupo de TI
- Text: `{{2.data.team_message}}`

---

## Escenario 2 · Resumen diario

```
[Schedule: todos los días a las 18:00]
        │
[HTTP: Make a request]  → GET /api/reports/daily
        │
[Router]
 ├── [Telegram Bot: Send a Text Message]  → {{2.data.text}}
 └── [Gmail: Send an Email]               → al jefe de TI, solo si hay vencidos
```

- **Programación:** *Every day* a las 18:00, zona horaria America/Guayaquil.
- **HTTP:** `GET https://TU-SERVICIO/api/reports/daily` con la cabecera `X-API-Key`. Parse response: Sí.
- **Filtro del correo:** `{{length(2.data.overdue)}}` *Greater than* `0`.

---

## Cómo probarlo

1. Activa el escenario 1 y llena el formulario con los casos de `ejemplos/tickets-prueba.json`, o envíalos con:
   ```bash
   python -m scripts.send_samples https://hook.us1.make.com/TU-WEBHOOK   # si usas Custom webhook
   python -m scripts.send_samples http://localhost:8000/api/tickets --api-key TU_API_KEY  # directo a la API
   ```
2. Verifica: una fila nueva en la hoja, el correo de confirmación y, para los casos críticos o de prioridad alta, el mensaje en Telegram.
3. Ejecuta el escenario 2 con **Run once** para recibir el resumen.

## Capturas para el README

Guarda en `docs/` capturas de:
- `escenario-make.png`: el escenario 1 completo en el editor de Make.
- `hoja-tickets.png`: la hoja de Google Sheets con varios tickets.
- `telegram.png`: el aviso de un ticket crítico y el resumen diario.
