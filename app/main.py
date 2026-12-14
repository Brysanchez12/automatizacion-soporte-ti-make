"""Microservicio que Make llama para clasificar tickets de soporte y generar reportes."""
from __future__ import annotations

import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterator, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.classifier import PRIORITY_ORDER, classify
from app.config import Settings, get_settings
from app.models import STATUSES, Ticket, build_session_factory, utcnow

NOTIFY_PRIORITIES = {"Crítica", "Alta"}


# ---------- Esquemas ----------

class TicketIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(pattern=r"^[\w.+-]+@[\w-]+\.[\w.-]+$", max_length=160)
    department: str = Field(default="", max_length=80)
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)


class TicketCreated(BaseModel):
    """Respuesta plana, fácil de mapear en los módulos de Make."""
    code: str
    category: str
    priority: str
    sla_hours: int
    created_local: str
    due_local: str
    notify_team: bool
    reasons: str
    assets: str
    ips: str
    extension: str
    requester_reply: str  # cuerpo del correo de confirmación
    team_message: str  # mensaje para el grupo de TI en Telegram


class TicketOut(BaseModel):
    code: str
    requester_name: str
    department: str
    subject: str
    category: str
    priority: str
    status: str
    created_local: str
    due_local: str
    overdue: bool


class StatusUpdate(BaseModel):
    status: Literal["Abierto", "En proceso", "Resuelto"]


# ---------- Utilidades ----------

def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def local_str(dt: datetime, tz: ZoneInfo) -> str:
    return as_utc(dt).astimezone(tz).strftime("%d/%m/%Y %H:%M")


def is_overdue(t: Ticket, now: datetime) -> bool:
    return t.status != "Resuelto" and as_utc(t.due_at) < now


def to_out(t: Ticket, tz: ZoneInfo, now: datetime) -> TicketOut:
    return TicketOut(
        code=t.code, requester_name=t.requester_name, department=t.department, subject=t.subject,
        category=t.category, priority=t.priority, status=t.status,
        created_local=local_str(t.created_at, tz), due_local=local_str(t.due_at, tz), overdue=is_overdue(t, now),
    )


