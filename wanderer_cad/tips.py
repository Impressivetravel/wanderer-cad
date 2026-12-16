"""Wanderer CAD : infobulles dans la langue de l'add-on. Comme les versions localisées de Rhino et d'AutoCAD, les infobulles
(descriptions des outils, des commandes et des réglages, mode d'emploi des outils) suivent la langue choisie dans les
préférences (ou celle de Blender, avec « Follow Blender's language »). Les traductions sont dans i18n/tips_<CODE>.json :
{texte anglais: traduction}. Un texte absent garde l'anglais.

Comme les noms d'outils (core.apply_language), elles sont posées au moment de l'enregistrement de l'add-on, qui se
réenregistre quand la langue change : l'anglais d'origine reste gardé à côté, on peut changer de langue autant de fois
qu'on veut sans redémarrer Blender."""

import json
import os

_TABLES = {}
_EN_DESC = "dessin_en_desc"          # sur la classe : la description anglaise d'origine
_EN_PROPS = {}                       # (classe, nom du réglage) -> (description anglaise, éléments d'énumération anglais)
# noms de touches dans les listes déroulantes : traduits avec les infobulles, sinon la traduction de Blender en fait un
# autre mot (« Space » devient « espace » au sens d'étendue en chinois : 空间 au lieu de 空格键)
_KEY_NAMES = ("Space", "Enter", "` (backtick)")


def table(code):
    """{anglais: traduction} d'une langue ({} pour l'anglais ou une langue sans fichier)."""
    if not code or code == 'EN':
        return {}
    if code not in _TABLES:
        path = os.path.join(os.path.dirname(__file__), "i18n", f"tips_{code}.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            _TABLES[code] = {k: v for k, v in data.items() if isinstance(v, str) and v.strip()}
        except (OSError, ValueError):
            _TABLES[code] = {}
    return _TABLES[code]


def tip(text, code=None):
    """Texte d'infobulle dans la langue de l'add-on (l'anglais si la traduction manque)."""
    if not text:
        return text
    if code is None:
        from .core import lang
        code = lang()
    t = table(code)
    if not t:
        return text
    return t.get(text) or t.get(text.strip()) or text


def _translate_annotations(cls, code):
    ann = cls.__dict__.get("__annotations__", {})
    for name, deferred in ann.items():
        kw = getattr(deferred, "keywords", None)
        if not isinstance(kw, dict):
            continue
        key = (cls, name)
        if key not in _EN_PROPS:
            items = kw.get("items")
            _EN_PROPS[key] = (kw.get("description"), tuple(items) if isinstance(items, (list, tuple)) else None)
        desc_en, items_en = _EN_PROPS[key]
        if desc_en:
            kw["description"] = tip(desc_en, code)
        if items_en:
            new = []
            for it in items_en:
                if isinstance(it, tuple) and len(it) >= 3 and isinstance(it[2], str) and it[2]:
                    name = tip(it[1], code) if it[1] in _KEY_NAMES else it[1]
                    it = (it[0], name, tip(it[2], code)) + tuple(it[3:])
                new.append(it)
            kw["items"] = type(kw["items"])(new) if isinstance(kw.get("items"), list) else tuple(new)


def apply_tooltips(classes_iter, code=None):
    """Descriptions (bl_description) et descriptions des réglages des classes dans la langue choisie, avant leur
    enregistrement. Réversible : l'anglais d'origine reste gardé à côté."""
    if code is None:
        from .core import lang
        code = lang()
    for cls in classes_iter:
        if cls.__name__.startswith("DESSIN_TT_"):
            continue                 # (outils de la barre : registration._enrich_tooltips, avec leur mode d'emploi)
        try:
            if "bl_description" in cls.__dict__ or _EN_DESC in cls.__dict__:
                en = cls.__dict__.get(_EN_DESC, cls.__dict__.get("bl_description", ""))
                if en:
                    setattr(cls, _EN_DESC, en)
                    cls.bl_description = tip(en, code)
            _translate_annotations(cls, code)
        except (AttributeError, TypeError):
            continue
