# Cotes au format DXF, compatibles AutoCAD (issue #28).
#
# Export : une cote Wanderer devient une vraie entité DIMENSION (avec son style DIMSTYLE), et non plus des lignes et un
# texte. Son dessin exact est rangé dans un bloc anonyme *D (c'est ce qu'AutoCAD affiche tant qu'on ne touche pas la
# cote) ; ses points de définition permettent à AutoCAD de la recalculer quand on la modifie.
# Import : une DIMENSION linéaire, alignée, de rayon, de diamètre ou angulaire redevient une cote Wanderer (modifiable,
# restylable) ; le style de cote du fichier est repris.
#
# Repères : toutes les longueurs de ce module sont en unités Blender ; le facteur vers les unités du fichier est
# appliqué à l'écriture (import_dxf.write_model_dxf).

import json
import math
import types

import numpy as np
from mathutils import Matrix, Vector

# Types DXF (code 70, bits 0-2)
DXF_ROTATED, DXF_ALIGNED, DXF_ANG2L, DXF_DIAMETER, DXF_RADIUS, DXF_ANG3P, DXF_ORDINATE = range(7)

STYLE_NAME = "WANDERER"

# Pointes de flèche : style Wanderer <-> bloc de flèche AutoCAD (DIMBLK)
ARROW_TO_DXF = {'FLECHE': "_OPEN", 'FERME': "_CLOSED", 'POINT': "_DOT", 'AUCUN': "_NONE"}
DXF_TO_ARROW = {"": 'FERME', "_CLOSEDFILLED": 'FERME', "_CLOSED": 'FERME', "_CLOSEDBLANK": 'FERME', "_OPEN": 'FLECHE',
                "_OPEN30": 'FLECHE', "_OPEN90": 'FLECHE', "_DOT": 'POINT', "_DOTSMALL": 'POINT', "_DOTBLANK": 'POINT',
                "_SMALL": 'POINT', "_NONE": 'AUCUN', "_OBLIQUE": 'TRAIT', "_ARCHTICK": 'TRAIT', "_INTEGRAL": 'FLECHE'}


def _v(p):
    return Vector((float(p[0]), float(p[1]), float(p[2])))


def _ocs(n):
    from .import_dxf import dxf_ocs
    ax, ay, nz = dxf_ocs(tuple(n))
    return _v(ax), _v(ay), _v(nz)


def _rigid(M):
    """Vrai si la matrice ne fait que déplacer et tourner (pas d'échelle, pas de miroir)."""
    R = M.to_3x3()
    try:
        return abs(R.determinant() - 1.0) < 1e-4 and all(abs(R.col[i].length - 1.0) < 1e-4 for i in range(3))
    except (AttributeError, ValueError):
        return False


# --------------------------------------------------------------------------
# Format du texte : ce qu'AutoCAD écrirait, pour savoir s'il faut forcer le texte de la cote
# --------------------------------------------------------------------------

def _fmt(value, st):
    from .units_text import fixed
    txt = fixed(value, st.decimales)
    if st.supprimer_zeros and "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    return txt


def dimpost(st, label):
    """Texte DIMPOST : préfixe, <> (la mesure), unité, suffixe."""
    unit = (" " + label) if st.unite and label else ""
    return st.prefixe + "<>" + unit + st.suffixe


def _text_units(data, scene):
    """(unités du texte par unité Blender, libellé d'unité) d'une cote, avec le facteur d'un détail de mise en page."""
    from .dimensions import DESSIN_OT_cotation
    from .layout import layout_dim_factor
    fake = types.SimpleNamespace(unit_f=float(data.get("uf", 1.0) or 1.0), unit_label=str(data.get("ul", "") or ""),
                                 lfac=data.get("lfac"), ldet=data.get("ldet"),
                                 points=[_v(p) for p in data.get("points", [])], cur=_v(data.get("cur", (0, 0, 0))))
    factor, label = DESSIN_OT_cotation.unit_for_text(fake)
    try:
        k = float(layout_dim_factor(fake))
    except (TypeError, ValueError, AttributeError):
        k = 1.0
    return k / (factor or 1.0), label


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

