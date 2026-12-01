"""Ajustes comunes de las pruebas.

Promo de diciembre de 2026 (pedido de Mateo del 1/12): la planilla y los textos de la cotización
dependen de la fecha. Todas las pruebas corren con un reloj fijo, posterior a la promo, para que
den lo mismo cualquier día. Las de la promo ponen su propia fecha.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agente.f7.precios import promo  # noqa: E402

DESPUES_DE_LA_PROMO = dt.datetime(2027, 2, 1, 15, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def _reloj_fuera_de_la_promo(monkeypatch):
    monkeypatch.setattr(promo, "ahora", lambda: DESPUES_DE_LA_PROMO)
