"""Wanderer CAD : Styles de cote, motifs de hachure et réglages de la scène."""

import bpy
import json
import math
import numpy as np
import types
from mathutils import Matrix, Vector

from .core import GB_SNAP_FROM_ITEMS, TAU, plane_axes


# --------------------------------------------------------------------------
# Cotations
# --------------------------------------------------------------------------

COTATIONS = "Dimensions"
LEGACY_COTATIONS = "Cotations"  # ancien nom de la collection (versions françaises)


def dimension_objects(scene=None):
    """Objets de cotation de la scène, y compris ceux de l'ancienne collection « Cotations ».
    Une mise en page (Layout) a ses propres cotes, rangées dans sa collection."""
    try:
        scene = scene or bpy.context.scene
        if is_layout(scene):
            col = layout_dims_collection(scene, create=False)
            return list(col.objects) if col is not None else []
    except (AttributeError, ReferenceError, NameError):
        pass
    out = []
    for name in (COTATIONS, LEGACY_COTATIONS):
        col = bpy.data.collections.get(name)
        if col is not None:
            out += list(col.objects)
    return out


def cotation_material(color=None):
    mat = bpy.data.materials.get("Dimension")
    if mat is None:
        mat = bpy.data.materials.new("Dimension")
        try:
            mat.use_nodes = True
        except Exception:
            pass
    if color is not None:
        mat.diffuse_color = (color[0], color[1], color[2], 1.0)
        nt = getattr(mat, "node_tree", None)
        if nt is not None:
            node = nt.nodes.get("Principled BSDF")
            if node is not None:
                for name in ("Base Color", "Emission Color", "Emission"):
                    sock = node.inputs.get(name)
                    if sock is not None and sock.type == 'RGBA':
                        sock.default_value = (color[0], color[1], color[2], 1.0)
                strength = node.inputs.get("Emission Strength")
                if strength is not None:
                    strength.default_value = 1.0
    return mat


def _style_thickness(st, owner, cache):
    """Épaisseur de trait du style d'une cote."""
    name = dim_style_of(owner) if owner is not None else ""
    if not name or name == st.dim_style_current:
        return st.epaisseur_trait
    if name not in cache:
        it = dim_style_item(st, name)
        try:
            cache[name] = float(json.loads(it.data).get("epaisseur_trait", st.epaisseur_trait)) if it else st.epaisseur_trait
        except (ValueError, TypeError):
            cache[name] = st.epaisseur_trait
    return cache[name]


def _cotation_thickness_update(self, context):
    """Épaisseur des traits des cotes (chacune avec celle de son style)."""
    if _RESTYLE["busy"]:
        return
    if context is not None:
        dim_style_autosave(self)
    cache = {}
    for o in dimension_objects(self.id_data):
        try:
            owner = o if "dessin_dim" in o.keys() else o.parent
            t = _style_thickness(self, owner, cache)
            h = o.get("dessin_hauteur", 0.0)
            if o.type == 'CURVE' and "dessin_cotation" in o.keys():
                o.data.bevel_depth = 0.05 * h * t if t > 0.0 else 0.0
                o.data.bevel_resolution = 0
            elif o.type == 'FONT' and "dessin_cotation_texte" in o.keys():
                o.data.fill_mode = 'BOTH'
                o.data.bevel_depth = 0.05 * h * t if t > 0.0 else 0.0
                o.data.bevel_resolution = 0
        except (ReferenceError, RuntimeError, AttributeError, TypeError):
            continue


DIM_TABS = (('LINES', "Lines", "Dimension lines and extension lines"),
            ('SYMBOLS', "Symbols", "Arrowheads, center marks, arc length symbol, jog"),
            ('TEXT', "Text", "Text appearance, placement and alignment"),
            ('FIT', "Fit", "Overall scale, and what moves out when there is not enough room"),
            ('UNITS', "Units", "Primary units: format, precision, rounding, angles"),
            ('ALT', "Alternate", "Alternate units"),
            ('TOL', "Tolerances", "Tolerance format and values"))
_LT_ITEMS = []
_STYLE_MENU = {"items": []}


def _dim_style_menu_items(st):
    items = [(str(i), it.name, "", i) for i, it in enumerate(st.dim_styles)] or [("0", "Standard", "", 0)]
    _STYLE_MENU["items"] = items                    # (gardée en mémoire : menu dynamique)
    return items


def _lt_items():
    """Types de ligne (liste gardée en mémoire : Blender exige que la liste d'un menu dynamique reste vivante)."""
    if not _LT_ITEMS:
        from .linetypes import LINETYPES
        _LT_ITEMS.extend((k, n, d, i) for i, (k, n, d, _p) in enumerate(LINETYPES))
    return _LT_ITEMS


def _cotation_render_update(self, context):
    for o in dimension_objects(self.id_data):
        o.hide_render = not self.visible_rendu


def dim_material(color):
    """Matériau des cotes d'une couleur (rendu) : un par couleur, les styles de cote n'ont pas tous la même."""
    c = tuple(max(0.0, min(1.0, float(x))) for x in color[:3])
    name = "Dimension %02X%02X%02X" % tuple(int(round(x * 255)) for x in c)
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        try:
            mat.use_nodes = True
        except Exception:
            pass
        mat.diffuse_color = (c[0], c[1], c[2], 1.0)
        nt = getattr(mat, "node_tree", None)
        node = nt.nodes.get("Principled BSDF") if nt is not None else None
        if node is not None:
            for nm in ("Base Color", "Emission Color", "Emission"):
                sock = node.inputs.get(nm)
                if sock is not None and sock.type == 'RGBA':
                    sock.default_value = (c[0], c[1], c[2], 1.0)
            strength = node.inputs.get("Emission Strength")
            if strength is not None:
                strength.default_value = 1.0
    return mat


def dim_part_color(st, part):
    """Couleur d'une partie de cote : ligne de cote et flèches, lignes d'attache, texte."""
    if st.couleurs_separees and part == "ext":
        return tuple(st.couleur_attache)
    if st.couleurs_separees and part == "text":
        return tuple(st.couleur_texte)
    return tuple(st.couleur)


def _recolor(obj, color):
    try:
        obj.color = (color[0], color[1], color[2], 1.0)
        data = obj.data
        if data is not None and hasattr(data, "materials"):
            mat = dim_material(color)
            if len(data.materials):
                data.materials[0] = mat
            else:
                data.materials.append(mat)
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        pass


def _cotation_color_update(self, context):
    """Couleurs du style courant : les cotes de ce style sont recolorées (les autres styles gardent les leurs)."""
    if _RESTYLE["busy"]:
        return
    dim_style_autosave(self)
    cur = self.dim_style_current
    for o in list(dimension_objects(self.id_data)):
        try:
            if o.type != 'CURVE' or "dessin_dim" not in o.keys():
                continue
            if dim_style_of(o) not in ("", cur):
                continue
            _recolor(o, dim_part_color(self, "line"))
            for ch in o.children:
                part = "text" if ch.get("dessin_cotation_texte") else ch.get("dessin_cotation_part", "line")
                if part == "bg":
                    continue
                _recolor(ch, dim_part_color(self, part))
        except (ReferenceError, RuntimeError, ValueError, KeyError):
            continue


_RESTYLE = {"busy": False}
_SWAP = {}              # réglages d'une scène momentanément aux valeurs d'un autre style : {pointeur: nom du style}


def dim_style_of(obj):
    """Nom du style d'une cote posée ('' : cote d'une version plus ancienne, qui suit le style courant)."""
    try:
        return str(json.loads(obj["dessin_dim"]).get("style", "") or "")
    except (KeyError, ValueError, TypeError):
        return ""


def dim_style_item(st, name):
    for it in st.dim_styles:
        if it.name == name:
            return it
    return None


def dim_style_autosave(st):
    """Les réglages affichés sont ceux du style courant : ils y sont enregistrés à chaque changement (comme dans le
    gestionnaire de styles de cote d'un logiciel de DAO, modifier le style met à jour ses cotes)."""
    it = dim_style_item(st, st.dim_style_current) if st.dim_style_current else None
    if it is not None:
        try:
            it.data = json.dumps(dimstyle_snapshot(st))
        except (TypeError, ValueError):
            pass


class dim_style_values:
    """Contexte : les réglages de la scène prennent le temps d'un calcul les valeurs d'un autre style (celui d'une cote),
    puis reviennent. Les mises à jour (reconstruction des cotes) sont suspendues pendant ce temps."""

    def __init__(self, st, name):
        self.st, self.name, self.saved = st, name, None

    def __enter__(self):
        st = self.st
        active = _SWAP.get(st.as_pointer())
        if not self.name or (active is None and self.name == st.dim_style_current) or self.name == active:
            return st                       # (déjà les valeurs de ce style : rien à faire, même imbriqué)
        it = dim_style_item(st, self.name)
        if it is None:
            return st
        try:
            vals = json.loads(it.data)
        except (ValueError, TypeError):
            return st
        if not isinstance(vals, dict):
            return st
        self.busy = _RESTYLE["busy"]
        self.prev_active = active
        _RESTYLE["busy"] = True
        try:
            self.saved = dimstyle_snapshot(st)
            for k, v in vals.items():
                if k in DIM_STYLE_FIELDS:
                    try:
                        setattr(st, k, v)
                    except (TypeError, ValueError, AttributeError):
                        pass
            _SWAP[st.as_pointer()] = self.name
        except Exception:
            self.__exit__()
            raise
        return st

    def __exit__(self, *exc):
        if self.saved is not None:
            for k, v in self.saved.items():
                try:
                    setattr(self.st, k, v)
                except (TypeError, ValueError, AttributeError):
                    pass
            self.saved = None
            if self.prev_active is None:
                _SWAP.pop(self.st.as_pointer(), None)
            else:
                _SWAP[self.st.as_pointer()] = self.prev_active
            _RESTYLE["busy"] = self.busy
        return False