def dimension_info(obj, scene):
    """Points de définition DXF d'une cote Wanderer (en coordonnées monde, unités Blender), avec son style, ou None si
    elle ne s'écrit pas en DIMENSION (longueur d'arc, repère de niveau, étiquette, cote déformée...)."""
    from .settings import dim_style_values
    try:
        data = json.loads(obj["dessin_dim"])
    except (KeyError, ValueError, TypeError):
        return None
    st = scene.dessin
    with dim_style_values(st, data.get("style", "")):
        info = _dimension_info(obj, scene, data)
        if info is not None:
            info["style"] = data.get("style", "") or st.dim_style_current
            info["freeze"] = _needs_frozen_text(st, info)
    return info


def _needs_frozen_text(st, info):
    """Réglages qu'une cote DXF R12 ne sait pas recalculer : son texte est alors écrit tel quel."""
    if info.get("angular"):
        return st.format_angle != 'DEG' or st.separateur != '.' or st.supprimer_zeros_tete or bool(st.prefixe or st.suffixe)
    if info.get("imperial") or st.separateur != '.' or st.supprimer_zeros_tete:
        return True
    if st.unites_alt and st.position_alt == 'BELOW':
        return True
    if info.get("ordinate") and info["value"] < 0:
        return True
    return False


def _dimension_info(obj, scene, data):
    from .settings import _dim_replay_spec, dim_cls
    cls = dim_cls(data)
    if cls not in ("dessin.cotation", "dessin.cotation_rayon", "dessin.cotation_angle", "dessin.cotation_ordinate"):
        return None
    try:
        spec = _dim_replay_spec(data)
    except Exception:
        return None
    if spec is None or spec[0] != 'dim':
        return None
    sp = spec[1]
    org = _v(sp["frame"][3])
    M = obj.matrix_world @ Matrix.Translation(-org)        # la cote a pu être déplacée ou tournée depuis sa création
    if not _rigid(M):
        return None
    R = M.to_3x3()
    P = lambda p: M @ _v(p)
    D = lambda d: (R @ _v(d)).normalized()
    h = float(sp["height"])
    tpb, label = _text_units(data, scene)
    try:
        from .dimensions import imperial_dim_unit
        imperial = imperial_dim_unit(scene, bool(data.get("lfac"))) is not None
    except ImportError:
        imperial = False
    info = {"h": h, "text": sp["text"], "tpb": tpb, "label": label, "loc": P(sp["frame"][3]),
            "custom": data.get("txt") or "", "imperial": imperial}
    from .core import plane_axes
    if cls in ("dessin.cotation", "dessin.cotation_ordinate"):
        if data.get("uvn"):
            u, v, n = (_v(x) for x in data["uvn"])
        else:
            u, v, n = plane_axes(data.get("axis", 2))
    if cls == "dessin.cotation_ordinate":
        o, p, cur = _v(data["points"][0]), _v(data["points"][1]), _v(data["cur"])
        mode = int(data.get("mode", 0))
        d = cur - p
        xdat = True if mode == 1 else False if mode == 2 else abs(d.dot(v)) >= abs(d.dot(u))
        nw = D(n)
        ax, ay, _nz = _ocs(nw)
        if (D(u) - ax).length > 1e-6:          # mesures selon des axes qui ne sont pas ceux du fichier : lignes
            return None
        meas = u if xdat else v
        info.update(kind=DXF_ORDINATE, xtype=xdat, n=nw, p10=P(o), p13=P(p), p14=P(cur),
                    value=(p - o).dot(meas), prefix="", ordinate=True)
        return info
    if cls == "dessin.cotation":
        p0, p1, cur = _v(data["points"][0]), _v(data["points"][1]), _v(data["cur"])
        d = p1 - p0
        mode = int(data.get("mode", 0))
        fe = data.get("fixed_e")
        if fe:
            e = _v(fe)
            e = e if d.dot(e) >= 0 else -e
        elif mode == 1:
            e = u if d.dot(u) >= 0 else -u
        elif mode == 2:
            e = v if d.dot(v) >= 0 else -v
        else:
            w = u * d.dot(u) + v * d.dot(v)
            if w.length < 1e-12:
                return None
            e = w.normalized()
        length = abs(d.dot(e))
        if length < 1e-12:
            return None
        f = n.cross(e)
        off = (cur - p0).dot(f)
        b = p0 + e * d.dot(e) + f * off
        nw = D(n)
        ew = D(e)
        aligned = not fe and mode == 0 and abs(d.dot(n)) <= 1e-9 * max(1.0, d.length)
        ax, ay, _nz = _ocs(nw)
        info.update(kind=DXF_ALIGNED if aligned else DXF_ROTATED, n=nw, p10=P(b), p13=P(p0), p14=P(p1),
                    rot=math.degrees(math.atan2(ew.dot(ay), ew.dot(ax))), value=length, prefix="")
        return info
    if cls == "dessin.cotation_rayon":
        if not data.get("circ"):
            return None
        c, r, n = _v(data["circ"][0]), float(data["circ"][1]), _v(data["circ"][2])
        w = _v(data["cur"]) - c
        w = w - n * w.dot(n)
        uu = w.normalized() if w.length > 1e-9 else _v(data["circ"][3])
        wl = w.length
        nw = D(n)
        if int(data.get("mode", 0)) != 1:          # rayon, ou rayon brisé (écrit en rayon)
            info.update(kind=DXF_RADIUS, n=nw, p10=P(c), p15=P(c + uu * r), leader=max(0.0, wl - r), value=r, prefix="R")
        else:
            info.update(kind=DXF_DIAMETER, n=nw, p10=P(c - uu * r), p15=P(c + uu * r), leader=0.0, value=2.0 * r, prefix="Ø")
        return info
    # angle : vertex, un point de chaque côté, point de l'arc (au milieu de l'angle coté)
    c, a1, a2, cur = (_v(x) for x in (data["points"][0], data["points"][1], data["points"][2], data["cur"]))
    a, b = a1 - c, a2 - c
    if a.length < 1e-12 or b.length < 1e-12:
        return None
    n = a.cross(b)
    if n.length > 1e-12:
        n = n.normalized()
    else:                                       # angle plat : le plan de la cote
        n = _v(data["uvn"][2]) if data.get("uvn") else plane_axes(data.get("axis", 2))[2].copy()
    ua = a.normalized()
    va = n.cross(ua)
    theta = math.atan2(b.dot(va), b.dot(ua)) % (2.0 * math.pi)
    sweep = theta if int(data.get("mode", 0)) == 0 else theta - 2.0 * math.pi
    w = cur - c
    w = w - n * w.dot(n)
    Rr = w.length if w.length > 1e-9 else 0.5 * min(a.length, b.length)
    dm = ua * math.cos(sweep * 0.5) + va * math.sin(sweep * 0.5)
    info.update(kind=DXF_ANG3P, n=D(n), p15=P(c), p13=P(a1), p14=P(a2), p10=P(c + dm * Rr),
                value=abs(math.degrees(sweep)), prefix="", angular=True)
    return info


