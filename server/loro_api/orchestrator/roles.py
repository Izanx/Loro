"""CAP-29: what the simple orchestrator settings fill in by themselves.

The owner picks a role per executor («Para lo sencillo», «Para todo», «Para lo complejo») and a single quota
reserve level; Loro derives the aptitudes, the cost and the reserve percentages from these fixed tables. The
aptitudes are only a starting point: the rating suggestions (task 70, `aptitude.py`) adjust them afterwards.

Every number here is provisional until the owner decides it: each one is marked «(decidir)» and listed in the
sprint document under «Necesita del dueño».
"""

from __future__ import annotations

ROLES = ("simple", "all", "complex")

# Starting aptitudes (1 to 5) per role, area by area. (decidir)
ROLE_APTITUDES: dict[str, dict[str, int]] = {
    "simple": {"interfaz": 3, "codigo-complejo": 1, "codigo-sencillo": 4, "comandos": 4, "revision": 2,
               "pruebas": 3, "documentacion": 4, "investigacion": 3, "refactor": 2},
    "all": {"interfaz": 3, "codigo-complejo": 3, "codigo-sencillo": 3, "comandos": 3, "revision": 3,
            "pruebas": 3, "documentacion": 3, "investigacion": 3, "refactor": 3},
    "complex": {"interfaz": 4, "codigo-complejo": 5, "codigo-sencillo": 3, "comandos": 3, "revision": 5,
                "pruebas": 4, "documentacion": 3, "investigacion": 4, "refactor": 5},
}

# The cost the executor choice weighs (low, normal, high) follows the role. (decidir)
ROLE_COSTS = {"simple": "low", "all": "normal", "complex": "high"}

# «Guardar cuota para mí»: the percentage of quota the principal and the executors leave untouched (decided on 2026-12-11).
QUOTA_RESERVES = ("none", "some", "plenty")
QUOTA_RESERVE_PERCENT = {"none": 0, "some": 15, "plenty": 30}

# Tasks at once when the «Trabajar en paralelo» switch is on (the limit is MAX_PARALLEL). (decidir)
PARALLEL_WHEN_ON = 2

# A read-only executor (mode «plan») cannot build, install or publish: these are deduced «No».
READ_ONLY_CANNOT = ("build_and_test", "install_and_deploy", "publish_changes")

COST_RANK = {"low": 0, "normal": 1, "high": 2}


def deduced_capability(mode: str, capability: str) -> str:
    """What Loro deduces of a capability nobody set: «no» when the mode rules it out, otherwise «unknown»
    (it stays «no se sabe» until Loro's test or a real failure says otherwise)."""
    return "no" if mode == "plan" and capability in READ_ONLY_CANNOT else "unknown"
