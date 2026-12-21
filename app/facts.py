from __future__ import annotations

from pathlib import Path

import streamlit as st

from besin_sinerji.facts import DRAWINGS_FILE, slides


APP_DIR = Path(__file__).resolve().parent


def _asset(name: str) -> str:
    return (APP_DIR / name).read_text(encoding="utf-8")


_carousel = st.components.v2.component(
    "food_facts",
    html=_asset("facts.html").replace("<!-- foods -->", DRAWINGS_FILE.read_text(encoding="utf-8")),
    css=_asset("facts.css"),
    js=_asset("facts.js"),
)


def show() -> None:
    _carousel(data=slides(), key="food_facts")