def _cotation_restyle_update(self, context):
    """Un réglage de style de cote change : il est enregistré dans le style courant, et les cotes de ce style sont
    reconstruites (les cotes des autres styles ne changent pas)."""
    if _RESTYLE["busy"]:
        return
    dim_style_autosave(self)
    _RESTYLE["busy"] = True
    try:
        ctx = bpy.context
        if self.id_data != ctx.scene:
            return          # les cotes sont reconstruites avec le style de la scène affichée : pas depuis une autre scène
        cur = self.dim_style_current
        for o in list(dimension_objects(self.id_data)):
            try:
                if o.type == 'CURVE' and "dessin_dim" in o.keys() and dim_style_of(o) in ("", cur):
                    rebuild_dimension(ctx, o)
            except (RuntimeError, ReferenceError, ValueError, TypeError, KeyError, AttributeError):
                continue
    finally:
        _RESTYLE["busy"] = False


def _update_ortho(self, context):
    if self.ortho and self.polar:
        self.polar = False


def _update_polar(self, context):
    if self.polar and self.ortho:
        self.ortho = False


def _update_linetype_scale(self, context):
    from .linetypes import _touch_layouts, lt_update_scale
    lt_update_scale(self.id_data)
    try:
        _touch_layouts(context)
    except (RuntimeError, AttributeError):
        pass


def _update_layer_sort_alpha(self, context):
    if self.layer_sort_alpha and self.layer_sort_color:
        self.layer_sort_color = False       # un seul rangement à la fois


def _update_layer_sort_color(self, context):
    if self.layer_sort_color and self.layer_sort_alpha:
        self.layer_sort_alpha = False


DIM_STYLE_FIELDS = ("taille_texte", "ecart_texte", "position_texte", "prolongement", "decalage", "fleche_style", "fleche_taille",
                    "unite_cote", "decimales", "supprimer_zeros", "unite", "prefixe", "suffixe", "echelle_cote",
                    "masquer_attache1", "masquer_attache2", "attache_fixe", "longueur_attache",
                    # lignes
                    "couleur", "epaisseur_trait", "couleurs_separees", "couleur_attache", "couleur_texte",
                    "type_ligne_cote", "type_ligne_attache", "masquer_cote1", "masquer_cote2", "depassement_cote",
                    "espacement_base",
                    # symboles et flèches
                    "fleche_style2", "marque_centre", "taille_centre", "symbole_arc", "angle_brisure",
                    # texte et ajustement
                    "police", "fond_texte", "couleur_fond", "alignement_texte", "ajustement",
                    # unités principales
                    "arrondi", "facteur_mesure", "supprimer_zeros_tete", "separateur", "format_angle", "decimales_angle",
                    # unités secondaires
                    "unites_alt", "unite_alt", "decimales_alt", "arrondi_alt", "position_alt",
                    # tolérances
                    "tolerance", "tol_plus", "tol_moins", "decimales_tol")


def dim_text_height(st):
    """Hauteur du texte des cotes (unités Blender) : hauteur réglée x échelle globale ; 0 = automatique (à l'écran)."""
    if st.taille_texte <= 0.0:
        return 0.0
    return st.taille_texte * (st.echelle_cote if st.echelle_cote > 0.0 else 1.0)
DIM_STYLE_DEFAULTS = (
    ("Standard", {"fleche_style": 'FLECHE', "fleche_taille": 0.8, "position_texte": 'AU_DESSUS', "ecart_texte": 0.3,
                  "prolongement": 0.5, "decalage": 0.25, "decimales": 2, "supprimer_zeros": False}),
    ("Architecture (ticks)", {"fleche_style": 'TRAIT', "fleche_taille": 0.7, "position_texte": 'AU_DESSUS', "ecart_texte": 0.3,
                              "prolongement": 0.8, "decalage": 0.4, "decimales": 0, "supprimer_zeros": True}),
    ("Mechanical (closed arrows)", {"fleche_style": 'FERME', "fleche_taille": 1.0, "position_texte": 'CENTRE', "ecart_texte": 0.3,
                                    "prolongement": 0.5, "decalage": 0.25, "decimales": 2, "supprimer_zeros": False}),
)


def dimstyle_apply(st, name_or_item):
    """Reporte les réglages d'un style de cotation sur les réglages courants."""
    try:
        data = json.loads(name_or_item.data)
    except (ValueError, AttributeError, TypeError):
        return
    if not isinstance(data, dict):
        return
    for k, v in data.items():
        try:
            setattr(st, k, v)
        except (TypeError, ValueError, AttributeError):
            pass


def dimstyle_snapshot(st):
    out = {}
    for k in DIM_STYLE_FIELDS:
        try:
            v = getattr(st, k)
        except AttributeError:
            continue
        if not isinstance(v, (str, int, float, bool)):
            try:
                v = [float(x) for x in v]          # couleurs
            except TypeError:
                continue
        out[k] = v
    return out


def _dimstyle_index_update(self, context):
    """Choisir un style : il devient le style des nouvelles cotes (les cotes posées gardent le leur)."""
    try:
        item = self.dim_styles[self.dim_style_index]
    except (IndexError, KeyError):
        return
    if item.name == self.dim_style_current:
        return
    _dim_styles_stamp(self)                 # cotes d'une version plus ancienne : elles gardent le style qu'elles avaient
    dim_style_autosave(self)
    busy = _RESTYLE["busy"]
    _RESTYLE["busy"] = True
    try:
        dimstyle_apply(self, item)
    finally:
        _RESTYLE["busy"] = busy
    self.dim_style_current = item.name


def _dim_styles_stamp(st, force=False):
    """Les cotes sans style (posées avant les styles par cote) reçoivent le style courant, qui est créé au besoin avec
    les réglages actuels : leur aspect ne change pas."""
    scene = st.id_data
    loose = []
    for o in dimension_objects(scene):
        try:
            if o.type == 'CURVE' and "dessin_dim" in o.keys() and not dim_style_of(o):
                loose.append(o)
        except (ReferenceError, RuntimeError):
            continue
    name = st.dim_style_current
    it = dim_style_item(st, name) if name else None
    if it is None and not loose and not force:
        return
    if it is None:
        snap = dimstyle_snapshot(st)
        it = _style_matching(st, snap)
        if it is None:
            it = st.dim_styles.add()
            it.name = _unique_style_name(st, "Current")
            it.data = json.dumps(snap)
        st.dim_style_current = it.name
    for o in loose:
        try:
            data = json.loads(o["dessin_dim"])
            data["style"] = it.name
            o["dessin_dim"] = json.dumps(data)
        except (KeyError, ValueError, TypeError):
            continue


def _same(a, b):
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(a)))
        except (TypeError, ValueError):
            return False
    return a == b


def _style_matching(st, snap):
    for it in st.dim_styles:
        try:
            vals = json.loads(it.data)
        except (ValueError, TypeError):
            continue
        if all(_same(vals.get(k, snap[k]), snap[k]) for k in snap):
            return it
    return None


def _unique_style_name(st, base):
    names = {it.name for it in st.dim_styles}
    if base not in names:
        return base
    k = 2
    while f"{base} ({k})" in names:
        k += 1
    return f"{base} ({k})"


def dim_style_rename(st, old, new):
    """Un style renommé : ses cotes suivent le nouveau nom."""
    if not old or old == new:
        return
    for o in dimension_objects(st.id_data):
        try:
            if o.type == 'CURVE' and "dessin_dim" in o.keys() and dim_style_of(o) == old:
                data = json.loads(o["dessin_dim"])
                data["style"] = new
                o["dessin_dim"] = json.dumps(data)
        except (KeyError, ValueError, TypeError, ReferenceError):
            continue
    if st.dim_style_current == old:
        st.dim_style_current = new


def ensure_dim_styles(st):
    """Styles de cotation prêts à l'emploi (créés une fois, dans une scène qui n'en a pas), et style courant : celui des
    réglages affichés (les cotes sans style le reçoivent)."""
    if not len(st.dim_styles):
        base = dimstyle_snapshot(st)
        for name, vals in DIM_STYLE_DEFAULTS:
            it = st.dim_styles.add()
            it.name = name
            d = dict(base)
            d.update(vals)
            it.data = json.dumps(d)
    for it in st.dim_styles:
        if "prev_name" not in it.keys():
            it["prev_name"] = it.name
    _dim_styles_migrate(st)
    if not st.dim_style_current or dim_style_item(st, st.dim_style_current) is None:
        _dim_styles_stamp(st, force=True)
        names = [it.name for it in st.dim_styles]
        if st.dim_style_current in names and st.dim_style_index != names.index(st.dim_style_current):
            busy = _RESTYLE["busy"]
            _RESTYLE["busy"] = True
            try:
                st["dim_style_index"] = names.index(st.dim_style_current)      # (sans appliquer : c'est déjà lui)
            finally:
                _RESTYLE["busy"] = busy


def _dim_styles_migrate(st):
    """Fichier d'une version plus ancienne : ses cotes gardent leur aspect. L'ajustement (texte et flèches sortis quand
    la place manque) n'existait pas : ses styles, et les réglages affichés s'il y a déjà des cotes, restent « dedans »."""
    try:
        sc = st.id_data
        defaults = style_field_defaults(st)
        snap = dimstyle_snapshot(st)
        for it in st.dim_styles:              # styles enregistrés par une version plus ancienne : réglages manquants
            try:
                vals = json.loads(it.data)
            except (ValueError, TypeError):
                vals = {}
            if not isinstance(vals, dict):
                vals = {}
            missing = [k for k in DIM_STYLE_FIELDS if k not in vals]
            if not missing:
                continue
            for k in missing:
                if k in ("couleur", "epaisseur_trait"):
                    vals[k] = snap.get(k, defaults.get(k))       # (réglages communs à toutes les cotes avant)
                elif k == "ajustement":
                    vals[k] = 'KEEP'
                elif k in defaults:
                    vals[k] = defaults[k]
            it.data = json.dumps(vals)
        if sc.get("wd_dim_v3"):
            return
        has_dims = any(o.type == 'CURVE' and "dessin_dim" in o.keys() for o in dimension_objects(sc))
        if has_dims:
            busy = _RESTYLE["busy"]
            _RESTYLE["busy"] = True
            try:
                st.ajustement = 'KEEP'
            finally:
                _RESTYLE["busy"] = busy
        sc["wd_dim_v3"] = 1
    except (AttributeError, ReferenceError, TypeError):
        pass


