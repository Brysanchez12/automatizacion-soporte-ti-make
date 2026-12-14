"""Clasificación de solicitudes de soporte TI por reglas y expresiones regulares.

Decide la categoría y la prioridad de un ticket y extrae datos útiles del texto
(códigos de equipo, direcciones IP, correos y extensiones telefónicas).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ---------- Categorías: palabras clave (sin tildes, en minúsculas) ----------
CATEGORIES: dict[str, tuple[str, ...]] = {
    "Red e Internet": ("internet", "wifi", "wi-fi", "red", "conexion", "vpn", "sin senal", "cable de red", "ping", "lento para navegar"),
    "Accesos y cuentas": ("contrasena", "clave", "password", "usuario", "bloqueado", "bloqueada", "acceso", "permiso", "login", "iniciar sesion", "cuenta"),
    "Impresoras": ("impresora", "imprimir", "impresion", "toner", "escaner", "escanear", "atasco"),
    "Correo": ("correo", "outlook", "gmail", "email", "bandeja"),
    "Hardware": ("pantalla", "monitor", "teclado", "mouse", "raton", "no enciende", "no prende", "laptop", "computadora", "pc", "bateria", "disco", "ruido", "cpu"),
    "Software": ("programa", "aplicacion", "sistema", "instalar", "licencia", "office", "excel", "word", "error", "actualizar", "se cierra", "se congela"),
}

# ---------- Prioridad ----------
CRITICAL_PATTERNS = (
    r"\bservidor(es)?\b.*\b(caido|no responde|apagado)\b",
    r"\b(caido|caida|no funciona)\b.*\b(todos|toda la (oficina|empresa|area)|nadie)\b",
    r"\b(nadie|ningun[oa]?)\b.*\b(puede|funciona|trabaja)\b",
    r"\b(ransomware|virus|hackeo|hackeado|phishing|robo de (datos|informacion))\b",
    r"\bsistema de (facturacion|ventas|pagos)\b.*\b(caido|no funciona|error)\b",
)
HIGH_KEYWORDS = ("urgente", "no puedo trabajar", "bloqueado", "bloqueada", "no enciende", "no prende", "cliente esperando", "hoy mismo", "reunion")
LOW_KEYWORDS = ("cuando puedan", "no es urgente", "consulta", "sugerencia", "instalar", "solicito", "pregunta")
CRITICAL_DEPARTMENTS = ("gerencia", "facturacion", "ventas", "produccion")

PRIORITY_ORDER = ["Baja", "Media", "Alta", "Crítica"]
SLA_HOURS = {"Crítica": 2, "Alta": 8, "Media": 24, "Baja": 72}

# ---------- Extracción con regex ----------
RE_ASSET = re.compile(r"\b(?:PC|LAP|IMP|SRV|MON)-\d{3,5}\b", re.IGNORECASE)
RE_IP = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
RE_EXT = re.compile(r"\bext(?:ension|\.)?\s*:?\s*(\d{3,4})\b", re.IGNORECASE)


@dataclass
class Classification:
    category: str
    priority: str
    sla_hours: int
    reasons: list[str] = field(default_factory=list)
    assets: list[str] = field(default_factory=list)
    ips: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    extension: str | None = None


def normalize(text: str) -> str:
    """Minúsculas y sin tildes, para que 'Contraseña' y 'contrasena' coincidan."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _contains(text: str, keyword: str) -> bool:
    return re.search(rf"\b{re.escape(keyword)}\b", text) is not None


def detect_category(text: str) -> tuple[str, int]:
    """Devuelve la categoría con más coincidencias y cuántas tuvo."""
    scores = {cat: sum(_contains(text, k) for k in kws) for cat, kws in CATEGORIES.items()}
    best = max(scores, key=scores.get)
    return (best, scores[best]) if scores[best] > 0 else ("Otros", 0)


NEGATED_URGENCY = re.compile(r"\bno (es|son|esta|está) urgente\b|\bsin urgencia\b|\bno urgente\b")


def detect_priority(text: str, department: str) -> tuple[str, list[str]]:
    reasons: list[str] = []
    not_urgent = bool(NEGATED_URGENCY.search(text))
    text = NEGATED_URGENCY.sub(" ", text)  # "no es urgente" no debe contar como "urgente"
    for pattern in CRITICAL_PATTERNS:
        if re.search(pattern, text):
            reasons.append("Afecta a un servicio crítico o a varias personas")
            return "Crítica", reasons

    priority = "Media"
    high = [k for k in HIGH_KEYWORDS if _contains(text, k)]
    low = [k for k in LOW_KEYWORDS if _contains(text, k)]
    if high:
        priority = "Alta"
        reasons.append(f"Palabras de urgencia: {', '.join(high)}")
    elif low or not_urgent:
        priority = "Baja"
        reasons.append("Solicitud no urgente" + (f": {', '.join(low)}" if low else ""))

    if normalize(department) in CRITICAL_DEPARTMENTS and priority != "Crítica":
        bumped = PRIORITY_ORDER[min(PRIORITY_ORDER.index(priority) + 1, len(PRIORITY_ORDER) - 2)]
        if bumped != priority:
            reasons.append(f"Departamento {department}: sube un nivel")
            priority = bumped
    return priority, reasons


def classify(subject: str, description: str, department: str = "") -> Classification:
    raw = f"{subject}\n{description}"
    # Los códigos de equipo, IPs y correos se quitan antes de buscar palabras clave
    # (así "PC-1042" no cuenta como la palabra "pc").
    cleaned = RE_EMAIL.sub(" ", RE_IP.sub(" ", RE_ASSET.sub(" ", raw)))
    text = normalize(cleaned)

    category, hits = detect_category(text)
    priority, reasons = detect_priority(text, department)
    if hits:
        reasons.insert(0, f"Categoría por {hits} palabra(s) clave")

    ext = RE_EXT.search(raw)
    return Classification(
        category=category,
        priority=priority,
        sla_hours=SLA_HOURS[priority],
        reasons=reasons,
        assets=sorted({a.upper() for a in RE_ASSET.findall(raw)}),
        ips=sorted(set(RE_IP.findall(raw))),
        emails=sorted(set(RE_EMAIL.findall(raw))),
        extension=ext.group(1) if ext else None,
    )
