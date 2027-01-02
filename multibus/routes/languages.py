# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
"""UI languages — file-driven i18n catalog (ui/languages/*.json).

Moved verbatim from create_api(); no shared state beyond the filesystem.
"""
from __future__ import annotations

import json
import logging
import os

from fastapi import APIRouter, HTTPException, Response

logger = logging.getLogger(__name__)

_LANG_DIR = os.path.join("ui", "languages")


# the page compares these with their English text (app-core.js, _termWord)
_TERMS = ("mw.", "vw.")


def _over_english(words: dict, code: str = "") -> dict:
    """``words`` with English where they say nothing; ``_en``: the English of the terms; ``_hasTerms``:
    what the templates say is there in this language too, an answer of its own (get_terms)."""
    with open(os.path.join(_LANG_DIR, "en.json"), encoding="utf-8") as f:
        en = json.load(f)
    out = {**en, **words, "_en": {k: v for k, v in en.items() if k.startswith(_TERMS)}}
    if os.path.exists(os.path.join(_LANG_DIR, "terms", f"{code}.json")):
        out["_hasTerms"] = True
    return out


def _checked(code: str) -> str:
    if not (code.isalpha() and code.islower() and 2 <= len(code) <= 8):
        raise HTTPException(status_code=400, detail="bad language code")
    return code


def build(ctx) -> APIRouter:
    r = APIRouter(tags=["languages"])

    def _keep(response: Response, v: str) -> None:
        keep = getattr(ctx.app.state, "kept_words", None)          # the page's build is the api layer's to know
        if keep and (header := keep(v)):
            response.headers["Cache-Control"] = header

    @r.get("/api/languages")
    async def list_languages():
        """Available UI languages — scans ui/languages/*.json, so dropping a new
        file (copy en.json -> xx.json and translate) adds a language with no code change."""
        out = []
        try:
            for fn in sorted(os.listdir(_LANG_DIR)):
                if not fn.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(_LANG_DIR, fn), encoding="utf-8") as f:
                        meta = (json.load(f) or {}).get("_meta", {})
                    code = meta.get("code") or fn[:-5]
                    out.append({"code": code, "name": meta.get("name", code),
                                "nativeName": meta.get("nativeName", meta.get("name", code)),
                                "flag": meta.get("flag", "")})
                except Exception:  # noqa: BLE001
                    pass
        except FileNotFoundError:
            pass
        return {"languages": out, "default": "en"}

    @r.get("/api/languages/{code}")
    async def get_language(code: str, response: Response, v: str = "", whole: bool = False):
        """Return one language file's translation map. Asked for with the page's build (``v``) it is
        kept by the browser: the next build asks under another address. ``whole``: over the English
        words, so the page needs one answer and not two (MF-7)."""
        path = os.path.join(_LANG_DIR, f"{_checked(code)}.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="unknown language")
        try:
            with open(path, encoding="utf-8") as f:
                words = json.load(f)
            if whole and code != "en":
                words = _over_english(words, code)
            _keep(response, v)
            return words
        except Exception as e:  # noqa: BLE001
            logger.exception("language pack %s unreadable", code)
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")

    @r.get("/api/languages/{code}/terms")
    async def get_terms(code: str, response: Response, v: str = ""):
        """What the built-in templates say, in this language: names, words of values, notes and
        descriptions (terms/<code>.json, made by tools/e2e/template_labels.mjs). The page asks for it
        after its first numbers; kept by the browser as the words are (``v``)."""
        path = os.path.join(_LANG_DIR, "terms", f"{_checked(code)}.json")
        if not os.path.exists(path):
            raise HTTPException(status_code=404, detail="no template words in this language")
        try:
            with open(path, encoding="utf-8") as f:
                terms = json.load(f)
        except Exception as e:  # noqa: BLE001
            logger.exception("template words %s unreadable", code)
            raise HTTPException(status_code=500, detail=f"internal error ({type(e).__name__}) — see the server log")
        _keep(response, v)
        return terms

    return r
