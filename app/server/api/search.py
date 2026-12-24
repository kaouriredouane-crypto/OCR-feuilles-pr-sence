"""Recherche dans le texte des pièces (3.30).

La demande est envoyée dans le corps de la requête et n'est jamais journalisée."""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services import textsearch as TS
from ..state import get_state

router = APIRouter()


class SearchIn(BaseModel):
    q: str = Field(max_length=200)
    scope: Literal["", "dossiers", "libres"] = ""


@router.post("/search")
def search(body: SearchIn):
    return TS.search(get_state(), body.q, body.scope)


@router.get("/search/status")
def status():
    st = get_state()
    TS.get(st).wake()                     # pièces importées ou restaurées depuis la dernière mise à jour
    return TS.status(st)
