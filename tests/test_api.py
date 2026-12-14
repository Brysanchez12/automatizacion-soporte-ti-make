import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite://")

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Ticket, utcnow

KEY = {"X-API-Key": "clave-test"}


@pytest.fixture
def client():
    s = Settings(_env_file=None, database_url="sqlite://", api_key="clave-test")
    with TestClient(create_app(s)) as c:
        yield c


def new_ticket(client, **overrides):
    data = {
        "name": "Ana Torres",
        "email": "Ana.Torres@empresa.com",
        "department": "Contabilidad",
        "subject": "Impresora sin tóner",
        "description": "La impresora IMP-031 dice que no tiene tóner",
    }
    data.update(overrides)
    return client.post("/api/tickets", json=data, headers=KEY)


def test_requiere_api_key(client):
    assert client.post("/api/tickets", json={}).status_code == 401
    assert client.get("/api/reports/daily", headers={"X-API-Key": "mala"}).status_code == 401


def test_crear_ticket_devuelve_campos_para_make(client):
    r = new_ticket(client)
    assert r.status_code == 201
    t = r.json()
    assert re.fullmatch(r"TI-\d{4}-0001", t["code"])
    assert t["category"] == "Impresoras"
    assert t["priority"] == "Media" and t["sla_hours"] == 24
    assert t["notify_team"] is False
    assert t["assets"] == "IMP-031"
    assert "Hola Ana" in t["requester_reply"] and t["code"] in t["requester_reply"]
    assert t["code"] in t["team_message"]


def test_codigos_consecutivos(client):
    c1 = new_ticket(client).json()["code"]
    c2 = new_ticket(client).json()["code"]
    assert c1.endswith("-0001") and c2.endswith("-0002")


def test_ticket_critico_notifica_al_equipo(client):
    t = new_ticket(client, subject="Servidor", description="El servidor de facturación está caído").json()
    assert t["priority"] == "Crítica" and t["notify_team"] is True
    assert t["team_message"].startswith("🔴")


def test_validacion_de_datos(client):
    assert new_ticket(client, email="no-es-correo").status_code == 422
    assert new_ticket(client, description="x").status_code == 422


def test_el_correo_se_guarda_en_minusculas(client):
    new_ticket(client)
    with client.app.state.session_factory() as db:
        assert db.query(Ticket).one().requester_email == "ana.torres@empresa.com"


def test_listar_y_filtrar(client):
    new_ticket(client)
    new_ticket(client, description="Urgente, no puedo trabajar, la impresora no imprime")
    assert len(client.get("/api/tickets", headers=KEY).json()) == 2
    altas = client.get("/api/tickets?priority=Alta", headers=KEY).json()
    assert len(altas) == 1 and altas[0]["overdue"] is False


def test_cambiar_estado(client):
    code = new_ticket(client).json()["code"]
    r = client.patch(f"/api/tickets/{code.lower()}", json={"status": "Resuelto"}, headers=KEY)
    assert r.status_code == 200 and r.json()["status"] == "Resuelto"
    assert client.patch("/api/tickets/TI-0000-9999", json={"status": "Resuelto"}, headers=KEY).status_code == 404
    assert client.patch(f"/api/tickets/{code}", json={"status": "Perdido"}, headers=KEY).status_code == 422


def test_reporte_diario(client):
    new_ticket(client)
    critico = new_ticket(client, subject="Caída", description="Nadie puede entrar al sistema de ventas").json()["code"]
    resuelto = new_ticket(client, description="Cuando puedan, revisar la impresora").json()["code"]
    client.patch(f"/api/tickets/{resuelto}", json={"status": "Resuelto"}, headers=KEY)

    # Un ticket viejo y vencido
    with client.app.state.session_factory() as db:
        viejo = db.query(Ticket).filter_by(code=critico).one()
        viejo.created_at = utcnow() - timedelta(minutes=60)
        viejo.due_at = utcnow() - timedelta(minutes=30)
        db.commit()

    rep = client.get("/api/reports/daily", headers=KEY).json()
    assert rep["resolved"] == 1
    assert rep["open_total"] == 2
    assert rep["overdue"] == [critico]
    assert rep["created"] == 3
    assert rep["by_category"] == {"Impresoras": 2, "Software": 1}
    assert rep["by_priority"]["Crítica"] == 1
    assert "Resumen de Soporte TI" in rep["text"] and "Vencidos (1)" in rep["text"]


def test_reporte_de_un_dia_sin_tickets(client):
    rep = client.get("/api/reports/daily?day=2020-01-01", headers=KEY).json()
    assert rep["created"] == 0 and "Sin tickets nuevos" in rep["text"]
