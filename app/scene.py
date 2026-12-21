from __future__ import annotations

from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent

_scene = st.components.v2.component(
    "ambient_scene",
    html='<span class="bs-scene-anchor"></span>',
    css=":host { display: block; height: 0; overflow: hidden; }",
    js=(APP_DIR / "scene.js").read_text(encoding="utf-8"),
)

_motion = st.components.v2.component(
    "ui_motion",
    html='<span class="bs-scene-anchor"></span>',
    css=":host { display: block; height: 0; overflow: hidden; }",
    js=(APP_DIR / "motion.js").read_text(encoding="utf-8"),
)


def show(mode: str = "sohbet") -> None:
    _scene(data={"mode": mode}, key="ambient_scene")
    _motion(key="ui_motion")
