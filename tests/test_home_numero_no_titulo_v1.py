"""Cards da Home: a quantidade fica na linha do título, sem gastar uma linha só para ela."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TITLE = re.compile(r'<div class="home-process-title-v1">(?:<span class="home-process-icon-v1[^"]*".+?</span>)?<h2>.+?</h2><p class="home-process-count-v1"[^\n]*</p></div>')


@pytest.mark.parametrize("name", ["home_leader_blocks_v1.html", "home_summary_card_v1.html"])
def test_every_count_is_on_the_title_line(name):
    html = (ROOT / "templates" / "partials" / name).read_text(encoding="utf-8")
    assert html.count("home-process-count-v1") == len(TITLE.findall(html)) > 0


def test_title_line_is_a_row():
    css = (ROOT / "static" / "css" / "new_user" / "01_base_layout.css").read_text(encoding="utf-8")
    rule = css.split(".home-process-title-v1 {", 1)[1].split("}", 1)[0]
    assert "display: flex" in rule
