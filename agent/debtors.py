"""Búsqueda de perfiles de deudores. Se mantiene sincronizado con src/data.ts en el frontend."""

from __future__ import annotations

from .state import DebtorProfile


DEBTORS: dict[str, DebtorProfile] = {
    "1": {
        "id": "1",
        "name": "John Smith",
        "amount": "$1,450.00",
        "creditor": "Citibank N.A. (CashRewards Card)",
        "ssn_suffix": "4321",
        "birth_year": "1982",
        "objection_summary": (
            "Dificultad financiera — perdió su empleo hace ~2 meses. Dispuesto a llegar a un acuerdo si "
            "se ofrece un 40% de descuento ($870 en un solo pago) o un plan de cuotas de $100/mes."
        ),
    },
    "2": {
        "id": "2",
        "name": "Emily Davis",
        "amount": "$420.00",
        "creditor": "Metro Health Emergency Services",
        "ssn_suffix": "8812",
        "birth_year": "1994",
        "objection_summary": (
            "Factura en disputa — cree que el seguro BlueShield debió cubrir "
            "la visita a urgencias. Quiere un estado de cuenta detallado y una suspensión de cobranza."
        ),
    },
    "3": {
        "id": "3",
        "name": "Marcus Vance",
        "amount": "$3,200.00",
        "creditor": "Capital Auto Finance",
        "ssn_suffix": "5678",
        "birth_year": "1975",
        "objection_summary": (
            "Reclamo de pago ya realizado — dice que se envió por correo un cheque de $500 el martes pasado. "
            "Solicita una suspensión de 7 días mientras el transportista lo entrega."
        ),
    },
}

DEFAULT_DEBTOR_ID = "1"


def get_debtor(debtor_id: str | None) -> DebtorProfile:
    if not debtor_id or debtor_id not in DEBTORS:
        return DEBTORS[DEFAULT_DEBTOR_ID]
    return DEBTORS[debtor_id]
