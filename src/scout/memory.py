"""Long-term memory: user preferences kept in a LangGraph Store across runs/threads.

Namespace: ("preferences", <user_id>), key "defaults". Stored fields:
currency, country_code, work_mode, last_location.
"""

from __future__ import annotations

from langgraph.store.base import BaseStore

KEY = "defaults"
FIELDS = ("currency", "country_code", "work_mode", "last_location")


def _ns(user_id: str) -> tuple[str, str]:
    return ("preferences", user_id or "default")


def load_prefs(store: BaseStore | None, user_id: str) -> dict:
    if store is None:
        return {}
    try:
        item = store.get(_ns(user_id), KEY)
    except Exception:
        return {}
    return dict(item.value) if item else {}


def save_prefs(store: BaseStore | None, user_id: str, updates: dict) -> None:
    if store is None:
        return
    current = load_prefs(store, user_id)
    current.update({k: v for k, v in updates.items() if k in FIELDS and v})
    try:
        store.put(_ns(user_id), KEY, current)
    except Exception:
        pass  # memory is best-effort; never fail a run over it