# ---------- App ----------

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    tz = ZoneInfo(settings.timezone)

    app = FastAPI(
        title=settings.app_name,
        description="Clasifica solicitudes de soporte TI que llegan desde Make y genera el reporte diario.",
        version="1.0.0",
    )
    app.state.session_factory = build_session_factory(settings.database_url)

    def get_db(request: Request) -> Iterator[Session]:
        with request.app.state.session_factory() as db:
            yield db

    def require_key(x_api_key: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_api_key.encode(), settings.api_key.encode()):
            raise HTTPException(status_code=401, detail="API key inválida")

    auth = [Depends(require_key)]

    @app.post("/api/tickets", response_model=TicketCreated, status_code=201, dependencies=auth, tags=["tickets"])
    def create_ticket(body: TicketIn, db: Session = Depends(get_db)):
        result = classify(body.subject, body.description, body.department)
        now = utcnow()
        ticket = Ticket(
            code="pendiente",
            requester_name=body.name.strip(),
            requester_email=body.email.strip().lower(),
            department=body.department.strip(),
            subject=body.subject.strip(),
            description=body.description.strip(),
            category=result.category,
            priority=result.priority,
            assets=", ".join(result.assets),
            created_at=now,
            due_at=now + timedelta(hours=result.sla_hours),
        )
        db.add(ticket)
        db.flush()
        ticket.code = f"{settings.ticket_prefix}-{now.astimezone(tz).year}-{ticket.id:04d}"
        db.commit()

        due = local_str(ticket.due_at, tz)
        first_name = ticket.requester_name.split()[0]
        reply = (
            f"Hola {first_name}:\n\n"
            f"Recibimos tu solicitud \"{ticket.subject}\" y la registramos con el código {ticket.code}.\n"
            f"Categoría: {ticket.category} · Prioridad: {ticket.priority}\n"
            f"Tiempo de atención estimado: hasta {due}.\n\n"
            "Si necesitas agregar información, responde a este correo indicando el código del ticket.\n\n"
            "Equipo de Soporte TI"
        )
        icon = "🔴" if ticket.priority == "Crítica" else "🟠"
        extra = f"\nEquipos: {ticket.assets}" if ticket.assets else ""
        team = (
            f"{icon} Ticket {ticket.code} · {ticket.priority}\n"
            f"{ticket.subject}\n"
            f"{ticket.requester_name} ({ticket.department or 'sin departamento'}) · {ticket.category}{extra}\n"
            f"Atender antes de: {due}"
        )
        return TicketCreated(
            code=ticket.code,
            category=ticket.category,
            priority=ticket.priority,
            sla_hours=result.sla_hours,
            created_local=local_str(ticket.created_at, tz),
            due_local=due,
            notify_team=ticket.priority in NOTIFY_PRIORITIES,
            reasons="; ".join(result.reasons),
            assets=ticket.assets,
            ips=", ".join(result.ips),
            extension=result.extension or "",
            requester_reply=reply,
            team_message=team,
        )

    @app.get("/api/tickets", response_model=list[TicketOut], dependencies=auth, tags=["tickets"])
    def list_tickets(
        status: str | None = None,
        priority: str | None = None,
        limit: int = Query(default=100, le=500),
        db: Session = Depends(get_db),
    ):
        q = select(Ticket).order_by(Ticket.id.desc()).limit(limit)
        if status:
            q = q.where(Ticket.status == status)
        if priority:
            q = q.where(Ticket.priority == priority)
        now = utcnow()
        return [to_out(t, tz, now) for t in db.scalars(q).all()]

    @app.patch("/api/tickets/{code}", response_model=TicketOut, dependencies=auth, tags=["tickets"])
    def update_status(code: str, body: StatusUpdate, db: Session = Depends(get_db)):
        ticket = db.scalar(select(Ticket).where(Ticket.code == code.upper()))
        if ticket is None:
            raise HTTPException(status_code=404, detail="Ticket no encontrado")
        ticket.status = body.status
        ticket.resolved_at = utcnow() if body.status == "Resuelto" else None
        db.commit()
        return to_out(ticket, tz, utcnow())

    @app.get("/api/reports/daily", dependencies=auth, tags=["reportes"])
    def daily_report(day: date | None = None, db: Session = Depends(get_db)):
        """Resumen del día (hora local). Make lo llama cada tarde y envía el campo `text`."""
        now = utcnow()
        day = day or now.astimezone(tz).date()
        start = datetime.combine(day, time.min, tz).astimezone(timezone.utc)
        end = start + timedelta(days=1)

        created = db.scalars(select(Ticket).where(Ticket.created_at >= start, Ticket.created_at < end)).all()
        resolved = db.scalars(
            select(Ticket).where(Ticket.resolved_at >= start, Ticket.resolved_at < end)
        ).all()
        open_total = db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status != "Resuelto")) or 0
        overdue = [t for t in db.scalars(select(Ticket).where(Ticket.status != "Resuelto")).all() if is_overdue(t, now)]

        by_priority = {p: sum(t.priority == p for t in created) for p in reversed(PRIORITY_ORDER)}
        by_category: dict[str, int] = {}
        for t in created:
            by_category[t.category] = by_category.get(t.category, 0) + 1
        hours = [(as_utc(t.resolved_at) - as_utc(t.created_at)).total_seconds() / 3600 for t in resolved]
        avg_hours = round(sum(hours) / len(hours), 1) if hours else None

        lines = [
            f"📊 Resumen de Soporte TI · {day.strftime('%d/%m/%Y')}",
            f"Tickets nuevos: {len(created)} · Resueltos: {len(resolved)} · Abiertos en total: {open_total}",
            "Por prioridad: " + " · ".join(f"{p} {n}" for p, n in by_priority.items() if n) if created else "Sin tickets nuevos hoy.",
        ]
        if by_category:
            top = sorted(by_category.items(), key=lambda kv: -kv[1])
            lines.append("Por categoría: " + " · ".join(f"{c} {n}" for c, n in top))
        if avg_hours is not None:
            lines.append(f"Tiempo promedio de resolución: {avg_hours} h")
        if overdue:
            lines.append(f"⚠️ Vencidos ({len(overdue)}): " + ", ".join(f"{t.code} ({t.priority})" for t in overdue[:10]))

        return {
            "date": day.isoformat(),
            "created": len(created),
            "resolved": len(resolved),
            "open_total": open_total,
            "by_priority": by_priority,
            "by_category": by_category,
            "avg_resolution_hours": avg_hours,
            "overdue": [t.code for t in overdue],
            "text": "\n".join(lines),
        }

    @app.get("/health", tags=["sistema"])
    def health():
        return {"status": "ok"}

    return app


app = create_app()