def style_field_defaults(st):
    """Valeurs par défaut des réglages de style de cote."""
    out = {}
    for k in DIM_STYLE_FIELDS:
        try:
            pr = st.bl_rna.properties[k]
        except KeyError:
            continue
        if getattr(pr, "is_array", False):
            out[k] = [float(x) for x in pr.default_array]
        elif pr.type == 'ENUM':
            out[k] = pr.default if pr.default else getattr(st, k)
        else:
            out[k] = pr.default
    return out


def current_dim_style(st):
    """Nom du style des nouvelles cotes."""
    if not st.dim_style_current:
        try:
            ensure_dim_styles(st)
        except (AttributeError, RuntimeError, TypeError):
            pass
    return st.dim_style_current


# --------------------------------------------------------------------------
# Hachures (Hatch de Rhino) : motifs, réglages par objet
# --------------------------------------------------------------------------

# Familles de lignes d'un motif, en unités de motif (1 = pas de base) :
# (angle°, décalage le long, décalage perpendiculaire, glissement le long par ligne, écart entre lignes, tirets)
# tirets : longueurs > 0 tracées, < 0 vides (vide = ligne continue)
from .hatch_patterns import HATCH_PATTERNS, HATCH_PATTERN_ITEMS, pattern_items  # noqa: E402,F401
_HATCH_EDIT = {"busy": False}


def _hatch_prop_update(self, context):
    """Motif, échelle ou rotation d'une hachure changé : elle est reconstruite, ainsi que les autres hachures
    sélectionnées (comme le panneau Propriétés de Rhino, qui modifie toute la sélection)."""
    if _HATCH_EDIT["busy"]:
        return
    obj = self.id_data
    _HATCH_EDIT["busy"] = True
    try:
        targets = [obj]
        try:
            for o in bpy.context.selected_objects:
                if o is not obj and is_hatch(o):
                    o.dessin_hatch.pattern = self.pattern
                    o.dessin_hatch.scale = self.scale
                    o.dessin_hatch.rotation = self.rotation
                    targets.append(o)
        except (AttributeError, RuntimeError, ReferenceError, TypeError):
            pass
        for o in targets:
            try:
                rebuild_hatch(o)
            except HatchTooDense:
                pass
            except (RuntimeError, ReferenceError, ValueError, TypeError, KeyError, AttributeError):
                pass
        # le dernier motif choisi devient celui des prochaines hachures (comme AutoCAD)
        try:
            st = bpy.context.scene.dessin
            if st.hatch_pattern != self.pattern:
                st.hatch_pattern = self.pattern
            st.hatch_scale, st.hatch_rotation = self.scale, self.rotation
        except (AttributeError, RuntimeError, ReferenceError, TypeError):
            pass
    finally:
        _HATCH_EDIT["busy"] = False



def _redraw_bars():
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == 'VIEW_3D':
                    area.tag_redraw()
    except (AttributeError, RuntimeError, ReferenceError):
        pass


class DESSIN_PG_hatch(bpy.types.PropertyGroup):
    pattern: bpy.props.EnumProperty(name="Pattern", items=pattern_items, default=1, update=_hatch_prop_update,
                                    description="Hatch pattern")
    scale: bpy.props.FloatProperty(name="Scale", default=1.0, min=0.01, soft_max=20.0, update=_hatch_prop_update,
                                   description="Pattern scale (1 = spacing chosen when the hatch was created)")
    rotation: bpy.props.FloatProperty(name="Rotation", default=0.0, subtype='ANGLE', update=_hatch_prop_update,
                                      description="Pattern rotation")


_DIM_EDIT = {"busy": False}


def dim_owner(obj):
    """La cote (courbe portant sa définition) d'un objet : elle-même, ou le parent d'un texte de cote."""
    try:
        if obj is None:
            return None
        if ("dessin_cotation_texte" in obj.keys() or "dessin_cotation_part" in obj.keys()) and obj.parent is not None:
            obj = obj.parent
        if obj is not None and obj.type == 'CURVE' and "dessin_dim" in obj.keys():
            return obj
    except ReferenceError:
        pass
    return None


_DIM_TXT = {}


def dim_text_flush():
    """Applique les textes de cotes saisis (reconstruction des cotes concernées). Appelé par un minuteur juste après la
    saisie ; les tests peuvent l'appeler directement."""
    pending = dict(_DIM_TXT)
    _DIM_TXT.clear()
    for name, text in pending.items():
        obj = bpy.data.objects.get(name)
        if obj is None or "dessin_dim" not in obj.keys():
            continue
        try:
            data = json.loads(obj["dessin_dim"])
            data["txt"] = text
            obj["dessin_dim"] = json.dumps(data)
            new = rebuild_dimension(bpy.context, obj)
            if new:
                try:
                    bpy.context.view_layer.objects.active = new
                    new.select_set(True)
                except (RuntimeError, ReferenceError, AttributeError):
                    pass
        except (KeyError, ValueError, RuntimeError, ReferenceError, TypeError, AttributeError):
            pass
    return None


def _dim_text_update(self, context):
    """Texte personnalisé d'une cote (<> = valeur mesurée) : la cote est reconstruite avec ce texte. Après coup (minuteur) :
    reconstruire remplace l'objet même dont Blender est en train d'écrire le champ (objet libéré sous ses pieds)."""
    if _DIM_EDIT["busy"]:
        return
    first = not _DIM_TXT
    _DIM_TXT[self.id_data.name] = self.text
    if first:
        bpy.app.timers.register(dim_text_flush, first_interval=0.0)


def _dim_value_get(self):
    try:
        data = json.loads(self.id_data["dessin_dim"])
        if dim_cls(data) != "dessin.cotation":
            return 0.0
        from .param_shapes import dim_measure
        return float(dim_measure(data))
    except (KeyError, ValueError, TypeError, ImportError):
        return 0.0


def _dim_value_set(self, value):
    """Cote pilotante : la forme paramétrique mesurée change pour que la cote prenne cette valeur (après coup : la cote
    est reconstruite, elle ne peut pas l'être pendant que Blender écrit sa propre valeur)."""
    name = self.id_data.name

    def run():
        from .param_shapes import drive_dimension
        o = bpy.data.objects.get(name)
        if o is not None:
            msg = drive_dimension(o, float(value))
            if msg:
                try:
                    from .cplane import cmd_log
                    cmd_log("Dimension: " + msg)
                except ImportError:
                    print("Dimension:", msg)
        return None
    bpy.app.timers.register(run, first_interval=0.0)


def _dim_style_items(self, context):
    try:
        st = context.scene.dessin
        items = [(it.name, it.name, "") for it in st.dim_styles]
    except AttributeError:
        items = []
    _STYLE_MENU["dim"] = items or [("", "(none)", "")]
    return _STYLE_MENU["dim"]


def _dim_style_get(self):
    try:
        name = dim_style_of(self.id_data)
        names = [it.name for it in bpy.context.scene.dessin.dim_styles]
        return names.index(name) if name in names else 0
    except (AttributeError, ValueError):
        return 0


def _dim_style_set(self, value):
    try:
        names = [it.name for it in bpy.context.scene.dessin.dim_styles]
        name = names[int(value)]
    except (AttributeError, IndexError, ValueError, TypeError):
        return
    obj_name = self.id_data.name

    def run():
        o = bpy.data.objects.get(obj_name)
        if o is None or "dessin_dim" not in o.keys():
            return None
        try:
            data = json.loads(o["dessin_dim"])
            data["style"] = name
            o["dessin_dim"] = json.dumps(data)
            new = rebuild_dimension(bpy.context, o)
            if new:
                bpy.context.view_layer.objects.active = new
                new.select_set(True)
        except (KeyError, ValueError, RuntimeError, ReferenceError, AttributeError):
            pass
        return None
    bpy.app.timers.register(run, first_interval=0.0)        # (reconstruire remplace l'objet dont on écrit le réglage)


class DESSIN_PG_dim(bpy.types.PropertyGroup):
    style: bpy.props.EnumProperty(name="Dimension style", items=_dim_style_items, get=_dim_style_get, set=_dim_style_set,
                                  description="Dimension style of this dimension")
    text: bpy.props.StringProperty(name="Text", default="", update=_dim_text_update,
                                   description="Text of the dimension: <> is the measured value (e.g. 4x <> or <> TYP). Empty: the value only")
    value: bpy.props.FloatProperty(name="Value", subtype='DISTANCE', unit='LENGTH', min=0.0, get=_dim_value_get, set=_dim_value_set,
                                   description="Measured length. On the points of a parametric shape (rectangle, circle, polygon, "
                                               "ellipse), typing a value changes the shape: the dimension drives it")


def _dimstyle_name_update(self, context):
    """Un style renommé : ses cotes suivent (l'ancien nom est gardé à côté du nom)."""
    old = self.get("prev_name", "")
    new = self.name.strip()
    try:
        st = self.id_data.dessin
        others = {it.name for it in st.dim_styles if it.as_pointer() != self.as_pointer()}
    except (AttributeError, ReferenceError):
        others = set()
    if not new or new in others:            # nom vide ou déjà pris : l'ancien nom, ou un nom unique
        if not new and old:
            new = old
        else:
            base, k = new or "Style", 2
            while f"{base} ({k})" in others:
                k += 1
            new = f"{base} ({k})" if (new or "Style") in others else (new or "Style")
    if new != self.name:
        self["prev_name"] = new
        self.name = new                     # (rappelle cette fonction : prev_name est déjà le nouveau nom)
        if old and old != new:
            dim_style_rename(self.id_data.dessin, old, new)
        return
    self["prev_name"] = new
    try:
        st = self.id_data.dessin
        if old and old != new:
            dim_style_rename(st, old, new)
    except (AttributeError, ReferenceError):
        pass


