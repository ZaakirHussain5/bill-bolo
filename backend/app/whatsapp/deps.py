"""Process-wide dependencies. Tests and the simulator replace these."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.whatsapp.config import access_token, configured, graph_version, phone_number_id
from app.whatsapp.graph import UnconfiguredGraph, WhatsAppGraph
from app.whatsapp.store import Store, open_store

Transcribe = Callable[..., str]

_deps: "Deps | None" = None


@dataclass
class Deps:
    store: Store
    graph: object
    transcribe: Transcribe


def default_transcribe(audio: bytes, filename: str, content_type: str | None, db) -> str:
    from app.stt import transcribe

    return transcribe(audio, filename, content_type, db)


def default_deps() -> Deps:
    if configured():
        graph: object = WhatsAppGraph(access_token(), phone_number_id(), graph_version())
    else:
        graph = UnconfiguredGraph()
    return Deps(store=open_store(), graph=graph, transcribe=default_transcribe)


def get_deps() -> Deps:
    global _deps
    if _deps is None:
        _deps = default_deps()
    return _deps


def set_deps(deps: Deps | None) -> None:
    global _deps
    _deps = deps