def dim_entity(info, st, base):
    """Complète info pour l'écriture : texte forcé (code 1) et surcharges de style (DIMSCALE, DIMLFAC) de cette cote.
    base : valeurs écrites dans le DIMSTYLE de son style (h, s, tpb : unités du texte par unité Blender)."""
    over = {}
    scale = info["h"] / base["h"] if base["h"] > 0 else 1.0
    if abs(scale - 1.0) > 1e-6:
        over[40] = base["s"] * scale                 # DIMSCALE de cette cote
    tpb = info["tpb"]
    if not info.get("angular") and abs(tpb / base["tpb"] - 1.0) > 1e-9:
        over[144] = tpb / base["tpb"]                # DIMLFAC relatif (écrit multiplié par le DIMLFAC du style)
    custom = info["custom"]
    if info.get("freeze"):
        text = info["text"]                          # recalcul impossible à l'identique : le texte tel qu'affiché
    elif custom:
        text = custom
    else:
        text = ""
    info["override"] = text
    info["style_over"] = over
    return info


def dxf_style_name(name):
    """Nom de style valable dans un DXF R12 (lettres, chiffres, $ - _), en majuscules."""
    out = "".join(ch if (ch.isalnum() and ord(ch) < 128) or ch in "$-_" else "_" for ch in (name or "STANDARD"))
    return (out or "STANDARD").upper()[:31]


