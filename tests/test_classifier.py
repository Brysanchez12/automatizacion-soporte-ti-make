import pytest

from app.classifier import classify, normalize


@pytest.mark.parametrize("subject, description, category", [
    ("Sin internet", "La red WiFi del piso 2 no conecta desde la mañana", "Red e Internet"),
    ("Olvidé mi contraseña", "Mi usuario quedó bloqueado después de 3 intentos", "Accesos y cuentas"),
    ("Impresora", "La impresora de contabilidad tiene un atasco de papel", "Impresoras"),
    ("Outlook", "No me llegan los correos a la bandeja de entrada", "Correo"),
    ("Laptop", "Mi laptop no enciende aunque está cargada", "Hardware"),
    ("Instalar programa", "Necesito instalar la licencia de Office", "Software"),
    ("Consulta", "¿Dónde dejo la silla rota?", "Otros"),
])
def test_categorias(subject, description, category):
    assert classify(subject, description).category == category


def test_servidor_caido_es_critico():
    r = classify("Urgente", "El servidor de archivos está caído desde las 9")
    assert r.priority == "Crítica" and r.sla_hours == 2


def test_nadie_puede_trabajar_es_critico():
    assert classify("Problema", "Nadie en la oficina puede abrir el sistema").priority == "Crítica"


def test_sospecha_de_phishing_es_critico():
    assert classify("Correo raro", "Creo que hice clic en un correo de phishing").priority == "Crítica"


def test_palabras_de_urgencia_dan_prioridad_alta():
    r = classify("Teclado", "Es urgente, no puedo trabajar sin teclado")
    assert r.priority == "Alta" and r.sla_hours == 8


def test_solicitud_no_urgente_es_baja():
    assert classify("Sugerencia", "Cuando puedan, cambiar el fondo de pantalla").priority == "Baja"


def test_departamento_critico_sube_un_nivel():
    normal = classify("Monitor", "El monitor parpadea", department="Bodega")
    gerencia = classify("Monitor", "El monitor parpadea", department="Gerencia")
    assert normal.priority == "Media"
    assert gerencia.priority == "Alta"
    assert any("Gerencia" in r for r in gerencia.reasons)


def test_departamento_critico_no_convierte_en_critica():
    assert classify("Mouse", "Urgente, el mouse no funciona", department="Facturación").priority == "Alta"


def test_extraccion_con_regex():
    r = classify(
        "PC lenta",
        "La pc-1042 y la LAP-207 están lentas. IP 192.168.10.25 (no 999.1.1.1). "
        "Escribir a jefe.ti@empresa.com.ec o llamar a la ext. 2045",
    )
    assert r.assets == ["LAP-207", "PC-1042"]
    assert r.ips == ["192.168.10.25"]
    assert r.emails == ["jefe.ti@empresa.com.ec"]
    assert r.extension == "2045"


def test_normalize_quita_tildes():
    assert normalize("Contraseña ÚNICA") == "contrasena unica"


def test_codigo_de_equipo_no_cuenta_como_palabra_clave():
    r = classify("Sistema de facturación caído", "No funciona el sistema, nadie puede facturar. Equipo PC-1042")
    assert r.category == "Software"
    assert r.assets == ["PC-1042"]


def test_no_es_urgente_no_sube_la_prioridad():
    assert classify("Instalar programa", "Solicito instalar Adobe Reader. No es urgente.").priority == "Baja"
    assert classify("Pantalla", "La pantalla parpadea, no es urgente").priority == "Baja"