class DESSIN_PG_dimstyle(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty(name="Name", default="Style", update=_dimstyle_name_update,
                                   description="Name of the dimension style (its dimensions follow a new name)")
    data: bpy.props.StringProperty(default="{}")


class DESSIN_PG_layerstate(bpy.types.PropertyGroup):
    data: bpy.props.StringProperty()


class DESSIN_PG_settings(bpy.types.PropertyGroup):
    tool_search: bpy.props.StringProperty(name="Search", default="", options={'TEXTEDIT_UPDATE'},
                                         description="Shows only the tools whose name or command alias contains this text")
    layer_states: bpy.props.CollectionProperty(type=DESSIN_PG_layerstate)
    layer_state_name: bpy.props.StringProperty(name="Name", default="", description="Name of the layer state to save")
    layer_col_exclude: bpy.props.BoolProperty(name="Exclude", default=True, description="Column: exclude the layer from the view layer")
    layer_col_select: bpy.props.BoolProperty(name="Selectable", default=True, description="Column: layer objects can be selected (off: locked)")
    layer_col_hide: bpy.props.BoolProperty(name="Hide in viewport", default=True, description="Column: hide the layer in the 3D views (eye)")
    layer_col_viewport: bpy.props.BoolProperty(name="Disable in viewports", default=True, description="Column: disable the layer in all viewports (monitor)")
    layer_col_render: bpy.props.BoolProperty(name="Disable in renders", default=True, description="Column: disable the layer in renders (camera)")
    layer_col_holdout: bpy.props.BoolProperty(name="Holdout", default=False, description="Column: holdout")
    layer_col_indirect: bpy.props.BoolProperty(name="Indirect only", default=False, description="Column: indirect only")
    layer_sort_alpha: bpy.props.BoolProperty(name="Sort Alphabetically", default=False, update=_update_layer_sort_alpha,
                                             description="Sorts the layers by name instead of keeping your own order")
    layer_sort_color: bpy.props.BoolProperty(name="Sort by Color", default=False, update=_update_layer_sort_color,
                                             description="Sorts the layers by color, around the color wheel (red, orange, yellow, "
                                                         "green, blue, purple), then grays from light to dark, then the layers "
                                                         "without a color. Layers of the same color keep your own order")
    match_layer: bpy.props.BoolProperty(name="Layer", default=True, description="Match Properties: copies the layer")
    match_color: bpy.props.BoolProperty(name="Color", default=True, description="Match Properties: copies the color (or «color of the layer»)")
    match_linetype: bpy.props.BoolProperty(name="Linetype", default=True, description="Match Properties: copies the linetype of a curve")
    match_print: bpy.props.BoolProperty(name="Print width", default=True, description="Match Properties: copies the print width")
    match_material: bpy.props.BoolProperty(name="Material", default=True, description="Match Properties: copies the materials")
    match_text: bpy.props.BoolProperty(name="Text", default=True, description="Match Properties: text to text, copies the size, font and alignment")
    match_hatch: bpy.props.BoolProperty(name="Hatch", default=True, description="Match Properties: hatch to hatch, copies the pattern, scale and rotation")
    match_modifiers: bpy.props.BoolProperty(name="Modifiers", default=True, description="Match Properties: copies the modifiers (thickness, fillet, array, boolean...) when the source has some; the target's own modifiers are replaced")
    linetype_scale: bpy.props.FloatProperty(
        name="Linetype Scale", default=50.0, min=1.0, max=100000.0, soft_max=1000.0, precision=0,
        update=_update_linetype_scale,
        description="Size of the dashes in the 3D views: drawn as printed at 1:N (at 50, a 6 mm dash is 30 cm long). "
                    "The layouts print them at their real size in millimetres, whatever the scale of the viewport")
    layer_sync_select: bpy.props.BoolProperty(name="Sync Selection", default=True, description="Clicking a layer selects its objects in the 3D view")
    layer_widths: bpy.props.StringProperty(default="{}", options={'HIDDEN'},
                                           description="Widths of the columns of the layer list (JSON, in UI units)")
    layer_list_rows: bpy.props.IntProperty(
        name="Rows", default=25, min=5, max=400,
        description="Height of the layer list, in rows: beyond it, the list scrolls (drag the grip under the list to change it)")
    layer_list_scroll: bpy.props.FloatProperty(
        name="Scroll", default=0.0, min=0.0, max=1.0, subtype='FACTOR',
        description="Position in the layer list (drag, or use the arrows)")
    layer_show_objects: bpy.props.BoolProperty(name="Objects", default=False, description="Lists the objects under each layer (limited to 300 rows)")
    layer_search: bpy.props.StringProperty(name="Name", default="", options={'TEXTEDIT_UPDATE'}, description="Shows only the layers whose name contains this text")
    layer_search_exact: bpy.props.BoolProperty(name="Exact Match", default=False)
    layer_search_case: bpy.props.BoolProperty(name="Case Sensitive", default=False)
    # --- apparence
    couleur: bpy.props.FloatVectorProperty(
        name="Color", subtype='COLOR', size=3, min=0.0, max=1.0, default=(0.1, 0.6, 1.0),
        update=_cotation_color_update,
        description="Color of the dimension lines, arrowheads and text (also updates the dimensions of this style)")
    epaisseur_trait: bpy.props.FloatProperty(
        name="Line thickness", default=0.0, min=0.0, soft_max=5.0, update=_cotation_thickness_update,
        description="Line thickness multiplier (0 = single wire, no thickness: this is what keeps dimensions out of renders)")
    subd_faces: bpy.props.IntProperty(
        name="SubD faces", default=2, min=1, max=8,
        description="SubD primitives: number of faces along each side of the control cage (like the face counts of SubDBox)")
    subd_radius: bpy.props.FloatProperty(
        name="Pipe radius", default=0.0, min=0.0, unit='LENGTH',
        description="MultiPipe: radius of the pipes (0: automatic, 4 % of the size of the curves)")
    sortie_formes: bpy.props.EnumProperty(
        name="Shapes as", default='CURVE',
        items=(('MESH', "Mesh (edges)", "Rectangles, circles, ellipses, polygons, arcs and polylines are created as mesh edges"),
               ('FACE', "Mesh (face)", "Closed shapes are created as a mesh with a filled face"),
               ('CURVE', "Curve", "Shapes are created as curve objects")),
        description="Type of object created by the 2D drawing tools")
    trim_mode: bpy.props.EnumProperty(
        name="Trim cut", default='FENCE',
        items=(('FENCE', "Fence", "Drag a straight line: every part it crosses is trimmed (F)"),
               ('CROSSING', "Crossing", "Drag a box: every part it touches is trimmed (C)")),
        description="How the Trim tool cuts when you drag: with a fence line or with a crossing box. Clicking a single part always works")
    auto_cplane: bpy.props.BoolProperty(
        name="Auto CPlane", default=False,
        description="The construction plane follows the planar object (Object mode) or the planar faces (Edit mode) you select, so you can draw on them")
    show_bars: bpy.props.BoolProperty(
        name="Wanderer bars", default=True, update=lambda self, ctx: _redraw_bars(),
        description="Show or hide the three Wanderer bars at the bottom of the 3D view: view tabs, command line and modes "
                    "(Grid Snap, Ortho, OSnap...). Hidden, the command line comes back while you type a command")
    auto_cplane_hover: bpy.props.BoolProperty(
        name="Face under the cursor", default=True,
        description="Auto CPlane: while a drawing tool waits for its first point, the construction plane sits on the flat face "
                    "under the cursor, so you draw on the object instead of behind it")
    auto_cplane_sticky: bpy.props.BoolProperty(
        name="Sticky", default=False,
        description="Auto CPlane: the plane stays on the last planar selection when you select something that is not planar (otherwise it goes back to the ground plane)")
    gumball: bpy.props.BoolProperty(
        name="Show Gizmo", default=True,
        description="Show the move / rotate / scale handles on the selection (objects, or vertices / edges / faces in Edit mode) when no drawing tool is active")
    offset_surf_dist: bpy.props.FloatProperty(
        name="Distance", default=0.1, min=0.0, subtype='DISTANCE', unit='LENGTH',
        description="Offset Surface: distance of the offset (remembered between uses)")
    offset_surf_solid: bpy.props.BoolProperty(
        name="Solid", default=False, description="Offset Surface: close the offset into a solid (walls on the free edges)")
    offset_surf_both: bpy.props.BoolProperty(
        name="Both sides", default=False,
        description="Offset Surface: offset on both sides of the surface (two surfaces, or one solid centered on the surface when Solid is on)")
    offset_surf_delete: bpy.props.BoolProperty(
        name="Delete input", default=False, description="Offset Surface: delete the original surface after the offset")
    gumball_drag: bpy.props.EnumProperty(
        name="Gizmo dragging", default='SMOOTH',
        items=(('SNAPPY', "Snappy Dragging", "Moving with an arrow snaps to the object snaps (End, Mid, Cen...) under the cursor"),
               ('SMOOTH', "Smooth Dragging", "Moving with an arrow follows the mouse freely")),
        description="How the Gizmo arrows move the selection")
    gumball_snap_from: bpy.props.EnumProperty(
        name="Snap from", default='CLOSEST', items=GB_SNAP_FROM_ITEMS,
        description="Snappy Dragging: the point of the selection that lands on the snapped point")
    gumball_snap_from_set: bpy.props.BoolProperty(default=False)   # choisi dans ce fichier ; sinon la préférence
    gumball_autoreset: bpy.props.BoolProperty(
        name="AutoReset Gizmo", default=False,
        description="The Gizmo goes back to the center of the selection each time the selection changes")
    gumball_pivot_on: bpy.props.BoolProperty(default=False)
    gumball_pivot: bpy.props.FloatVectorProperty(size=3, subtype='XYZ', default=(0.0, 0.0, 0.0))
    gumball_size: bpy.props.FloatProperty(
        name="Gizmo size", default=100.0, min=20.0, max=300.0, subtype='PERCENTAGE',
        description="Size of the Gizmo handles (100% = default; lower it on high-resolution screens if the handles look too big)")
    osnap_end: bpy.props.BoolProperty(name="End", default=True, description="End points of curves, polylines and open edges")
    osnap_near: bpy.props.BoolProperty(name="Near", default=True, description="Nearest point on an edge or curve")
    osnap_point: bpy.props.BoolProperty(name="Point", default=True, description="Empties, loose vertices and the world origin")
    osnap_mid: bpy.props.BoolProperty(name="Mid", default=True, description="Middle of edges and curve segments")
    osnap_cen: bpy.props.BoolProperty(name="Cen", default=True, description="Centers of circles, arcs, ellipses and polygons")
    osnap_int: bpy.props.BoolProperty(name="Int", default=True, description="Intersection of two edges or curves")
    osnap_perp: bpy.props.BoolProperty(name="Perp", default=False, description="Perpendicular to an edge from the last point picked")
    osnap_tan: bpy.props.BoolProperty(name="Tan", default=False, description="Tangent to a circle or arc from the last point picked. Line / Polyline: Tan on a first circle, then Tan on a second one, gives the exact common tangent")
    osnap_quad: bpy.props.BoolProperty(name="Quad", default=True, description="Quadrant points (0, 90, 180, 270 degrees) of circles and arcs")
    osnap_knot: bpy.props.BoolProperty(name="Knot", default=False, description="Control points and handles of curves")
    osnap_vertex: bpy.props.BoolProperty(name="Vertex", default=True, description="Vertices of meshes that have faces")
    osnap_project: bpy.props.BoolProperty(
        name="Project", default=False,
        description="Snapped points are projected onto the construction plane, so everything stays in the same plane")
    osnap_disable: bpy.props.BoolProperty(name="Disable", default=False, description="Turns every object snap off (F3 while drawing)",
                                          update=lambda self, context: _update_cursor(self, context))
    grid_snap: bpy.props.BoolProperty(
        name="Grid Snap", default=False,
        description="The cursor snaps to the grid of the construction plane, every snap spacing (F9 while drawing). "
                    "Object snaps and typed coordinates still win")
    grid_snap_step: bpy.props.FloatProperty(
        name="Snap Spacing", default=0.1, min=1e-9, precision=6,
        description="Spacing of the Grid Snap points, as a real length in metres (0.1 = 10 cm). "
                    "The Grid Snap menu shows and sets it in the unit of the scene")
    ortho: bpy.props.BoolProperty(
        name="Ortho", default=False, update=_update_ortho,
        description="Constrains the cursor to the horizontal and vertical directions of the construction plane (F8). Object snaps still win")
    polar: bpy.props.BoolProperty(
        name="Polar", default=False, update=_update_polar,
        description="The cursor snaps to angles that are multiples of the polar increment, with a guide line (F10). Object snaps still win")
    polar_angle: bpy.props.EnumProperty(
        name="Polar increment", default='45',
        items=(('5', "5°", ""), ('10', "10°", ""), ('15', "15°", ""), ('22.5', "22.5°", ""),
               ('30', "30°", ""), ('45', "45°", ""), ('90', "90°", "")),
        description="Angle between two polar guide lines")
    group_select: bpy.props.BoolProperty(
        name="Select whole group on click", default=True,
        description="Clicking an object that belongs to a group selects the entire group")
    visible_rendu: bpy.props.BoolProperty(
        name="Visible in render", default=False, update=_cotation_render_update,
        description="Dimensions (lines and text) appear in renders")
    # --- texte
    taille_texte: bpy.props.FloatProperty(
        name="Text height", default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH',
        description="Text height (0 = automatic: about 18 pixels on screen at drawing time)", update=_cotation_restyle_update)
    ecart_texte: bpy.props.FloatProperty(
        name="Text gap", default=0.3, min=0.0, soft_max=2.0,
        description="Distance between the text and the dimension line (in text heights)", update=_cotation_restyle_update)
    position_texte: bpy.props.EnumProperty(
        name="Text position", default='AU_DESSUS',
        items=(('AU_DESSUS', "Above the line", ""), ('CENTRE', "In the line", "")), update=_cotation_restyle_update)
    # --- lignes et flèches
    prolongement: bpy.props.FloatProperty(
        name="Extension line overshoot", default=0.5, min=0.0, soft_max=3.0,
        description="Extension lines past the dimension line (in text heights)", update=_cotation_restyle_update)
    decalage: bpy.props.FloatProperty(
        name="Extension line offset", default=0.25, min=0.0, soft_max=3.0,
        description="Gap between the measured point and the start of the extension line (in text heights)", update=_cotation_restyle_update)
    fleche_style: bpy.props.EnumProperty(
        name="Arrowheads", default='FLECHE',
        items=(('FLECHE', "Open arrow", ""), ('TRAIT', "Oblique tick", ""), ('FERME', "Closed arrow", ""),
               ('POINT', "Dot", ""), ('AUCUN', "None", "")), update=_cotation_restyle_update)
    fleche_taille: bpy.props.FloatProperty(
        name="Arrowhead size", default=0.8, min=0.0, soft_max=4.0,
        description="Size of arrows / ticks (in text heights)", update=_cotation_restyle_update)
    masquer_attache1: bpy.props.BoolProperty(
        name="Hide extension line 1", default=False, update=_cotation_restyle_update,
        description="Hides the extension line on the side of the first measured point")
    masquer_attache2: bpy.props.BoolProperty(
        name="Hide extension line 2", default=False, update=_cotation_restyle_update,
        description="Hides the extension line on the side of the second measured point")
    attache_fixe: bpy.props.BoolProperty(
        name="Fixed-length extension lines", default=False, update=_cotation_restyle_update,
        description="Extension lines keep the same length from the dimension line, however far the measured points are")
    longueur_attache: bpy.props.FloatProperty(
        name="Length", default=1.0, min=0.0, soft_max=10.0, update=_cotation_restyle_update,
        description="Length of the fixed-length extension lines, from the dimension line (in text heights)")
    echelle_cote: bpy.props.FloatProperty(
        name="Overall scale", default=1.0, min=0.0001, soft_max=500.0, update=_cotation_restyle_update,
        description="Multiplies all the sizes of the dimensions (text, arrowheads, gaps, offsets). Type the sizes as printed, "
                    "and the drawing scale here (50 for a 1:50 drawing)")
    # --- unités et format
    unite_cote: bpy.props.EnumProperty(
        name="Unit", default='CENTIMETERS',
        items=(('SCENE', "Scene default", "Unit of the scene (Imperial scenes: feet and inches, 10' - 6 1/2\")"),
               ('MILLIMETERS', "Millimeters", ""), ('CENTIMETERS', "Centimeters", ""), ('METERS', "Meters", ""),
               ('FEET', "Feet and inches", "Architectural: 10' - 6 1/2\" (fractions of an inch)"),
               ('INCHES', "Inches", "Inches with fractions: 126 1/2\"")), update=_cotation_restyle_update)
    decimales: bpy.props.IntProperty(name="Resolution (decimals)", default=2, min=0, max=6, update=_cotation_restyle_update,
                                     description="Decimals; feet and inches: 0 = 1\", 1 = 1/2\", 2 = 1/4\", 3 = 1/8\", "
                                                 "4 = 1/16\", 5 = 1/32\", 6 = 1/64\"")
    supprimer_zeros: bpy.props.BoolProperty(name="Remove trailing zeros", default=False, update=_cotation_restyle_update)
    unite: bpy.props.BoolProperty(name="Show unit", default=False, update=_cotation_restyle_update)
    prefixe: bpy.props.StringProperty(name="Prefix", default="", update=_cotation_restyle_update)
    suffixe: bpy.props.StringProperty(name="Suffix", default="", update=_cotation_restyle_update)
    # --- lignes (comme l'onglet Lignes d'un style de cote)
    couleurs_separees: bpy.props.BoolProperty(
        name="Separate colors", default=False, update=_cotation_restyle_update,
        description="Gives the extension lines and the text their own colors (off: the whole dimension has the dimension color)")
    couleur_attache: bpy.props.FloatVectorProperty(
        name="Extension lines", subtype='COLOR', size=3, min=0.0, max=1.0, default=(0.1, 0.6, 1.0),
        update=_cotation_color_update, description="Color of the extension lines")
    couleur_texte: bpy.props.FloatVectorProperty(
        name="Text", subtype='COLOR', size=3, min=0.0, max=1.0, default=(0.1, 0.6, 1.0),
        update=_cotation_color_update, description="Color of the dimension text")
    type_ligne_cote: bpy.props.EnumProperty(
        name="Dimension line type", items=lambda self, context: _lt_items(), default=0, update=_cotation_restyle_update,
        description="Linetype of the dimension lines (dashes drawn as printed, at the linetype scale of the scene)")
    type_ligne_attache: bpy.props.EnumProperty(
        name="Extension line type", items=lambda self, context: _lt_items(), default=0, update=_cotation_restyle_update,
        description="Linetype of the extension lines (dashes drawn as printed, at the linetype scale of the scene)")
    masquer_cote1: bpy.props.BoolProperty(
        name="Hide dimension line 1", default=False, update=_cotation_restyle_update,
        description="Hides the half of the dimension line, and its arrowhead, on the side of the first measured point")
    masquer_cote2: bpy.props.BoolProperty(
        name="Hide dimension line 2", default=False, update=_cotation_restyle_update,
        description="Hides the half of the dimension line, and its arrowhead, on the side of the second measured point")
    depassement_cote: bpy.props.FloatProperty(
        name="Extend beyond ticks", default=0.0, min=0.0, soft_max=3.0, update=_cotation_restyle_update,
        description="With oblique ticks: the dimension line goes past the extension lines by this length (in text heights)")
    espacement_base: bpy.props.FloatProperty(
        name="Baseline spacing", default=2.5, min=0.1, soft_max=10.0, update=_cotation_restyle_update,
        description="Distance between stacked baseline dimensions (in text heights)")
    # --- symboles et flèches
    fleche_style2: bpy.props.EnumProperty(
        name="Second arrowhead", default='SAME', update=_cotation_restyle_update,
        items=(('SAME', "Same as first", "The second arrowhead is the same as the first"), ('FLECHE', "Open arrow", ""),
               ('TRAIT', "Oblique tick", ""), ('FERME', "Closed arrow", ""), ('POINT', "Dot", ""), ('AUCUN', "None", "")),
        description="Arrowhead at the second end of the dimension line")
    marque_centre: bpy.props.EnumProperty(
        name="Center marks", default='MARK', update=_cotation_restyle_update,
        items=(('NONE', "None", "No center mark on radius dimensions"),
               ('MARK', "Mark", "A small cross at the center of radius dimensions"),
               ('LINE', "Line", "A cross whose center lines go past the circle or arc")),
        description="Center mark drawn by radius dimensions")
    taille_centre: bpy.props.FloatProperty(
        name="Size", default=0.4, min=0.0, soft_max=3.0, update=_cotation_restyle_update,
        description="Half size of the center mark cross (in text heights)")
    symbole_arc: bpy.props.EnumProperty(
        name="Arc length symbol", default='ABOVE', update=_cotation_restyle_update,
        items=(('BEFORE', "Before the text", "The arc symbol is written before the length"),
               ('ABOVE', "Above the text", "The arc symbol is drawn over the length"),
               ('NONE', "None", "No arc symbol")),
        description="Symbol of the arc length dimensions")
    angle_brisure: bpy.props.FloatProperty(
        name="Jog angle", default=math.radians(45.0), min=math.radians(5.0), max=math.radians(90.0), subtype='ANGLE',
        update=_cotation_restyle_update, description="Angle of the jog of the jogged radius dimensions")
    # --- texte
    police: bpy.props.StringProperty(
        name="Font", default="", subtype='FILE_PATH', update=_cotation_restyle_update,
        description="Font file of the dimension text (.ttf, .otf). Empty: the default font")
    fond_texte: bpy.props.EnumProperty(
        name="Text fill", default='NONE', update=_cotation_restyle_update,
        items=(('NONE', "None", "Lines behind the text stay visible"),
               ('BACKGROUND', "Background", "A patch of the viewport background color hides what is behind the text"),
               ('COLOR', "Color", "A patch of the fill color hides what is behind the text")),
        description="Fill behind the dimension text")
    couleur_fond: bpy.props.FloatVectorProperty(
        name="Fill color", subtype='COLOR', size=3, min=0.0, max=1.0, default=(1.0, 1.0, 1.0),
        update=_cotation_restyle_update, description="Color of the patch behind the text")
    alignement_texte: bpy.props.EnumProperty(
        name="Text alignment", default='ALIGNED', update=_cotation_restyle_update,
        items=(('ALIGNED', "Aligned with dimension line", "The text follows the direction of the dimension line"),
               ('HORIZONTAL', "Horizontal", "The text is always horizontal (in the plane of the dimension), in a break of "
                                            "the dimension line"),
               ('ISO', "ISO standard", "Aligned when the text is between the extension lines, horizontal when it is outside")),
        description="Direction of the dimension text")
    # --- ajustement
    ajustement: bpy.props.EnumProperty(
        name="Fit", default='BEST', update=_cotation_restyle_update,
        items=(('BEST', "Best fit", "When the space between the extension lines is too small, the arrowheads, the text or both "
                                    "move outside, whichever fits"),
               ('ARROWS', "Arrowheads", "The arrowheads move outside first"),
               ('TEXT', "Text", "The text moves outside first"),
               ('BOTH', "Both text and arrowheads", "Both move outside together"),
               ('KEEP', "Always keep inside", "Text and arrowheads always stay between the extension lines")),
        description="What moves outside the extension lines when there is not enough room for the text and the arrowheads")
    # --- unités principales
    arrondi: bpy.props.FloatProperty(
        name="Round off", default=0.0, min=0.0, soft_max=100.0, update=_cotation_restyle_update,
        description="Rounds the measurements to the nearest multiple of this value, in the dimension unit (0: no rounding)")
    facteur_mesure: bpy.props.FloatProperty(
        name="Scale factor", default=1.0, min=1e-6, soft_max=1000.0, update=_cotation_restyle_update,
        description="Multiplies the measured lengths before they are written (angles are not changed)")
    supprimer_zeros_tete: bpy.props.BoolProperty(
        name="Remove leading zeros", default=False, update=_cotation_restyle_update,
        description="Writes .50 instead of 0.50")
    separateur: bpy.props.EnumProperty(
        name="Decimal separator", default='.', update=_cotation_restyle_update,
        items=(('.', "Period ( . )", ""), (',', "Comma ( , )", ""), (' ', "Space (   )", "")),
        description="Character between the whole number and the decimals")
    format_angle: bpy.props.EnumProperty(
        name="Angle format", default='DEG', update=_cotation_restyle_update,
        items=(('DEG', "Decimal degrees", "45.5°"), ('DMS', "Degrees Minutes Seconds", "45°30'0\""),
               ('GRAD', "Gradians", "50.56g"), ('RAD', "Radians", "0.79r")),
        description="How angular dimensions are written")
    decimales_angle: bpy.props.IntProperty(
        name="Angle precision", default=-1, min=-1, max=6, update=_cotation_restyle_update,
        description="Decimals of the angles (-1: same as the lengths; degrees minutes seconds: 0 = degrees, 1 = minutes, "
                    "2 = seconds, more = decimals of seconds)")
    # --- unités secondaires
    unites_alt: bpy.props.BoolProperty(
        name="Alternate units", default=False, update=_cotation_restyle_update,
        description="Also writes each length in a second unit, in brackets (e.g. 25 [0.98 in])")
    unite_alt: bpy.props.EnumProperty(
        name="Unit", default='INCHES', update=_cotation_restyle_update,
        items=(('MILLIMETERS', "Millimeters", ""), ('CENTIMETERS', "Centimeters", ""), ('METERS', "Meters", ""),
               ('INCHES', "Inches", ""), ('FEET', "Feet", "Decimal feet")),
        description="Unit of the alternate values")
    decimales_alt: bpy.props.IntProperty(
        name="Precision", default=2, min=0, max=6, update=_cotation_restyle_update,
        description="Decimals of the alternate values")
    arrondi_alt: bpy.props.FloatProperty(
        name="Round off", default=0.0, min=0.0, soft_max=100.0, update=_cotation_restyle_update,
        description="Rounds the alternate values to the nearest multiple of this value (0: no rounding)")
    position_alt: bpy.props.EnumProperty(
        name="Placement", default='AFTER', update=_cotation_restyle_update,
        items=(('AFTER', "After primary value", "25 [0.98]"), ('BELOW', "Below primary value", "The alternate value "
                                                                                                    "on a second line")),
        description="Where the alternate value is written")
    # --- tolérances
    tolerance: bpy.props.EnumProperty(
        name="Tolerance", default='NONE', update=_cotation_restyle_update,
        items=(('NONE', "None", "No tolerance"), ('SYMMETRICAL', "Symmetrical", "25 ±0.1"),
               ('DEVIATION', "Deviation", "25 +0.1/-0.05"), ('LIMITS', "Limits", "The largest and the smallest value, "
                                                                                  "one above the other"),
               ('BASIC', "Basic", "The theoretically exact value, in a box")),
        description="Tolerance written with the lengths")
    tol_plus: bpy.props.FloatProperty(
        name="Upper value", default=0.0, min=0.0, soft_max=100.0, update=_cotation_restyle_update,
        description="Upper deviation, in the dimension unit (symmetrical: the ± value)")
    tol_moins: bpy.props.FloatProperty(
        name="Lower value", default=0.0, min=0.0, soft_max=100.0, update=_cotation_restyle_update,
        description="Lower deviation, in the dimension unit (written with a minus sign)")
    decimales_tol: bpy.props.IntProperty(
        name="Precision", default=2, min=0, max=6, update=_cotation_restyle_update,
        description="Decimals of the tolerance values")
    dim_tab: bpy.props.EnumProperty(
        name="Tab", default='LINES', items=DIM_TABS, description="Group of dimension style settings")
    dim_style_menu: bpy.props.EnumProperty(
        name="Dimension style", items=lambda self, context: _dim_style_menu_items(self), get=lambda self: self.dim_style_index,
        set=lambda self, v: setattr(self, "dim_style_index", int(v)),
        description="Dimension style of the new dimensions")
    dim_style_current: bpy.props.StringProperty(
        default="", options={'HIDDEN'}, description="Dimension style shown by the settings (style of the new dimensions)")
    dim_styles: bpy.props.CollectionProperty(type=DESSIN_PG_dimstyle)
    # --- blocs
    block_insert: bpy.props.EnumProperty(name="Block", items=lambda self, context: _block_items(self, context),
                                         description="Block placed by Insert")
    block_scale: bpy.props.FloatProperty(name="Scale", default=1.0, min=1e-4, description="Scale of the inserted blocks")
    block_rotation: bpy.props.FloatProperty(name="Rotation", default=0.0, subtype='ANGLE', description="Rotation of the inserted blocks")
    # --- hachures
    hatch_pattern: bpy.props.EnumProperty(name="Pattern", items=pattern_items, default=1,
                                          description="Pattern of the new hatches")
    hatch_custom: bpy.props.StringProperty(default="[]", options={'HIDDEN'},
                                           description="Hatch patterns imported from .pat files (JSON)")
    hatch_scale: bpy.props.FloatProperty(name="Scale", default=1.0, min=0.01, soft_max=20.0,
                                         description="Pattern scale of the new hatches")
    hatch_rotation: bpy.props.FloatProperty(name="Rotation", default=0.0, subtype='ANGLE',
                                            description="Pattern rotation of the new hatches")
    hatch_spacing: bpy.props.FloatProperty(name="Spacing", default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH',
                                           description="Pattern spacing at scale 1 (0 = automatic: about 10 pixels on screen when the hatch is created)")
    hatch_boundary: bpy.props.BoolProperty(name="Boundary", default=False,
                                           description="Hatch Region also creates the boundary curves of the area")
    dim_style_index: bpy.props.IntProperty(default=0, update=_dimstyle_index_update)


# état plié / déplié des groupes du panneau Wanderer > Tools (déplié par défaut ; boutons « tout déplier / tout plier »)
TOOLBOX_GROUPS = 16
for _i in range(TOOLBOX_GROUPS):
    DESSIN_PG_settings.__annotations__[f"tb_open_{_i}"] = bpy.props.BoolProperty(name="Open", default=True)


def cotation_collection(context):
    if is_layout(context.scene):
        return layout_dims_collection(context.scene)      # mise en page : ses cotes ne se mêlent pas à celles du modèle
    col = bpy.data.collections.get(COTATIONS)
    if col is None:
        col = bpy.data.collections.new(COTATIONS)
    if col.name not in context.scene.collection.children:
        try:
            context.scene.collection.children.link(col)
        except RuntimeError:
            pass
    return col


def arrow_extra(style, tip, inward, side, size):
    """Segments d'une pointe de cote pour les styles autres que la flèche ouverte / le trait oblique ; None si le style est géré ailleurs."""
    if style == 'AUCUN':
        return []
    if style == 'FERME':
        back = tip + inward * size
        a = back + side * (size * 0.3)
        b = back - side * (size * 0.3)
        return [(tip, a), (tip, b), (a, b)]
    if style == 'POINT':
        r = size * 0.22
        u = inward.normalized() if inward.length > 1e-12 else Vector((1.0, 0.0, 0.0))
        w = side.normalized() if side.length > 1e-12 else Vector((0.0, 1.0, 0.0))
        pts = [tip + (u * math.cos(t) + w * math.sin(t)) * r for t in [TAU * i / 10 for i in range(11)]]
        return list(zip(pts[:-1], pts[1:]))
    return None


def arrow_style(st, which=1):
    """Pointe de flèche d'un bout de cote (1 : premier point, 2 : second)."""
    if which == 2 and st.fleche_style2 != 'SAME':
        return st.fleche_style2
    return st.fleche_style


def arrow_segs(style, tip, inward, side, size, tick=None):
    """Segments d'une pointe : tip, la pointe ; inward, vers l'intérieur de la ligne de cote ; side, perpendiculaire.
    tick : direction du trait oblique (les deux traits d'une cote linéaire sont parallèles)."""
    extra = arrow_extra(style, tip, inward, side, size)
    if extra is not None:
        return extra
    if style == 'TRAIT':
        t = tick if tick is not None else (inward + side)
        dd = t.normalized() * (size * 0.5) if t.length > 1e-12 else side * (size * 0.5)
        return [(tip - dd, tip + dd)]
    back = tip + inward * size
    return [(tip, back + side * (size * 0.3)), (tip, back - side * (size * 0.3))]


def dash_segments(segs, key, scale):
    """Segments tracés avec un type de ligne (tirets comme imprimés : motif en mm x scale)."""
    if not key or key == 'CONTINUOUS':
        return list(segs)
    from .linetypes import PATTERN
    pat = [max(float(x) * scale, 1e-9) for x in PATTERN.get(key, ())]
    if not pat:
        return list(segs)
    out = []
    k, left, prev = 0, pat[0], None
    n = 0
    for a, b in segs:
        a, b = Vector(a), Vector(b)
        ln = (b - a).length
        if ln <= 1e-12:
            continue
        if prev is None or (a - prev).length > 1e-9 * max(1.0, ln):
            k, left = 0, pat[0]                 # nouveau trait : le motif repart ; trait suivi (arc) : il continue
        d = (b - a) / ln
        t = 0.0
        while t < ln - 1e-12:
            step = min(left, ln - t)
            if k % 2 == 0:
                out.append((a + d * t, a + d * (t + step)))
            t += step
            left -= step
            if left <= 1e-12:
                k = (k + 1) % len(pat)
                left = pat[k]
            n += 1
            if n > 50000:
                return out
        prev = b
    # tirets coupés au raccord de deux segments : ils restent deux segments (même aspect)
    return out


def dim_owner_part(obj):
    """La cote dont obj est une partie (texte, lignes d'attache, fond), ou obj lui-même."""
    try:
        if obj is not None and obj.parent is not None and (obj.get("dessin_cotation_texte") or obj.get("dessin_cotation_part")):
            return obj.parent
    except ReferenceError:
        return None
    return obj


def _font(path):
    if not path:
        return None
    try:
        return bpy.data.fonts.load(bpy.path.abspath(path), check_existing=True)
    except (RuntimeError, OSError):
        return None


def _bg_color(st):
    if st.fond_texte == 'COLOR':
        return tuple(st.couleur_fond)
    try:
        th = bpy.context.preferences.themes[0].view_3d.space.gradients
        return tuple(th.high_gradient)
    except (AttributeError, IndexError):
        return (0.25, 0.25, 0.25)


def build_cotation(context, d):
    """Crée une cote : courbe (ligne de cote, flèches, lignes d'attache) + texte, rangés dans la collection « Dimensions ».
    d["kinds"] : une lettre par segment (d : ligne de cote, e : ligne d'attache, a : flèche ou symbole). Avec des couleurs
    séparées, les lignes d'attache forment un objet enfant ; un fond derrière le texte est une face enfant."""
    st = context.scene.dessin
    col = cotation_collection(context)
    segs = list(d["segments"])
    kinds = d.get("kinds")
    if not kinds or len(kinds) != len(segs):
        kinds = "d" * len(segs)
    try:
        from .linetypes import lt_scale
        lts = lt_scale(context.scene)
    except (ImportError, AttributeError):
        lts = 0.05
    main, ext = [], []
    for (a, b), k in zip(segs, kinds):
        if k == 'e':
            ext.extend(dash_segments([(a, b)], st.type_ligne_attache, lts))
        elif k == 'd':
            main.extend(dash_segments([(a, b)], st.type_ligne_cote, lts))
        else:
            main.append((a, b))
    if not st.couleurs_separees:
        main, ext = main + ext, []
    org = Vector(d["frame"][3])          # l'origine de la cote est placée sur le texte : la ligne de parenté est invisible
    hide_render = not st.visible_rendu

    def curve_obj(name, pairs, color):
        cu = bpy.data.curves.new(name, 'CURVE')
        cu.dimensions = '3D'
        if d["thickness"] > 0.0:
            cu.bevel_depth = d["thickness"]
            cu.bevel_resolution = 0
        cu.materials.append(dim_material(color))
        for a, b in pairs:
            sp = cu.splines.new('POLY')
            sp.points.add(1)
            a, b = Vector(a) - org, Vector(b) - org
            sp.points[0].co = (a.x, a.y, a.z, 1.0)
            sp.points[1].co = (b.x, b.y, b.z, 1.0)
        ob = bpy.data.objects.new(name, cu)
        ob["dessin_cotation"] = d["length"]
        ob["dessin_hauteur"] = d["height"]
        ob.color = (color[0], color[1], color[2], 1.0)
        ob.hide_render = hide_render
        return ob

    obj = curve_obj(d.get("name") or ("Dimension " + d["text"]), main, dim_part_color(st, "line"))
    obj.location = org
    col.objects.link(obj)

    def child(o):
        col.objects.link(o)
        o.parent = obj
        o.matrix_parent_inverse = Matrix.Translation(-org)    # (matrix_world de obj n'est pas encore à jour ici)

    if ext:
        eo = curve_obj("Dimension extension lines", ext, dim_part_color(st, "ext"))
        eo["dessin_cotation_part"] = "ext"
        eo.location = org
        child(eo)
    if d.get("notext"):          # repère de centre : lignes seules, pas de texte
        return obj
    X, Y, Z, loc = d["frame"]
    X, Y, Z, loc = Vector(X), Vector(Y), Vector(Z), Vector(loc)
    h = d["height"]
    tcol = dim_part_color(st, "text")
    fc = bpy.data.curves.new("Dimension text", 'FONT')
    fc.body = d["text"]
    fc.size = h
    fc.align_x = d.get("halign", 'CENTER')
    fc.align_y = d.get("valign") or ('BOTTOM' if st.position_texte == 'AU_DESSUS' else 'CENTER')
    fnt = _font(st.police)
    if fnt is not None:
        fc.font = fnt
    fc.materials.append(dim_material(tcol))
    # Texte plein (Fill Mode : Both) ; le contour garde l'épaisseur des lignes de cote
    fc.fill_mode = 'BOTH'
    if d["thickness"] > 0.0:
        fc.bevel_depth = d["thickness"]
        fc.bevel_resolution = 0
    lift = 0.0
    if st.fond_texte != 'NONE' and d["text"].strip():
        lift = 0.004 * h                    # le texte devant le fond, le fond devant les lignes
        lines = d["text"].split("\n")
        w = max(len(t) for t in lines) * 0.62 * h + 0.5 * h
        ht = len(lines) * 1.2 * h + 0.3 * h
        x0 = {'LEFT': -0.25 * h, 'RIGHT': -w + 0.25 * h}.get(fc.align_x, -0.5 * w)
        y0 = {'BOTTOM': -0.15 * h, 'TOP': -ht + 0.15 * h}.get(fc.align_y, -0.5 * ht + 0.25 * h * (len(lines) - 1))
        quad = [loc + X * (x0 + dx) + Y * (y0 + dy) + Z * (0.5 * lift) for dx, dy in ((0, 0), (w, 0), (w, ht), (0, ht))]
        me = bpy.data.meshes.new("Dimension text fill")
        me.from_pydata([tuple(q - org) for q in quad], [], [(0, 1, 2, 3)])
        bc = _bg_color(st)
        me.materials.append(dim_material(bc))
        bo = bpy.data.objects.new("Dimension text fill", me)
        bo["dessin_cotation_part"] = "bg"
        bo["dessin_cotation"] = d["length"]
        bo["dessin_hauteur"] = h
        bo.color = (bc[0], bc[1], bc[2], 1.0)
        bo.hide_render = hide_render
        bo.location = org
        child(bo)
    tobj = bpy.data.objects.new("Dimension text " + d["text"], fc)
    tobj["dessin_cotation_texte"] = True
    tobj["dessin_hauteur"] = h
    tobj.color = (tcol[0], tcol[1], tcol[2], 1.0)
    tobj.hide_render = hide_render
    lp = loc + Z * lift
    tobj.matrix_world = Matrix(((X.x, Y.x, Z.x, lp.x), (X.y, Y.y, Z.y, lp.y),
                                (X.z, Y.z, Z.z, lp.z), (0.0, 0.0, 0.0, 1.0)))
    col.objects.link(tobj)
    tobj.parent = obj
    tobj.matrix_parent_inverse = Matrix.Translation(-org)
    return obj


def _op_plane(op):
    """Plan d'une cote : celui mémorisé à sa création (reconstruction), sinon le plan de construction courant."""
    uvn = getattr(op, "uvn", None)
    if uvn is not None:
        return Vector(uvn[0]), Vector(uvn[1]), Vector(uvn[2])
    return plane_axes(op.axis)


DIM_DEF_EXTRA = ("fixed_e", "arc_param", "lfac")    # attributs supplémentaires mémorisés avec une cote (s'ils existent)
# lfac : [facteur] appliqué à la longueur mesurée (cote posée sur un détail d'une mise en page : échelle du détail)


def norm_cls(name):
    """Nom d'outil d'une cote au format « dessin.xxx » (une commande en cours donne « DESSIN_OT_xxx »)."""
    name = str(name or "")
    if "_OT_" in name:
        a, b = name.split("_OT_", 1)
        return a.lower() + "." + b
    return name


def dim_cls(data):
    return norm_cls((data or {}).get("cls"))


def dim_store_def(obj, op, spec):
    """Mémorise dans la cote ce qu'il faut pour la reconstruire quand le style change."""
    try:
        right, towards = op.screen_right()
        circ = getattr(op, "circ", None)
        data = {"cls": norm_cls(op.bl_idname), "points": [[float(x) for x in p] for p in op.points],
                "cur": [float(x) for x in op.cur], "mode": int(getattr(op, "mode", 0)), "axis": op.axis,
                "uf": float(getattr(op, "unit_f", 1.0) or 1.0), "ul": str(getattr(op, "unit_label", "") or ""),
                "h": float(spec[1]["height"]), "right": [float(x) for x in right], "towards": [float(x) for x in towards]}
        u_, v_, n_ = _op_plane(op)
        data["uvn"] = [[float(x) for x in u_], [float(x) for x in v_], [float(x) for x in n_]]
        for key in DIM_DEF_EXTRA:
            val = getattr(op, key, None)
            if val is not None:
                data[key] = [float(x) for x in val]
        if getattr(op, "wd", None) is not None:
            data["wd"] = op.wd
        if getattr(op, "ldet", None):
            data["ldet"] = op.ldet
        data["style"] = current_dim_style(bpy.context.scene.dessin)
        if circ is not None and norm_cls(op.bl_idname) in ("dessin.cotation_rayon", "dessin.cotation_arc"):
            data["circ"] = [[float(x) for x in circ[0]], float(circ[1]), [float(x) for x in circ[2]],
                            [float(x) for x in circ[3]], [float(x) for x in circ[4]]]
        obj["dessin_dim"] = json.dumps(data)
    except (AttributeError, TypeError, ValueError, ReferenceError):
        pass


def _dim_classes():
    """Classes de cote accessibles par bl_idname ET par nom de classe (cotes posées par une version plus ancienne)."""
    out = {}
    for c in (DESSIN_OT_cotation, DESSIN_OT_cotation_rayon, DESSIN_OT_cotation_angle,
              DESSIN_OT_cotation_ordinate, DESSIN_OT_cotation_arc):
        out[c.bl_idname] = c
        out[c.__name__] = c
    try:
        from .annotations import DESSIN_OT_level, DESSIN_OT_mtag
        for c in (DESSIN_OT_mtag, DESSIN_OT_level):
            out[c.bl_idname] = c
    except ImportError:
        pass
    return out


def _dim_replay_spec(data):
    st = bpy.context.scene.dessin
    with dim_style_values(st, data.get("style", "")):
        return _dim_replay_spec_in(data)


def _dim_replay_spec_in(data):
    cls = _dim_classes().get(dim_cls(data))
    if cls is None:
        return None
    st = bpy.context.scene.dessin
    right, towards = Vector(data["right"]), Vector(data["towards"])
    h0 = float(data["h"])
    fake = types.SimpleNamespace(points=[Vector(p) for p in data["points"]], cur=Vector(data["cur"]), mode=data["mode"],
                                 axis=data["axis"], unit_f=data["uf"], unit_label=data["ul"], dim_label=None, circ=None,
                                 region=None, area=None)
    if data.get("circ"):
        c, r, n, e1, e2 = data["circ"]
        fake.circ = (c, r, n, e1, e2, np.zeros((0, 3)), 1e-6)
    fake.uvn = data.get("uvn")
    for key in DIM_DEF_EXTRA:
        setattr(fake, key, data.get(key))
    fake.ldet = data.get("ldet")          # mise en page : détail auquel la cote est attachée (son échelle fait foi)
    fake.wd = dict(data["wd"]) if data.get("wd") else None     # étiquette de matériau / repère de niveau
    fake.screen_right = lambda: (right, towards)
    hk = float(data.get("hk", 1.0) or 1.0)      # facteur de hauteur propre à la cote (surcharge DIMSCALE d'un fichier)
    fake.text_height = lambda mid, e: (dim_text_height(st) * hk) or h0
    for name in ("unit_for_text", "text_for", "angle_text", "geometry", "arc_geometry", "compute", "frame", "value_text"):
        f = getattr(cls, name, None)
        if f is not None:
            setattr(fake, name, types.MethodType(f, fake))
    txt = data.get("txt")
    if dim_cls(data) == "dessin.level" and fake.wd is not None:
        fake.wd["label"] = txt or ""                  # repère de niveau : le texte de la cote est son libellé
        txt = None
    spec = fake.compute()[3]
    if spec is not None and spec[0] == 'dim' and txt:
        spec[1]["text"] = txt.replace("<>", spec[1]["text"])     # texte personnalisé : <> = valeur mesurée
    return spec


def rebuild_dimension(context, obj):
    """Reconstruit une cote déjà posée avec les réglages de style actuels (texte, flèches, prolongements, format)."""
    data = json.loads(obj["dessin_dim"])
    with dim_style_values(context.scene.dessin, data.get("style", "")):
        return _rebuild_dimension_in(context, obj, data)


def _rebuild_dimension_in(context, obj, data):
    spec = _dim_replay_spec(data)
    if spec is None or spec[0] != 'dim':
        return False
    try:
        was_sel = obj.select_get()
    except (RuntimeError, ReferenceError):
        was_sel = False
    olds = list(obj.children) + [obj]
    datas = [o.data for o in olds]
    keep = _dim_placement(obj)
    for o in olds:
        bpy.data.objects.remove(o, do_unlink=True)
    for d in datas:                      # les données ne partent qu'une fois tous les objets retirés
        try:
            if isinstance(d, bpy.types.Curve) and d.users == 0:
                bpy.data.curves.remove(d)
            elif isinstance(d, bpy.types.Mesh) and d.users == 0:
                bpy.data.meshes.remove(d)
        except (ReferenceError, RuntimeError):
            pass
    new = build_cotation(context, spec[1])
    new["dessin_dim"] = json.dumps(data)
    _DIM_EDIT["busy"] = True
    try:
        new.dessin_dim.text = data.get("txt", "")
    except AttributeError:
        pass
    finally:
        _DIM_EDIT["busy"] = False
    _dim_restore_placement(new, keep)
    if was_sel:
        try:
            new.select_set(True)
        except (RuntimeError, ReferenceError):
            pass
    return new


def _dim_placement(obj):
    """Ce que l'utilisateur a réglé sur une cote et qu'une reconstruction ne doit pas perdre : son calque (collection),
    son groupe (parent), son masquage, son verrouillage."""
    try:
        return {"cols": list(obj.users_collection), "parent": obj.parent, "hide": obj.hide_get(),
                "hide_viewport": obj.hide_viewport, "hide_select": obj.hide_select}
    except (RuntimeError, ReferenceError, AttributeError):
        return None


def _dim_restore_placement(new, keep):
    if not keep:
        return
    try:
        objs = [new] + list(new.children)
        cols = [c for c in keep["cols"] if c is not None]
        now = list(new.users_collection)
        if cols and set(c.name_full for c in cols) != set(c.name_full for c in now):
            for o in objs:
                for c in cols:
                    if o.name not in c.objects:
                        c.objects.link(o)
                for c in now:
                    if c not in cols and o.name in c.objects:
                        c.objects.unlink(o)
        par = keep["parent"]
        if par is not None:
            mw = new.matrix_basis.copy()             # (sans parent : matrice monde = matrice de base)
            new.parent = par
            new.matrix_parent_inverse = par.matrix_world.inverted_safe()
            new.matrix_basis = mw
        for o in objs:
            o.hide_viewport = keep["hide_viewport"]
            o.hide_select = keep["hide_select"]
            if keep["hide"]:
                o.hide_set(True)
    except (RuntimeError, ReferenceError, AttributeError, TypeError):
        pass


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global DESSIN_OT_cotation, DESSIN_OT_cotation_angle, DESSIN_OT_cotation_arc, DESSIN_OT_cotation_ordinate
    global DESSIN_OT_cotation_rayon, HatchTooDense, _block_items, _update_cursor, is_hatch, rebuild_hatch
    from .dimensions import (
        DESSIN_OT_cotation, DESSIN_OT_cotation_angle, DESSIN_OT_cotation_arc, DESSIN_OT_cotation_ordinate,
    DESSIN_OT_cotation_rayon,
    )
    from .hatch import HatchTooDense, is_hatch, rebuild_hatch
    from .curve_tools import _block_items
    global is_layout, layout_dims_collection
    from .layout import is_layout, layout_dims_collection
    from .navigation import _update_cursor