def style_base(scene, infos):
    """Valeurs de référence du DIMSTYLE d'un style (ses cotes : infos) : hauteur de texte, échelle, unités du texte."""
    st = scene.dessin
    h = float(st.taille_texte) if st.taille_texte > 0 else 0.0
    if h <= 0 and infos:
        hs = sorted(i["h"] for i in infos)
        h = hs[len(hs) // 2]
    tp = [i["tpb"] for i in infos if not i.get("angular")]
    if tp:
        tpb = max(set(round(x, 12) for x in tp), key=lambda x: sum(1 for y in tp if abs(y - x) < 1e-12 * max(1.0, x)))
    else:
        from .core import unit_info
        tpb = 1.0 / (unit_info(scene)[0] or 1.0)
    label = next((i["label"] for i in infos if not i.get("angular")), "")
    s = float(st.echelle_cote) if st.taille_texte > 0 and st.echelle_cote > 0 else 1.0
    if st.taille_texte > 0:
        h = st.taille_texte * s
    return {"h": h or 0.1, "tpb": tpb, "label": label, "s": s}


def styles_for_export(scene, infos):
    """{nom du style: base} et nom DXF de chaque style ; complète chaque cote (texte forcé, surcharges, nom DXF)."""
    from .settings import dim_style_values
    st = scene.dessin
    groups = {}
    for i in infos:
        groups.setdefault(i["style"], []).append(i)
    bases, used = {}, {}
    cur = st.dim_style_current
    prec = (st.decimales, st.decimales_angle if st.decimales_angle >= 0 else st.decimales)     # ($LUPREC, $AUPREC)
    for name, items in groups.items():
        with dim_style_values(st, name):
            base = style_base(scene, items)
            base["fm"] = float(st.facteur_mesure)
            adec = st.decimales_angle if st.decimales_angle >= 0 else st.decimales
            for i in items:
                # DXF R12 n'a pas de précision par style : celle du fichier est celle du style courant
                if name != cur and ((i.get("angular") and adec != prec[1]) or (not i.get("angular") and st.decimales != prec[0])):
                    i["freeze"] = True
                if st.tolerance in ('SYMMETRICAL', 'DEVIATION', 'LIMITS') and st.decimales_tol != st.decimales:
                    i["freeze"] = True
                if st.unites_alt and st.arrondi_alt > 0:
                    i["freeze"] = True
                dim_entity(i, st, base)
        dxf = dxf_style_name(name)
        k = 2
        while dxf in used.values():
            dxf = dxf_style_name(name)[:28] + "_%d" % k
            k += 1
        used[name] = dxf
        base["dxf"] = dxf
        bases[name] = base
        for i in items:
            i["dxf_style"] = dxf
            i["base_tpb"] = base["tpb"]
            i["base_fm"] = base["fm"]
    return bases


def _aci(rgb):
    try:
        from . import layout_engine as le
        return int(le._aci(tuple(rgb)))
    except (ImportError, AttributeError, TypeError, ValueError):
        return 0


def dimstyle_codes(scene, base, factor):
    """Variables du style DIMSTYLE (paires code, valeur) dans les unités du fichier, pour le style dont les valeurs sont
    dans scene.dessin (voir dim_style_values)."""
    from .core import UNIT_TO_M, scene_scale
    st = scene.dessin
    s = base.get("s", 1.0)
    h = base["h"] * factor / s                       # tailles « imprimées » ; DIMSCALE (40) les multiplie
    a1, a2 = st.fleche_style, (st.fleche_style if st.fleche_style2 == 'SAME' else st.fleche_style2)
    tick = a1 == 'TRAIT' and a2 == 'TRAIT'
    sah = a1 != a2
    blk = lambda a: "" if a == 'TRAIT' else ARROW_TO_DXF.get(a, "_OPEN")
    post = dimpost(st, base["label"])
    lfac = base["tpb"] / factor * st.facteur_mesure
    cen = {'NONE': 0.0, 'MARK': st.taille_centre * h, 'LINE': -st.taille_centre * h}[st.marque_centre]
    tol = st.tolerance
    gap = st.ecart_texte * h * (-1.0 if tol == 'BASIC' else 1.0)
    tih = 1 if st.alignement_texte == 'HORIZONTAL' else 0
    toh = 1 if st.alignement_texte in ('HORIZONTAL', 'ISO') else 0
    zin = (8 if st.supprimer_zeros else 0) | (4 if st.supprimer_zeros_tete else 0)
    disp_m = scene_scale(scene) / max(base["tpb"], 1e-30)            # mètres par unité de la cote
    altf = disp_m / UNIT_TO_M.get(st.unite_alt, 0.0254)
    apost = "[] " + {'MILLIMETERS': "mm", 'CENTIMETERS': "cm", 'METERS': "m", 'INCHES': "in", 'FEET': "ft"}.get(st.unite_alt, "")
    sep = st.couleurs_separees
    clr_d = _aci(st.couleur) if sep else 0
    clr_e = _aci(st.couleur_attache) if sep else 0
    clr_t = _aci(st.couleur_texte) if sep else 0
    fit = {'BEST': (0, 0), 'ARROWS': (0, 0), 'TEXT': (0, 0), 'BOTH': (0, 0), 'KEEP': (1, 0)}[st.ajustement]
    return [(c, float("%.7g" % v) if isinstance(v, float) else v) for c, v in [
        (3, "" if post == "<>" else post), (4, apost if st.unites_alt else ""), (5, blk(a1)),
        (6, blk(a1) if sah else ""), (7, blk(a2) if sah else ""),
        (40, s), (41, st.fleche_taille * h), (42, st.decalage * h), (43, st.espacement_base * h),
        (44, st.prolongement * h), (45, float(st.arrondi)), (46, st.depassement_cote * h),
        (47, float(st.tol_plus)), (48, float(st.tol_plus if tol == 'SYMMETRICAL' else st.tol_moins)),
        (140, h), (141, cen), (142, (0.5 * st.fleche_taille * h) if tick else 0.0), (143, altf), (144, lfac),
        (145, 0.0), (146, 1.0), (147, gap),
        (71, 1 if tol in ('SYMMETRICAL', 'DEVIATION') else 0), (72, 1 if tol == 'LIMITS' else 0),
        (73, tih), (74, toh), (75, int(st.masquer_attache1)), (76, int(st.masquer_attache2)),
        (77, 1 if st.position_texte == 'AU_DESSUS' else 0), (78, zin), (170, int(st.unites_alt)),
        (171, int(st.decimales_alt)), (172, 1), (173, int(sah)), (174, fit[0]), (175, fit[1]),
        (176, clr_d), (177, clr_e), (178, clr_t)]]


# --------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------

def read_dimension(p, W, Wd):
    """Définition d'une entité DIMENSION (paires DXF) : dict en coordonnées monde du fichier, ou None (type non repris).
    W : points (WCS) -> monde ; Wd : directions -> monde."""
    from .import_dxf import dxf_get, dxf_num, dxf_vec, dxf_ocs
    kind = int(dxf_num(p, 70, 0)) & 7
    if kind not in (DXF_ROTATED, DXF_ALIGNED, DXF_ANG2L, DXF_DIAMETER, DXF_RADIUS, DXF_ANG3P, DXF_ORDINATE):
        return None
    n = np.asarray(dxf_vec(p, 210, (0.0, 0.0, 1.0)), dtype=np.float64)
    ax, ay, nz = dxf_ocs(n)
    ocs = lambda q: ax * q[0] + ay * q[1] + nz * q[2]
    out = {"type": kind, "style": dxf_get(p, 3, "STANDARD") or "STANDARD", "text": dxf_get(p, 1, "") or "",
           "xtype": bool(int(dxf_num(p, 70, 0)) & 64),
           "n": Wd(nz), "ax": Wd(ax), "ay": Wd(ay), "leader": dxf_num(p, 40, 0.0), "rot": dxf_num(p, 50, 0.0)}
    for c in (10, 13, 14, 15, 16):
        out[c] = W(dxf_vec(p, c))
    out[11] = W(ocs(dxf_vec(p, 11)))
    out["scale"] = None
    xd = _xdata_dstyle(p)
    if 40 in xd:
        out["scale"] = xd[40] or 1.0
    if 140 in xd:
        out["dimtxt"] = xd[140]
    if 144 in xd:
        out["lfac"] = xd[144]
    return out


def _xdata_dstyle(p):
    """Surcharges de style d'une cote (XDATA ACAD DSTYLE) : {code de variable: valeur}."""
    out, i, inside, app = {}, 0, False, None
    items = list(p)
    while i < len(items):
        c, v = items[i]
        if c == 1001:
            app = v.strip()
        elif app == "ACAD" and c == 1000 and v.strip() == "DSTYLE":
            inside = True
        elif inside and c == 1070 and i + 1 < len(items) and items[i + 1][0] in (1040, 1070, 1000):
            try:
                out[int(v)] = float(items[i + 1][1])
            except ValueError:
                pass
            i += 1
        elif inside and c == 1002 and v.strip() == "}":
            inside = False
        i += 1
    return out


FONT_DIRS = ("/Library/Fonts", "/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "~/Library/Fonts",
             "C:/Windows/Fonts", "/usr/share/fonts", "/usr/share/fonts/truetype", "~/.fonts", "~/.local/share/fonts")


def find_font(name):
    """Fichier d'une police nommée dans un DXF (arial.ttf...) sur cet ordinateur, ou ''."""
    import os
    name = (name or "").strip()
    if not name or name.lower().endswith(".shx"):
        return ""
    cands = [name] if "." in os.path.basename(name) else [name + ".ttf", name + ".otf"]
    for d in FONT_DIRS:
        d = os.path.expanduser(d)
        for c in cands:
            p = os.path.join(d, os.path.basename(c))
            if os.path.isfile(p):
                return p
    return ""


def style_from_dxf(vars_, header, scale):
    """Réglages Wanderer (champs de DIM_STYLE_FIELDS) d'un style DIMSTYLE du fichier (R12 à R2018)."""
    from .import_dxf import aci_rgb
    g = lambda code, d=0.0: float(vars_.get(code, d) or d)
    gi = lambda code, d=0: int(round(g(code, d)))
    handles = header.get("__BLKREC__", {})
    dimscale = g(40, 1.0) or 1.0                     # (0 : mise à l'échelle par la présentation ; on garde 1)
    txt = g(140, 0.18) or 0.18
    h = txt * scale

    def arrow_of(code_name, code_handle):
        blk = str(vars_.get(code_name, "") or "").strip().upper()
        if not blk and vars_.get(code_handle):
            blk = str(handles.get(str(vars_.get(code_handle)).strip().upper(), "")).strip().upper()
        return DXF_TO_ARROW.get(blk if blk.startswith("_") or not blk else "_" + blk, 'FLECHE')
    tick = g(142) > 0
    if tick:
        a1 = a2 = 'TRAIT'
    elif gi(173):                                    # DIMSAH : deux flèches différentes
        a1, a2 = arrow_of(6, 343), arrow_of(7, 344)
    else:
        a1 = a2 = arrow_of(5, 342)
    try:
        dec = int(float(vars_.get(271, header.get("$LUPREC", 2))))
    except (TypeError, ValueError):
        dec = 2
    post = str(vars_.get(3, "") or "")
    pre, suf = (post.split("<>", 1) + [""])[:2] if "<>" in post else ("", post)
    zin = gi(78)
    out = {"taille_texte": h, "fleche_taille": (g(41, 0.18) if not tick else 2.0 * g(142)) / txt,
           "decalage": g(42, 0.0625) / txt, "prolongement": g(44, 0.18) / txt, "ecart_texte": abs(g(147, 0.09)) / txt,
           "position_texte": 'AU_DESSUS' if gi(77) else 'CENTRE', "fleche_style": a1,
           "fleche_style2": 'SAME' if a2 == a1 else a2,
           "decimales": max(0, min(6, dec)), "supprimer_zeros": bool(zin & 8), "supprimer_zeros_tete": bool(zin & 4),
           "prefixe": pre, "suffixe": suf, "unite": False, "echelle_cote": dimscale,
           "masquer_attache1": bool(gi(75)), "masquer_attache2": bool(gi(76)),
           "masquer_cote1": bool(gi(281)), "masquer_cote2": bool(gi(282)),
           "espacement_base": (g(43, 0.38) / txt) if g(43, 0.38) > 0 else 2.5,
           "depassement_cote": g(46) / txt, "arrondi": g(45),
           "_lfac": g(144, 1.0) or 1.0,
           "_arch": int(float(vars_.get(277, header.get("$LUNITS", 2)) or 2)) in (4, 5)}
    cen = g(141, 0.09)
    out["marque_centre"] = 'NONE' if abs(cen) < 1e-12 else ('LINE' if cen < 0 else 'MARK')
    if abs(cen) > 1e-12:
        out["taille_centre"] = abs(cen) / txt
    tih, toh = gi(73, 1), gi(74, 1)
    out["alignement_texte"] = 'HORIZONTAL' if tih and toh else ('ISO' if toh and not tih else 'ALIGNED')
    # tolérances
    tp, tm = g(47), g(48)
    if g(147) < 0:
        out["tolerance"] = 'BASIC'
    elif gi(72):
        out["tolerance"] = 'LIMITS'
    elif gi(71):
        out["tolerance"] = 'SYMMETRICAL' if abs(tp - tm) < 1e-12 else 'DEVIATION'
    else:
        out["tolerance"] = 'NONE'
    out["tol_plus"], out["tol_moins"] = tp, tm
    out["decimales_tol"] = max(0, min(6, gi(272, out["decimales"])))
    # unités secondaires
    out["unites_alt"] = bool(gi(170))
    out["decimales_alt"] = max(0, min(6, gi(171, 2)))
    out["arrondi_alt"] = g(148)
    out["_altf"] = g(143, 25.4)
    apost = str(vars_.get(4, "") or "")
    out["position_alt"] = 'BELOW' if "\\X" in apost.upper() else 'AFTER'
    # angles, séparateur, ajustement, remplissage, symbole d'arc
    out["format_angle"] = {0: 'DEG', 1: 'DMS', 2: 'GRAD', 3: 'RAD'}.get(gi(275, 0), 'DEG')
    adec = gi(179, -1)
    out["decimales_angle"] = adec if 0 <= adec <= 6 else -1
    try:
        sep = chr(gi(278, 46))
    except (ValueError, OverflowError):
        sep = "."
    out["separateur"] = sep if sep in (".", ",", " ") else "."
    atfit = gi(289, 3)
    out["ajustement"] = 'KEEP' if gi(174) else {0: 'BOTH', 1: 'ARROWS', 2: 'TEXT', 3: 'BEST'}.get(atfit, 'BEST')
    tfill = gi(69, 0)
    out["fond_texte"] = {1: 'BACKGROUND', 2: 'COLOR'}.get(tfill, 'NONE')
    if tfill == 2 and gi(70, 0) and 1 <= gi(70) <= 255:
        out["couleur_fond"] = list(aci_rgb(gi(70)))
    if 90 in vars_:
        out["symbole_arc"] = {0: 'BEFORE', 1: 'ABOVE', 2: 'NONE'}.get(gi(90), 'ABOVE')
    if gi(290):
        out["attache_fixe"] = True
        out["longueur_attache"] = g(49, 1.0) / txt
    # couleurs (ACI ; 0 : DUBLOC, 256 : DUCALQUE -> la couleur de la cote)
    cd, ce, ct = gi(176), gi(177), gi(178)
    if 1 <= cd <= 255:
        out["couleur"] = list(aci_rgb(cd))
    if (1 <= ce <= 255 and ce != cd) or (1 <= ct <= 255 and ct != cd):
        out["couleurs_separees"] = True
        base = out.get("couleur")
        out["couleur_attache"] = list(aci_rgb(ce)) if 1 <= ce <= 255 else base
        out["couleur_texte"] = list(aci_rgb(ct)) if 1 <= ct <= 255 else base
        for k in ("couleur_attache", "couleur_texte"):
            if out[k] is None:
                del out[k]
    # police (style de texte du style de cote) et types de ligne
    fonts = header.get("__STYLES__", {})
    font = fonts.get(str(vars_.get(340, "")).strip().upper()) if vars_.get(340) else None
    if font:
        path = find_font(font)
        if path:
            out["police"] = path
    lts = header.get("__LTYPES__", {})
    known = {"CONTINUOUS", "DASHED", "HIDDEN", "CENTER", "DASHDOT", "PHANTOM", "DOT"}
    for code, key in ((345, "type_ligne_cote"), (346, "type_ligne_attache")):
        nm = str(lts.get(str(vars_.get(code, "")).strip().upper(), "")).upper()
        nm = {"BYBLOCK": "CONTINUOUS", "BYLAYER": "CONTINUOUS"}.get(nm, nm)
        base_nm = next((k for k in known if nm.startswith(k)), None)
        if base_nm:
            out[key] = base_nm
    return out


def dim_def(d, scene, scale, h):
    """Définition de cote Wanderer (format de dessin_dim) d'une DIMENSION lue, ou None."""
    from .core import unit_info
    from .import_dxf import dxf_clean_text
    uf, ul = unit_info(scene)
    S = lambda q: Vector(tuple(float(x) * scale for x in q))
    n, ax, ay = _v(d["n"]).normalized(), _v(d["ax"]).normalized(), _v(d["ay"]).normalized()
    txt = d["text"]
    txt = "" if txt.strip() in ("", "<>") else dxf_clean_text(txt)
    base = {"axis": 2, "uf": uf, "ul": ul, "h": h, "right": list(ax), "towards": list(n),
            "uvn": [list(ax), list(ay), list(n)]}
    if txt:
        base["txt"] = txt
    k = d["type"]
    if k == DXF_ORDINATE:
        o, p, end = S(d[10]), S(d[13]), S(d[14])
        if (end - p).length < 1e-12:
            return None
        return dict(base, cls="dessin.cotation_ordinate", points=[list(o), list(p)], cur=list(end),
                    mode=1 if d.get("xtype") else 2)
    if k in (DXF_ROTATED, DXF_ALIGNED):
        p0, p1, b = S(d[13]), S(d[14]), S(d[10])
        if (p1 - p0).length < 1e-12:
            return None
        data = dict(base, cls="dessin.cotation", points=[list(p0), list(p1)], cur=list(b), mode=0)
        if k == DXF_ROTATED:
            t = math.radians(d["rot"])
            e = ax * math.cos(t) + ay * math.sin(t)
            if abs(math.sin(t)) < 1e-9:
                data["mode"] = 1
            elif abs(math.cos(t)) < 1e-9:
                data["mode"] = 2
            else:
                data["fixed_e"] = list(e)
        return data
    if k in (DXF_RADIUS, DXF_DIAMETER):
        if k == DXF_RADIUS:
            c, q = S(d[10]), S(d[15])
        else:
            a, q = S(d[10]), S(d[15])
            c = (a + q) * 0.5
        r = (q - c).length
        if r < 1e-12:
            return None
        u = (q - c) / r
        t = S(d[11]) - c
        reach = abs(t.dot(u)) if (t - n * t.dot(n)).length > 1e-12 else r * 0.5
        if k == DXF_RADIUS:
            reach = max(reach, r + d["leader"] * scale) if d["leader"] > 0 else reach
        cur = c + u * max(reach, 1e-9)
        return dict(base, cls="dessin.cotation_rayon", points=[list(c)], cur=list(cur), mode=0 if k == DXF_RADIUS else 1,
                    circ=[list(c), r, list(n), list(ax), list(ay)])
    # angles
    if k == DXF_ANG3P:
        c, a1, a2, arc = S(d[15]), S(d[13]), S(d[14]), S(d[10])
        return _angle_def(base, c, a1, a2, arc)
    l1a, l1b, l2a, l2b, arc = S(d[13]), S(d[14]), S(d[15]), S(d[10]), S(d[16])
    d1, d2 = l1b - l1a, l2b - l2a
    nn = d1.cross(d2)
    if nn.length < 1e-12:
        return None
    # sommet : intersection des deux droites (dans leur plan)
    w0 = l1a - l2a
    a_, b_, c_ = d1.dot(d1), d1.dot(d2), d2.dot(d2)
    dd, ee = d1.dot(w0), d2.dot(w0)
    den = a_ * c_ - b_ * b_
    if abs(den) < 1e-18:
        return None
    s = (b_ * ee - c_ * dd) / den
    c = l1a + d1 * s
    best = None
    for s1 in (1.0, -1.0):
        for s2 in (1.0, -1.0):
            e1, e2 = d1.normalized() * s1, d2.normalized() * s2
            ang = e1.angle(e2)
            wv = arc - c
            if wv.length < 1e-12:
                continue
            if abs(e1.angle(wv) + wv.angle(e2) - ang) < 1e-6:          # le point de l'arc est entre les deux côtés
                best = (e1, e2)
    if best is None:
        return None
    L = max(d1.length, d2.length, (arc - c).length)
    return _angle_def(base, c, c + best[0] * L, c + best[1] * L, arc)


def _angle_def(base, c, a1, a2, arc):
    a, b = a1 - c, a2 - c
    if a.length < 1e-12 or b.length < 1e-12:
        return None
    n = a.cross(b)
    if n.length < 1e-12:
        return None
    n = n.normalized()
    ua = a.normalized()
    va = n.cross(ua)
    theta = math.atan2(b.dot(va), b.dot(ua)) % (2.0 * math.pi)
    w = arc - c
    phi = math.atan2(w.dot(va), w.dot(ua)) % (2.0 * math.pi)
    mode = 0 if phi <= theta + 1e-9 else 1
    return dict(base, cls="dessin.cotation_angle", points=[list(c), list(a1), list(a2)], cur=list(arc), mode=mode)
