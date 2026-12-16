"""Wanderer CAD : Cotations, annotations, texte, mesures."""

import bpy
import json
import math
import numpy as np
from mathutils import Matrix, Vector

from .core import AXES3, TAU, UNIT_LABEL, UNIT_TO_M, plane_axes, plane_origin, scene_scale
from .drawing import _HOVER, find_window_region, project_px, px_scale, region_rv3d
from .linetypes import lt_resume, lt_suspend
from .base import DessinBase
from .selection import _project_region
from .settings import (
    _dim_replay_spec, _op_plane, arrow_extra, arrow_segs, arrow_style, build_cotation, dim_owner, dim_store_def,
    dimension_objects, dimstyle_snapshot, ensure_dim_styles, rebuild_dimension,
)


# --------------------------------------------------------------------------
# Texte des cotes : format des nombres (comme l'onglet Unités principales d'un style de cote), unités secondaires,
# tolérances, angles
# --------------------------------------------------------------------------

ALT_LABEL = {'MILLIMETERS': "mm", 'CENTIMETERS': "cm", 'METERS': "m", 'INCHES': "in", 'FEET': "ft"}


def round_to(v, step):
    """Arrondi au multiple de step le plus proche (0 : pas d'arrondi)."""
    if step and step > 0.0:
        from .units_text import round_half_up
        return round_half_up(v / step) * step
    return v


def fmt_num(v, dec, trail=False, lead=False, sep="."):
    """Nombre à dec décimales ; trail : zéros de fin retirés ; lead : 0.5 -> .5 ; sep : séparateur décimal."""
    from .units_text import fixed
    txt = fixed(v, dec)
    if trail and "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    if lead:
        if txt.startswith("0.") and len(txt) > 2:
            txt = txt[1:]
        elif txt.startswith("-0.") and len(txt) > 3:
            txt = "-" + txt[2:]
    if sep != ".":
        txt = txt.replace(".", sep)
    return txt


def length_text(st, v, label, metres=None, extras=True):
    """Texte d'une longueur v (déjà dans l'unité de la cote) : préfixe, nombre, unité, suffixe ; extras : tolérance et
    valeur en unité secondaire (metres : la longueur en mètres, pour l'unité secondaire)."""
    num = lambda x, d=None: fmt_num(x, st.decimales if d is None else d, st.supprimer_zeros, st.supprimer_zeros_tete,
                                     st.separateur)
    v = round_to(v, st.arrondi)
    unit = (" " + label) if st.unite and label else ""
    tol = st.tolerance if extras else 'NONE'
    if tol == 'LIMITS':
        hi = num(v + st.tol_plus)
        lo = num(v - st.tol_moins)
        txt = st.prefixe + hi + unit + st.suffixe + "\n" + st.prefixe + lo + unit + st.suffixe
    else:
        txt = st.prefixe + num(v) + unit + st.suffixe
        if tol == 'SYMMETRICAL':
            txt += " ±" + num(st.tol_plus, st.decimales_tol)
        elif tol == 'DEVIATION':
            txt += " +" + num(st.tol_plus, st.decimales_tol) + "/-" + num(st.tol_moins, st.decimales_tol)
    if extras and st.unites_alt and metres is not None:
        av = round_to(metres / UNIT_TO_M.get(st.unite_alt, 1.0), st.arrondi_alt)
        alt = "[" + fmt_num(av, st.decimales_alt, st.supprimer_zeros, st.supprimer_zeros_tete, st.separateur) + " " + \
            ALT_LABEL.get(st.unite_alt, "") + "]"
        txt += ("\n" if st.position_alt == 'BELOW' else " ") + alt
    return txt


def angle_text_of(st, deg):
    """Texte d'un angle (degrés) selon le format des angles du style."""
    dec = st.decimales_angle if st.decimales_angle >= 0 else st.decimales
    num = lambda x, d: fmt_num(x, d, st.supprimer_zeros, st.supprimer_zeros_tete, st.separateur)
    fmt = st.format_angle
    if fmt == 'DMS':
        total = abs(deg)
        from .units_text import round_half_up
        if dec <= 0:
            txt = num(total, 0) + "°"
        else:
            secs = total * 3600.0
            if dec == 1:
                m_all = round_half_up(secs / 60.0)
                txt = f"{m_all // 60}°{m_all % 60}'"
            else:
                q = 10 ** (dec - 2)
                s_all = round_half_up(secs * q) / q
                d_, rem = divmod(s_all, 3600.0)
                m_, sec = divmod(rem, 60.0)
                txt = f"{int(d_)}°{int(m_)}'" + num(sec, dec - 2) + '"'
        if deg < 0:
            txt = "-" + txt
    elif fmt == 'GRAD':
        txt = num(deg * 400.0 / 360.0, dec) + "g"
    elif fmt == 'RAD':
        txt = num(math.radians(deg), dec) + "r"
    else:
        txt = num(deg, dec) + "°"
    return st.prefixe + txt + st.suffixe


def text_width(text, h):
    """Largeur approchée d'un texte (la plus longue ligne)."""
    return max(len(t) for t in str(text).split("\n")) * 0.62 * h if text else 0.0


def text_box(loc, X, Y, text, h, halign='CENTER', valign='BOTTOM', margin=0.25):
    """Cadre autour d'un texte (tolérance « basique ») : 4 segments."""
    n = max(1, len(str(text).split("\n")))
    w = text_width(text, h) + 2 * margin * h
    ht = n * 1.2 * h + 2 * margin * h - 0.2 * h
    x0 = {'LEFT': -margin * h, 'RIGHT': -w + margin * h}.get(halign, -0.5 * w)
    top = {'BOTTOM': (n - 1) * 1.2 * h + h + margin * h, 'TOP': margin * h}.get(valign, 0.5 * ht)
    c = [loc + X * (x0 + dx) + Y * (top - dy) for dx, dy in ((0, 0), (w, 0), (w, ht), (0, ht))]
    return [(c[0], c[1]), (c[1], c[2]), (c[2], c[3]), (c[3], c[0])]


def clip_line(pieces, a, b, lo=-1e9, hi=1e9):
    """Morceaux (t0, t1) de la ligne a -> b (t en fractions de a -> b) gardés entre lo et hi, en segments."""
    out = []
    for t0, t1 in pieces:
        t0, t1 = max(t0, lo), min(t1, hi)
        if t1 - t0 > 1e-9:
            out.append((a + (b - a) * t0, a + (b - a) * t1))
    return out


def units_scene(scene, on_detail=True):
    """Scène dont les unités font foi pour « Scene default » : le modèle d'une mise en page pour une cote posée sur un
    détail (elle mesure le modèle) ; hors des détails, le papier (mm)."""
    if not on_detail:
        return scene
    try:
        from .layout import is_layout, model_of
        if is_layout(scene):
            return model_of(scene) or scene
    except (ImportError, AttributeError, ReferenceError):
        pass
    return scene


def imperial_dim_unit(scene, on_detail=True):
    """'FEET' / 'INCHES' quand les cotes s'écrivent en pieds et pouces (réglage de la cote, ou unités de la scène
    impériales avec « Scene default » ; mise en page : celles de son modèle), sinon None."""
    try:
        st = scene.dessin
        if st.unite_cote in ('FEET', 'INCHES'):
            return st.unite_cote
        if st.unite_cote == 'SCENE':
            us = units_scene(scene, on_detail).unit_settings
            if us.system == 'IMPERIAL' and us.length_unit in ('FEET', 'INCHES', 'ADAPTIVE'):
                return 'INCHES' if us.length_unit == 'INCHES' else 'FEET'
    except (AttributeError, ReferenceError):
        pass
    return None


def text_frame(st, te, nrm, right, towards, v, horizontal_u=None):
    """Repère du texte : (X, Y, Z) lisibles à l'écran. horizontal_u : direction « horizontale » du plan (texte horizontal)."""
    t = horizontal_u.copy() if horizontal_u is not None else te.copy()
    if t.dot(right) < 0 or (abs(t.dot(right)) < 1e-6 and t.dot(v) < 0):
        t = -t
    sign = 1.0 if nrm.dot(towards) >= 0 else -1.0
    Z = nrm * sign
    return t, Z.cross(t), Z


def linear_dim_geometry(st, op, p0, p1, a, b, e, f, nrm, u, v, h, text):
    """Dessin d'une cote linéaire comme un style de cote le règle : ligne de cote (masquable par moitié, dépassement des
    traits obliques), flèches (une par bout, à l'extérieur si la place manque), lignes d'attache (masquables, longueur
    fixe), texte (aligné, horizontal ou ISO ; au-dessus ou dans la ligne ; à côté si la place manque), cadre (tolérance
    basique). Retourne (segments, sortes, repère du texte, alignement vertical)."""
    gap, ext, arrow = st.decalage * h, st.prolongement * h, st.fleche_taille * h
    e1 = (a - p0).normalized() if (a - p0).length > 1e-9 else f
    e2 = (b - p1).normalized() if (b - p1).length > 1e-9 else f
    L = (b - a).length
    tw = text_width(text, h)
    nlines = max(1, len(text.split("\n")))
    # ---- ajustement : ce qui sort quand la place manque entre les lignes d'attache
    need_text = tw + 2.0 * st.ecart_texte * h
    need_arrows = 2.0 * arrow + 0.5 * h if st.fleche_style != 'AUCUN' else 0.0
    arrows_out = text_out = False
    fit = st.ajustement
    if fit != 'KEEP' and L < need_text + need_arrows:
        if fit == 'BEST':
            if L >= need_text:
                arrows_out = True
            elif L >= need_arrows:
                text_out = True
            else:
                arrows_out = text_out = True
        elif fit == 'ARROWS':
            arrows_out = True
            text_out = L < need_text
        elif fit == 'TEXT':
            text_out = True
            arrows_out = L < need_arrows
        else:
            arrows_out = text_out = True
    horiz = st.alignement_texte == 'HORIZONTAL' or (st.alignement_texte == 'ISO' and text_out)
    try:
        right, towards = op.screen_right()
    except AttributeError:
        right, towards = Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0))
    X, Y, Z = text_frame(st, e, nrm, right, towards, v, u if horiz else None)
    # ---- texte et coupure de la ligne de cote
    pieces = [(0.0, 1.0)]
    valign = 'BOTTOM'
    centered = horiz or st.position_texte == 'CENTRE'
    if not text_out:
        mid = (a + b) * 0.5
        if centered:
            loc, valign = mid, 'CENTER'
            # demi-largeur du texte le long de la ligne de cote (texte horizontal sur une ligne oblique : sa boîte)
            half = abs(X.dot(e)) * tw * 0.5 + abs(Y.dot(e)) * nlines * h * 0.6 + st.ecart_texte * h
            if L > 1e-12 and 2.0 * half < L:
                k = half / L
                pieces = [(0.0, 0.5 - k), (0.5 + k, 1.0)]
        else:
            loc = mid + Y * (st.ecart_texte * h)
    else:
        # texte à côté de la seconde ligne d'attache, sur un prolongement de la ligne de cote
        start = (arrow * 2.0 if arrows_out else arrow) + st.ecart_texte * h
        along = abs(X.dot(e)) * tw * 0.5 + abs(Y.dot(e)) * nlines * h * 0.6
        tc = b + e * (start + along)
        if centered:
            loc, valign = tc, 'CENTER'
            if L > 1e-12:
                pieces.append((1.0, 1.0 + (start - st.ecart_texte * h * 0.5) / L))
        else:
            loc = tc + Y * (st.ecart_texte * h)
            if L > 1e-12:
                pieces.append((1.0, 1.0 + (start + 2.0 * along) / L))
    if arrows_out and L > 1e-12:            # flèches dehors : courts prolongements de la ligne de cote
        k = 2.0 * arrow / L
        pieces.append((-k, 0.0))
        if not text_out:
            pieces.append((1.0, 1.0 + k))
    elif st.fleche_style == 'TRAIT' and st.depassement_cote > 0.0 and L > 1e-12:
        k = st.depassement_cote * h / L     # dépassement au-delà des traits obliques
        pieces = [(t0 - k if t0 <= 0.0 else t0, t1 + k if t1 >= 1.0 else t1) for t0, t1 in pieces]
    lo = 0.5 if st.masquer_cote1 else -1e9
    hi = 0.5 if st.masquer_cote2 else 1e9
    segs = clip_line(pieces, a, b, lo, hi)
    kinds = "d" * len(segs)
    # ---- lignes d'attache
    for hide, p_, q_, e_ in ((st.masquer_attache1, p0, a, e1), (st.masquer_attache2, p1, b, e2)):
        if hide:
            continue
        reach = (q_ - p_).length
        st0 = min(gap, reach)
        if st.attache_fixe:             # longueur fixe depuis la ligne de cote (sans dépasser le point mesuré)
            st0 = max(st0, reach - st.longueur_attache * h)
        segs.append((p_ + e_ * st0, q_ + e_ * ext))
        kinds += "e"
    # ---- flèches
    for tip, sgn, which, hide in ((a, 1.0, 1, st.masquer_cote1), (b, -1.0, 2, st.masquer_cote2)):
        if hide:
            continue
        inward = e * (sgn if not arrows_out else -sgn)
        for sg in arrow_segs(arrow_style(st, which), tip, inward, f, arrow, tick=(e + f)):
            segs.append(sg)
            kinds += "a"
    if st.tolerance == 'BASIC':
        for sg in text_box(loc, X, Y, text, h, 'CENTER', valign):
            segs.append(sg)
            kinds += "a"
    return segs, kinds, (X, Y, Z, loc), valign


def radial_dim_geometry(st, op, info, c, r, u, nrm, wl, mode):
    """Cote de rayon (mode 0), de diamètre (1) ou de rayon brisé (2) : (segments, sortes, repère, alignement, texte,
    valeur, hauteur)."""
    try:
        right, towards = op.screen_right()
    except AttributeError:
        right, towards = Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0))
    try:
        pu = Vector(plane_axes(getattr(op, "axis", 2))[0])
    except (TypeError, IndexError, ValueError):
        pu = Vector(info[3])
    pu = pu - nrm * pu.dot(nrm)
    pu = pu.normalized() if pu.length > 1e-6 else Vector(info[3])
    pv = nrm.cross(pu)
    h = op.text_height(c + u * r, u)
    arrow = st.fleche_taille * h
    f = nrm.cross(u)
    P = c + u * r
    segs, kinds = [], ""
    if mode == 1:
        text = "Ø" + op.text_for(2.0 * r)
        value = 2.0 * r
    else:
        text = "R" + op.text_for(r)
        value = r
    tw = text_width(text, h)
    nl = max(1, len(text.split("\n")))
    outside = wl > r and mode != 1
    horiz = st.alignement_texte == 'HORIZONTAL' or (st.alignement_texte == 'ISO' and outside)
    X, Y, Z = text_frame(st, u, nrm, right, towards, pv, pu if horiz else None)
    centered = horiz or st.position_texte == 'CENTRE'
    valign = 'CENTER' if centered else 'BOTTOM'
    if mode == 1:
        A, B = c - u * r, c + u * r
        loc = c if centered else c + Y * (st.ecart_texte * h)
        half = abs(X.dot(u)) * tw * 0.5 + abs(Y.dot(u)) * nl * h * 0.6 + st.ecart_texte * h
        if centered and 2.0 * half < 2.0 * r:
            main = [(A, c - u * half), (c + u * half, B)]
        else:
            main = [(A, B)]
        tips = [(A, u, 1), (B, -u, 2)]
    else:
        end = c + u * wl if outside else P
        if outside:
            along = abs(X.dot(u)) * tw * 0.5 + abs(Y.dot(u)) * nl * h * 0.6 + st.ecart_texte * h
            loc = end + u * along
            if not centered:
                loc = end + u * (along - st.ecart_texte * h) + Y * (st.ecart_texte * h)
                end = end + u * (2.0 * along - 2.0 * st.ecart_texte * h)      # la ligne passe sous le texte
            main = [(c, end)] if mode == 0 else []
        elif centered:
            loc = (c + P) * 0.5
            half = abs(X.dot(u)) * tw * 0.5 + abs(Y.dot(u)) * nl * h * 0.6 + st.ecart_texte * h
            main = [(c, loc - u * half), (loc + u * half, P)] if 2.0 * half < r else [(c, P)]
        else:
            loc = (c + P) * 0.5 + Y * (st.ecart_texte * h)
            main = [(c, P)]
        if mode == 2:
            # rayon brisé : la ligne part d'un centre déplacé (sur le bord de la vue de la cote) et se brise
            jog = st.angle_brisure
            cc = c + u * (r * 0.5)                # centre de remplacement, à mi-rayon
            m1 = cc + u * (r * 0.15)              # brisure : un zigzag à l'angle de brisure
            side = min(0.6 * h, 0.12 * r)
            along = min(2.0 * side * math.cos(jog) / max(math.sin(jog), 0.2), 0.2 * r)
            j1 = m1 + f * side
            j2 = j1 + u * along - f * (2.0 * side)
            back = j2 + f * side                  # retour sur l'axe de la cote
            main = [(cc, m1), (m1, j1), (j1, j2), (j2, back), (back, P)]
            if centered and not outside:          # le texte garde son passage dans la ligne
                half = abs(X.dot(u)) * tw * 0.5 + abs(Y.dot(u)) * nl * h * 0.6 + st.ecart_texte * h
                loc = back + (P - back) * 0.5
                if 2.0 * half < (P - back).length:
                    main = main[:-1] + [(back, loc - u * half), (loc + u * half, P)]
            if outside:
                main.append((P, c + u * wl))
        tips = [(P, -u, 1)]
    for sg in main:
        segs.append(sg)
        kinds += "d"
    for tip, inward, which in tips:
        for sg in arrow_segs(arrow_style(st, which), tip, inward, f, arrow):
            segs.append(sg)
            kinds += "a"
    if mode == 0 and st.marque_centre != 'NONE':
        sz = st.taille_centre * h
        for d_ in (pu, pv):
            segs.append((c - d_ * sz, c + d_ * sz))
            kinds += "a"
        if st.marque_centre == 'LINE':
            for d_ in (pu, -pu, pv, -pv):
                if r > 2.0 * sz:
                    segs.append((c + d_ * (2.0 * sz), c + d_ * (r + sz)))
                    kinds += "e"
    if st.tolerance == 'BASIC':
        for sg in text_box(loc, X, Y, text, h, 'CENTER', valign):
            segs.append(sg)
            kinds += "a"
    return segs, kinds, (X, Y, Z, loc), valign, text, value, h


class DESSIN_OT_cotation(DessinBase):
    bl_idname = "dessin.cotation"
    bl_label = "Dimension"
    bl_description = ("Measures and dimensions: two points then the position of the dimension line, with snapping. D: aligned / horizontal / vertical, X/Y/Z: lock axis. Stays active to chain measurements")

    TITLE = "Dimension"
    NEEDED = 3
    HAS_MODE = True
    MODES = ("Aligned", "Horizontal", "Vertical")
    mode = 0
    LOCK_3D = True      # Z : la mesure peut quitter le plan de construction (coter une hauteur en perspective)
    uvn = None          # plan de la cote s'il n'est pas le plan de construction (hauteur, ou cote reconstruite)
    _upright = False

    def lock_allowed(self):
        return len(self.points) == 1  # on verrouille la direction de la mesure, pas le placement de la ligne

    # ---- cote d'une hauteur : les deux points sont l'un au-dessus de l'autre ----
    def upright(self, d):
        """Vrai si d est perpendiculaire au plan de construction (à la précision près)."""
        n = plane_axes(self.axis)[2]
        h = d.dot(n)
        return abs(h) > 1e-9 and (d - n * h).length <= 1e-6 * max(1.0, abs(h))

    def update_cursor(self, context, event):
        if len(self.points) < 2 and getattr(self, "_upright", False):
            self.end_upright()                  # (point retiré : on retrouve le plan de construction)
        super().update_cursor(context, event)
        if len(self.points) == 1 and self.lock is None and self.cur is not None:
            sp = getattr(self, "_snap_pt", None)
            if sp is not None and self.snap_screen is not None and self.upright(sp - self.points[0]):
                # point accroché à l'aplomb du premier (bas et haut d'une arête verticale) : il garde sa hauteur, au lieu
                # d'être rabattu sur le premier point (longueur nulle)
                self.cur = sp.copy()
                self.refresh(context)

    def click(self, context):
        n0 = len(self.points)
        super().click(context)
        if n0 == 1 and len(self.points) == 2 and getattr(self, "uvn", None) is None and self.upright(self.points[1] - self.points[0]):
            # mesure perpendiculaire au plan de construction : la cote se pose dans le plan vertical qui fait le plus face
            # à la vue ; la ligne de cote se place en déplaçant la souris de côté
            u, v, n = plane_axes(self.axis)
            try:
                view = region_rv3d(self.region, self.area).view_rotation @ Vector((0.0, 0.0, -1.0))
            except (AttributeError, ReferenceError, TypeError):
                view = v.copy()
            h, w = (u, v) if abs(view.dot(v)) >= abs(view.dot(u)) else (v, u)
            self.uvn = (h.copy(), n.copy(), w.copy())
            self._upright = True
            self._dim_mode0 = self.mode         # la mesure suit les deux points (une cote « horizontale » serait nulle)
            self.mode = 0
            self.refresh(context)

    def end_upright(self):
        self.uvn = None
        self._upright = False
        self.mode = getattr(self, "_dim_mode0", self.mode)

    def reset_state(self):
        if getattr(self, "_upright", False):
            self.end_upright()
        super().reset_state()

    def prompt(self):
        n = len(self.points)
        m = self.MODES[self.mode]
        if n == 0:
            return f"first point to measure   [D: {m}]"
        if n == 1:
            return f"second point   [D: {m}]"
        return f"dimension line position   [D: {m}]   (click: create the dimension)"

    def unit_for_text(self):
        sc = bpy.context.scene
        st = sc.dessin
        if st.unite_cote == 'SCENE':
            md = units_scene(sc, bool(getattr(self, "lfac", None)))
            if md is sc:
                return self.unit_f, self.unit_label
            # mise en page : l'unité du modèle (une cote de 3 m d'un modèle en mètres se lit 3.00, pas 3000.00)
            mu = md.unit_settings
            if mu.system == 'NONE':
                mpu, label = 1.0, ""
            else:
                mpu, label = UNIT_TO_M.get(mu.length_unit, 1.0), UNIT_LABEL.get(mu.length_unit, "")
            return mpu / scene_scale(sc), label
        scale = scene_scale(sc)
        return UNIT_TO_M[st.unite_cote] / scale, UNIT_LABEL[st.unite_cote]

    def text_for(self, length, extras=True):
        st = bpy.context.scene.dessin
        sc = bpy.context.scene
        length = length * layout_dim_factor(self)      # mise en page : cote posée sur un détail = longueur du modèle
        length *= st.facteur_mesure
        arch = imperial_dim_unit(sc, bool(getattr(self, "lfac", None)))
        metres = length * scene_scale(sc)
        if arch is not None:
            # pieds et pouces (architectural) : 10' - 6 1/2", fractions au 1/2^décimales de pouce
            from .units_text import denom_for_precision, format_imperial
            txt = st.prefixe + format_imperial(metres, arch, denom_for_precision(st.decimales)) + st.suffixe
            if extras and st.unites_alt:
                alt = length_text(st, 0.0, "", metres, True).split("[", 1)
                if len(alt) == 2:
                    txt += ("\n[" if st.position_alt == 'BELOW' else " [") + alt[1]
            return txt
        factor, label = self.unit_for_text()
        return length_text(st, length / factor, label, metres, extras)

    def text_height(self, mid, e):
        st = bpy.context.scene.dessin
        from .settings import dim_text_height
        if st.taille_texte > 0.0:
            return dim_text_height(st)
        try:
            rv3d = region_rv3d(self.region, self.area)
            a = project_px(rv3d, self.region, mid)
            b = project_px(rv3d, self.region, mid + e)
            k = (b - a).length if a is not None and b is not None else 0.0  # pixels par unité
            if k > 1e-6:
                return 18.0 * px_scale() / k
        except (AttributeError, ReferenceError):
            pass
        return 0.1

    def screen_right(self):
        try:
            rv3d = region_rv3d(self.region, self.area)
            return rv3d.view_rotation @ Vector((1.0, 0.0, 0.0)), rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))
        except (AttributeError, ReferenceError):
            return Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0))

    def compute(self):
        n = len(self.points)
        self.dim_label = None
        if n == 0 or self.cur is None:
            return [], [], "", None
        st = bpy.context.scene.dessin
        u, v, nrm = _op_plane(self)
        p0 = self.points[0]
        if n == 1:
            d = self.cur - p0
            length = d.length
            if length < 1e-9:
                return [], [], "", None
            return [p0, self.cur], [], f"Length {self.text_for(length)}", None
        p1 = self.points[1]
        d = p1 - p0
        du, dv = d.dot(u), d.dot(v)
        fe = getattr(self, "fixed_e", None)
        if fe is not None:                      # cote continue / ligne de base : direction de la cote d'origine
            e = Vector(fe)
            e = e if d.dot(e) >= 0 else -e
        elif self.mode == 1:
            e = u if du >= 0 else -u
        elif self.mode == 2:
            e = v if dv >= 0 else -v
        else:
            ln = math.hypot(du, dv)
            if ln < 1e-9:
                return [], [], "", None
            e = (u * du + v * dv) / ln
        length = abs(d.dot(e))
        if length < 1e-9:
            return [], [], "", None
        f = nrm.cross(e)
        off = (self.cur - p0).dot(f)
        a = p0 + f * off
        b = p0 + e * d.dot(e) + f * off
        mid = (a + b) * 0.5
        h = self.text_height(mid, e)
        text = self.text_for(length)
        segs, kinds, frame, valign = linear_dim_geometry(st, self, p0, p1, a, b, e, f, nrm, u, v, h, text)
        self.dim_label = (frame[3], text)
        guides = [[x, y] for (x, y), k in zip(segs, kinds) if k != 'd']
        thickness = 0.05 * h * st.epaisseur_trait
        spec = ("dim", {"segments": segs, "kinds": kinds, "text": text, "length": length, "height": h, "valign": valign,
                        "frame": frame, "thickness": thickness})
        return [a, b], guides, f"Dimension {text}", spec

    def build(self, context, spec):
        if spec[0] == 'dim':
            return build_cotation(context, spec[1])
        return super().build(context, spec)

    def finish_shape(self, context):
        _, _, _, spec = self.compute()
        if spec is None:
            self.report({'WARNING'}, "Invalid dimension")
            return
        obj = self.build(context, spec)
        if obj is not None and spec[0] == 'dim':
            dim_store_def(obj, self, spec)
            from .param_shapes import associate_dimension
            associate_dimension(obj)         # (posée sur les points d'une forme : elle la suit, comme une cote associative)
        self.dim_label = None
        self.reset_state()  # la commande reste active : on enchaîne les mesures
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


def fit_circle_points(P, min_pts=6):
    """Cercle / arc passant par les points ordonnés P (n,3) : (c, r, n, e1, e2) ou None si ce n'est pas un cercle."""
    P = np.asarray(P, dtype=np.float64)
    if len(P) < min_pts:
        return None
    c0 = P.mean(axis=0)
    _u, sv, vt = np.linalg.svd(P - c0, full_matrices=False)
    n = vt[2]
    e1, e2 = vt[0], vt[1]
    x, y = (P - c0) @ e1, (P - c0) @ e2
    A = np.column_stack((2.0 * x, 2.0 * y, np.ones(len(x))))
    sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
    a, b, c = sol
    r2 = c + a * a + b * b
    if r2 <= 1e-18:
        return None
    r = math.sqrt(r2)
    res = np.abs(np.hypot(x - a, y - b) - r).max()
    extent = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0)))
    if res > 0.02 * r or r > 20.0 * max(extent, 1e-12):
        return None
    return c0 + a * e1 + b * e2, r, n, e1, e2


class _EdgeAdj:
    """Voisinage des segments par extrémité : {clé de sommet: [(arête, extrémité)]} servi à la demande, à partir de clés
    entières triées (numpy) et d'une recherche dichotomique. Remplace un dictionnaire Python de tous les segments, qui
    demandait plus de 2 secondes à construire dans une scène de 300 000 segments."""
    _M = (73856093, 19349663, 83492791)

    def __init__(self, edges):
        q = np.round(np.asarray(edges, dtype=np.float64).reshape(-1, 3) * 1e5).astype(np.int64)   # arête i : lignes 2i et 2i+1
        self.q = q
        h = (q[:, 0] * self._M[0]) ^ (q[:, 1] * self._M[1]) ^ (q[:, 2] * self._M[2])
        self.order = np.argsort(h, kind='stable')
        self.h = h[self.order]

    def get(self, key, default=()):
        k = np.array(key, dtype=np.int64)
        hv = (k[0:1] * self._M[0]) ^ (k[1:2] * self._M[1]) ^ (k[2:3] * self._M[2])
        lo = int(np.searchsorted(self.h, hv[0], side='left'))
        hi = int(np.searchsorted(self.h, hv[0], side='right'))
        out = []
        for j in self.order[lo:hi].tolist():
            if self.q[j, 0] == key[0] and self.q[j, 1] == key[1] and self.q[j, 2] == key[2]:
                out.append((j // 2, j % 2))
        return out if out else default


ARC_STEP_MAX = math.radians(15.0)      # un arc est fait de petits segments : au plus 15° chacun (un congé : 2,5°)
ARC_MIN_PTS = 4                        # points sur le même cercle qu'il faut pour reconnaître un arc dans une chaîne


def arc_run(P, i0):
    """Arc de cercle dont fait partie le segment P[i0] - P[i0+1] d'une chaîne de points ordonnés qui, entière, n'est pas
    un cercle : le congé d'une polyligne, le coin d'un rectangle arrondi. Les points d'un congé sont sur son cercle ; les
    segments droits qui le prolongent en sortent tout de suite (ils sont tangents), et un segment bien plus long que
    ceux de l'arc n'en fait pas partie (la corde qui referme un arc).
    Retourne (a, b), indices du premier et du dernier point de l'arc, ou None."""
    P = np.asarray(P, dtype=np.float64)
    n = len(P)
    if n < ARC_MIN_PTS or i0 < 0 or i0 + 1 >= n:
        return None
    noise = 2e-6 * max(float(np.abs(P).max()), 1e-12)        # (points de courbe : nombres en simple précision)
    best = None
    for s in (i0 - 1, i0):                                   # trois points de suite qui contiennent le segment de départ
        if s < 0 or s + 2 >= n:
            continue
        A = P[s]
        u, v = P[s + 1] - A, P[s + 2] - A
        w = np.cross(u, v)
        w2 = float(w @ w)
        if w2 < 1e-30:
            continue                                         # points alignés : pas un arc
        c = A + (np.cross(w, u) * float(v @ v) + np.cross(v, w) * float(u @ u)) / (2.0 * w2)
        r = float(np.linalg.norm(A - c))
        nrm = w / math.sqrt(w2)
        l0, l1 = float(np.linalg.norm(u)), float(np.linalg.norm(P[s + 2] - P[s + 1]))
        if r < 1e-12 or max(l0, l1) > 2.0 * r * math.sin(ARC_STEP_MAX / 2.0) or min(l0, l1) < 0.5 * max(l0, l1):
            continue                                         # segments trop grands pour ce rayon (un angle, pas un arc), ou
                                                             # très inégaux (une droite suivie du début d'un arc)
        tol = max(5e-4 * r, noise)
        step_max = 2.0 * max(l0, l1)

        def on(k, prev):
            d = P[k] - c
            return (abs(float(np.linalg.norm(d)) - r) <= tol and abs(float(d @ nrm)) <= tol
                    and float(np.linalg.norm(P[k] - P[prev])) <= step_max)
        a, b = s, s + 2
        while a > 0 and on(a - 1, a):
            a -= 1
        while b < n - 1 and on(b + 1, b):
            b += 1
        if a <= i0 and b >= i0 + 1 and b - a + 1 >= ARC_MIN_PTS and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    return best


def edge_chain_circle(edges, adj, e0, cos_min=0.55, limit=20000):
    """Suit à partir de l'arête e0 les arêtes qui se prolongent sans angle vif, puis ajuste un cercle. Si la chaîne
    entière n'en est pas un (polyligne avec un congé, rectangle arrondi), c'est l'arc où se trouve e0 qui est rendu.
    adj : {clé de sommet: [(arête, extrémité)]}. Retourne (c, r, n, e1, e2, points ordonnés, tol) ou None."""
    def key(pt):
        return (round(pt[0] * 1e5), round(pt[1] * 1e5), round(pt[2] * 1e5))
    seen = {e0}
    pts = [edges[e0][0], edges[e0][1]]
    front = 0                      # points ajoutés avant l'arête de départ : elle relie pts[front] et pts[front + 1]
    closed = False
    for end in (1, 0):
        cur, cend = e0, end
        for _ in range(limit):
            tip = edges[cur][cend]
            tail = edges[cur][1 - cend]
            d_in = tip - tail
            ln = np.linalg.norm(d_in)
            if ln < 1e-12:
                break
            d_in = d_in / ln
            best, best_dot = None, cos_min
            for (e, ei) in adj.get(key(tip), ()):
                if e in seen:
                    continue
                other = edges[e][1 - ei]
                d_out = other - tip
                lo = np.linalg.norm(d_out)
                if lo < 1e-12:
                    continue
                dot = float(d_in @ d_out) / lo
                if dot > best_dot:
                    best, best_dot = (e, ei), dot
            if best is None:
                if any(e == e0 and True for (e, _i) in adj.get(key(tip), ()) if e != cur) and len(seen) > 2:
                    closed = True
                break
            e, ei = best
            seen.add(e)
            nxt = edges[e][1 - ei]
            if end == 1:
                pts.append(nxt)
            else:
                pts.insert(0, nxt)
                front += 1
            cur, cend = e, 1 - ei
    P = np.array(pts)
    fit = fit_circle_points(P) if len(pts) >= 6 else None
    if fit is None:
        # pas un cercle entier : l'arc dont fait partie l'arête de départ (congé d'une polyligne, coin arrondi)
        i0 = front
        if len(P) > 3 and np.allclose(P[0], P[-1], atol=2e-5):      # contour fermé : on le rouvre à l'opposé de l'arête
            Q = P[:-1]
            shift = len(Q) // 2
            P, i0 = np.roll(Q, shift, axis=0), (front + shift) % len(Q)
            if i0 + 1 >= len(P):
                return None
        run = arc_run(P, i0)
        if run is None:
            return None
        P = P[run[0]:run[1] + 1]
        fit = fit_circle_points(P, min_pts=ARC_MIN_PTS)
        if fit is None:
            return None
    c, r, n, e1, e2 = fit
    steps = np.linalg.norm(np.diff(P, axis=0), axis=1)
    return (c, r, n, e1, e2, P, max(2.0 * float(np.median(steps)), 1e-6))


class DESSIN_OT_cotation_rayon(DessinBase):
    bl_idname = "dessin.cotation_rayon"
    bl_label = "Radius / Diameter"
    bl_description = ("Radius or diameter dimension: click a circle, an arc or a fillet (the rounded corner of a polyline), then "
                      "the position of the dimension. D: radius / diameter. Stays active to chain dimensions")

    TITLE = "Radius / Diameter"
    NEEDED = 2
    HAS_MODE = True
    MODES = ("Radius", "Diameter", "Jogged radius")
    mode = 0
    PLANAR = False
    LOCK_OK = False

    unit_for_text = DESSIN_OT_cotation.unit_for_text
    text_for = DESSIN_OT_cotation.text_for
    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right

    def lock_allowed(self):
        return False

    def prompt(self):
        m = self.MODES[self.mode]
        if not self.points:
            return f"click a circle, an arc or a fillet   [D: {m}]"
        return f"position of the dimension   [D: {m}]   (click: create the dimension)"

    def invoke(self, context, event):
        self.circ = None
        self._mouse = None
        self.dim_label = None
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    def find_circle(self):
        """Cercle / arc le plus proche du curseur (en pixels), ou None."""
        data = getattr(self, "snap_data", None)
        circles = getattr(data, "circles", ())
        if self._mouse is None or self.region is None:
            return None
        try:
            rv3d = region_rv3d(self.region, self.area)
            persp = np.array(rv3d.perspective_matrix, dtype=np.float64)
        except (AttributeError, ReferenceError):
            return None
        mx, my = self._mouse
        if circles:
            # tous les cercles sont projetés à l'écran une seule fois par vue (et non un par un à chaque mouvement de souris :
            # un plan de plusieurs centaines de cercles ramait)
            sig = (persp.tobytes(), self.region.width, self.region.height)
            cs = getattr(self, "_circ_scr", None)
            if cs is None or cs[0] != sig or cs[1] is not circles:
                try:
                    P = np.vstack([np.asarray(info[5], dtype=np.float64).reshape(-1, 3) for info in circles])
                    owner = np.repeat(np.arange(len(circles)), [len(info[5]) for info in circles])
                    sx, sy, ok = _project_region(P, persp, self.region)
                    cs = (sig, circles, sx, sy, ok, owner)
                except (ValueError, TypeError):
                    cs = (sig, circles, None, None, None, None)
                self._circ_scr = cs
            if cs[2] is not None and len(cs[2]):
                d = np.hypot(cs[2] - mx, cs[3] - my)
                d[~cs[4]] = np.inf
                i = int(np.argmin(d))
                if float(d[i]) < 25.0 * px_scale():
                    return circles[int(cs[5][i])]
        return self.find_edge_circle(data, persp, mx, my)

    def find_edge_circle(self, data, persp, mx, my):
        """Cercle ou arc formé par des arêtes de maillage / de courbe sous le curseur (formes en mode « Mesh »)."""
        edges = getattr(data, "edges", None)
        if edges is None or len(edges) < 6:
            return None
        # projection écran de tous les segments : une fois par vue, pas à chaque mouvement de souris
        sig = (persp.tobytes(), self.region.width, self.region.height)
        es = getattr(self, "_edge_scr", None)
        if es is None or es[0] != sig or es[1] is not edges:
            sxa, sya, oka = _project_region(edges[:, 0], persp, self.region)
            sxb, syb, okb = _project_region(edges[:, 1], persp, self.region)
            es = (sig, edges, sxa, sya, sxb, syb, oka & okb, np.minimum(sxa, sxb), np.maximum(sxa, sxb),
                  np.minimum(sya, syb), np.maximum(sya, syb))
            self._edge_scr = es
        _s, _e, sxa, sya, sxb, syb, eok, exmin, exmax, eymin, eymax = es
        R = 14.0 * px_scale()
        cand = np.nonzero(eok & (exmin <= mx + R) & (exmax >= mx - R) & (eymin <= my + R) & (eymax >= my - R))[0]
        if not len(cand):
            return None
        ax, ay = sxa[cand], sya[cand]
        dx, dy = sxb[cand] - ax, syb[cand] - ay
        l2 = dx * dx + dy * dy
        t = np.clip(((mx - ax) * dx + (my - ay) * dy) / np.where(l2 > 1e-12, l2, 1.0), 0.0, 1.0)
        dist = np.hypot(ax + t * dx - mx, ay + t * dy - my)
        j = int(np.argmin(dist))
        if dist[j] > R:
            return None
        e0 = int(cand[j])
        cache = getattr(self, "_edge_cache", None)
        if cache is None or cache[0] is not edges:
            cache = (edges, _EdgeAdj(edges), {})
            self._edge_cache = cache
        _e, adj, found = cache
        if e0 not in found:
            found[e0] = edge_chain_circle(edges, adj, e0)
        return found[e0]

    def geometry(self, info, q):
        """(c, r, u, n) : centre, rayon, direction du centre vers q dans le plan du cercle, normale."""
        c, r, n, e1, e2, _P, _tol = info
        c, n, e1 = Vector(c), Vector(n), Vector(e1)
        qv = Vector(q)
        w = qv - c
        w = w - n * w.dot(n)
        u = w.normalized() if w.length > 1e-9 else e1
        return c, float(r), u, n, w.length

    def compute(self):
        self.dim_label = None
        if self.cur is None:
            return [], [], "", None
        st = bpy.context.scene.dessin
        if not self.points:
            info = self.find_circle()
            self.circ = info
            if info is None:
                return [], [], "No circle, arc or fillet under the cursor", None
            P = [Vector(p) for p in info[5]]
            r = float(info[1])
            val = 2.0 * r if self.mode == 1 else r
            return P, [], ("Ø " if self.mode == 1 else "R ") + self.text_for(val), None
        info = self.circ
        if info is None:
            return [], [], "", None
        c, r, u, nrm, wl = self.geometry(info, self.cur)
        if r < 1e-9:
            return [], [], "", None
        segs, kinds, frame, valign, text, value, h = radial_dim_geometry(st, self, info, c, r, u, nrm, wl, self.mode)
        self.dim_label = (frame[3], text)
        thickness = 0.05 * h * st.epaisseur_trait
        spec = ("dim", {"segments": segs, "kinds": kinds, "text": text, "length": value, "height": h, "valign": valign,
                        "frame": frame, "thickness": thickness})
        main = [sg for sg, k in zip(segs, kinds) if k == 'd']
        segs = main + [sg for sg, k in zip(segs, kinds) if k != 'd']
        ring = [Vector(p) for p in info[5]]
        return ring, [list(s) for s in segs[len(main):]], f"{text}", spec

    def click(self, context):
        if not self.points:
            if self.find_circle() is None:
                self.report({'INFO'}, "Click a circle, an arc or a fillet")
                return
            self.circ = self.find_circle()
            self.points.append(Vector(self.circ[0]))
            self.refresh(context)
            return
        self.finish_shape(context)

    def build(self, context, spec):
        if spec[0] == 'dim':
            return build_cotation(context, spec[1])
        return super().build(context, spec)

    def finish_shape(self, context):
        _, _, _, spec = self.compute()
        if spec is None:
            self.report({'WARNING'}, "Invalid dimension")
            return
        obj = self.build(context, spec)
        if obj is not None and spec[0] == 'dim':
            dim_store_def(obj, self, spec)
        self.dim_label = None
        self.circ = None
        self.reset_state()
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_center_mark(DessinBase):
    bl_idname = "dessin.center_mark"
    bl_label = "Center Mark"
    bl_description = ("Like DimCenterMark: click a circle, an arc or an ellipse to put a center mark on it. "
                      "D: small cross / center lines going past the curve. Stays active to chain marks")

    TITLE = "Center Mark"
    NEEDED = 2
    HAS_MODE = True
    MODES = ("Cross", "Center lines")
    mode = 0
    PLANAR = False
    LOCK_OK = False

    text_height = DESSIN_OT_cotation.text_height
    find_circle = DESSIN_OT_cotation_rayon.find_circle
    find_edge_circle = DESSIN_OT_cotation_rayon.find_edge_circle

    def lock_allowed(self):
        return False

    def prompt(self):
        return f"click a circle, an arc or an ellipse   [D: {self.MODES[self.mode]}]   (click: create the center mark)"

    def invoke(self, context, event):
        self._mouse = None
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    def mark_spec(self, info):
        c, r, n, e1, _e2, _P, _tol = info
        c, n, e1 = Vector(c), Vector(n), Vector(e1)
        if r < 1e-9:
            return None, []
        try:
            ux = Vector(plane_axes(self.axis)[0])
        except (TypeError, IndexError, ValueError):
            ux = e1
        ux = ux - n * ux.dot(n)
        if ux.length < 1e-6:
            ux = e1
        ux.normalize()
        uy = n.cross(ux)
        st = bpy.context.scene.dessin
        h = self.text_height(c, ux)
        half = min(2.0 * h, 0.35 * r) if self.mode == 0 else 1.25 * float(r)
        segs = [(c - ux * half, c + ux * half), (c - uy * half, c + uy * half)]
        spec = ("dim", {"segments": segs, "text": "", "length": float(r), "height": h, "frame": (ux, uy, n, c),
                        "thickness": 0.05 * h * st.epaisseur_trait, "name": "Center mark", "notext": True})
        return spec, segs

    def compute(self):
        if self.cur is None:
            return [], [], "", None
        info = self.find_circle()
        if info is None:
            return [], [], "No circle, arc or ellipse under the cursor", None
        spec, segs = self.mark_spec(info)
        ring = [Vector(p) for p in info[5]]
        return ring, [list(s_) for s_ in segs], "Center mark", spec

    def click(self, context):
        _ring, _segs, _txt, spec = self.compute()
        if spec is None:
            self.report({'INFO'}, "Click a circle, an arc or an ellipse")
            return
        build_cotation(context, spec[1])
        self.reset_state()
        self.refresh(context)


class DESSIN_OT_cotation_angle(DessinBase):
    bl_idname = "dessin.cotation_angle"
    bl_label = "Angular Dimension"
    bl_description = ("Angle dimension: click the vertex, a point on the first side, a point on the second side, then the position of the arc. "
                      "D: inner / reflex angle. Stays active to chain dimensions")

    TITLE = "Angular Dimension"
    NEEDED = 4
    HAS_MODE = True
    MODES = ("Inner angle", "Reflex angle")
    mode = 0
    PLANAR = False
    LOCK_OK = False

    unit_for_text = DESSIN_OT_cotation.unit_for_text
    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right

    def lock_allowed(self):
        return False

    def prompt(self):
        n = len(self.points)
        m = self.MODES[self.mode]
        if n == 0:
            return f"vertex of the angle   [D: {m}]"
        if n == 1:
            return f"point on the first side   [D: {m}]"
        if n == 2:
            return f"point on the second side   [D: {m}]"
        return f"position of the arc   [D: {m}]   (click: create the dimension)"

    def angle_text(self, deg):
        return angle_text_of(bpy.context.scene.dessin, deg)

    def geometry(self):
        """(c, ua, va, sweep, R, normale, legs) ou None."""
        c, p1, p2 = self.points[0], self.points[1], self.points[2]
        a, b = p1 - c, p2 - c
        la, lb = a.length, b.length
        if la < 1e-9 or lb < 1e-9:
            return None
        nrm = a.cross(b)
        if nrm.length < 1e-9 * la * lb:
            nrm = plane_axes(self.axis)[2].copy()
        else:
            nrm = nrm.normalized()
        ua = a.normalized()
        va = nrm.cross(ua)
        theta = math.atan2(b.dot(va), b.dot(ua)) % TAU
        sweep = theta if self.mode == 0 else theta - TAU
        w = self.cur - c
        w = w - nrm * w.dot(nrm)
        R = w.length if w.length > 1e-9 else 0.5 * min(la, lb)
        return c, ua, va, sweep, R, nrm, (la, lb)

    def compute(self):
        self.dim_label = None
        n = len(self.points)
        if n == 0 or self.cur is None:
            return [], [], "", None
        c = self.points[0]
        if n == 1:
            return [c, self.cur], [], "", None
        if n == 2:
            return [self.points[1], c, self.cur], [], "", None
        st = bpy.context.scene.dessin
        geo = self.geometry()
        if geo is None or abs(geo[3]) < 1e-6:
            return [], [], "", None
        c, ua, va, sweep, R, nrm, legs = geo
        sgn = 1.0 if sweep >= 0 else -1.0
        deg = abs(math.degrees(sweep))
        text = self.angle_text(deg)
        amid = sweep * 0.5
        dm = ua * math.cos(amid) + va * math.sin(amid)
        mid = c + dm * R
        h = self.text_height(mid, dm)
        gap, ext, arrow = st.decalage * h, st.prolongement * h, st.fleche_taille * h
        right, towards = self.screen_right()
        te = (-ua * math.sin(amid) + va * math.cos(amid)) * sgn
        horiz = st.alignement_texte == 'HORIZONTAL'
        pu = plane_axes(self.axis)[0]
        pu = pu - nrm * pu.dot(nrm)
        X, Y, Z = text_frame(st, te, nrm, right, towards, nrm.cross(te), pu.normalized() if horiz and pu.length > 1e-6 else None)

        def arc_pairs(t0, t1):
            k = max(2, int(abs(t1 - t0) / (math.pi / 48)) + 1)
            pts = [c + (ua * math.cos(t0 + (t1 - t0) * i / k) + va * math.sin(t0 + (t1 - t0) * i / k)) * R for i in range(k + 1)]
            return list(zip(pts[:-1], pts[1:]))

        centered = horiz or st.position_texte == 'CENTRE'
        tw = text_width(text, h)
        lo_t, hi_t = (0.0, sweep) if sweep >= 0 else (sweep, 0.0)
        cut = None
        if centered:
            along = abs(X.dot(te)) * tw * 0.5 + abs(Y.dot(te)) * h * 0.6 + st.ecart_texte * h
            half = min(abs(sweep) * 0.45, along / max(R, 1e-9))
            cut = (amid - half, amid + half)
        # moitiés de l'arc : côté du premier point (0 -> amid), du second (amid -> sweep), masquables
        spans = []
        for s0, s1, hide in ((0.0, amid, st.masquer_cote1), (amid, sweep, st.masquer_cote2)):
            if hide:
                continue
            p0_, p1_ = min(s0, s1), max(s0, s1)
            if cut is not None:
                c0, c1 = min(cut), max(cut)
                for q0, q1 in ((p0_, min(p1_, c0)), (max(p0_, c1), p1_)):
                    if q1 - q0 > 1e-9:
                        spans.append((q0, q1))
            else:
                spans.append((p0_, p1_))
        main = []
        for q0, q1 in spans:
            main += arc_pairs(q0, q1)
        segs = list(main)
        kinds = "d" * len(segs)
        d1 = ua
        d2 = ua * math.cos(sweep) + va * math.sin(sweep)
        for d_i, L, hide in ((d1, legs[0], st.masquer_attache1), (d2, legs[1], st.masquer_attache2)):
            if R > L + gap and not hide:
                st0 = L + gap
                if st.attache_fixe:
                    st0 = max(st0, R - st.longueur_attache * h)
                segs.append((c + d_i * st0, c + d_i * (R + ext)))
                kinds += "e"
        tg0 = va * sgn
        tg1 = (-ua * math.sin(sweep) + va * math.cos(sweep)) * -sgn
        for tip, inward, side, which, hide in ((c + d1 * R, tg0, d1, 1, st.masquer_cote1),
                                               (c + d2 * R, tg1, d2, 2, st.masquer_cote2)):
            if hide:
                continue
            for sg in arrow_segs(arrow_style(st, which), tip, inward, side, arrow):
                segs.append(sg)
                kinds += "a"
        if centered:
            loc, valign = mid, 'CENTER'
        elif Y.dot(dm) >= 0:
            loc, valign = mid + Y * (st.ecart_texte * h), 'BOTTOM'
        else:
            loc, valign = mid - Y * (st.ecart_texte * h), 'TOP'
        self.dim_label = (loc, text)
        thickness = 0.05 * h * st.epaisseur_trait
        spec = ("dim", {"segments": segs, "kinds": kinds, "text": text, "length": deg, "height": h, "valign": valign,
                        "frame": (X, Y, Z, loc), "thickness": thickness})
        pre = [a for a, _b in main] + ([main[-1][1]] if main else [])
        return pre, [list(x) for x in segs[len(main):]], f"Angle {text}", spec

    def build(self, context, spec):
        if spec[0] == 'dim':
            return build_cotation(context, spec[1])
        return super().build(context, spec)

    def click(self, context):
        if len(self.points) == 3 and self.points[0] is not None:
            if self.cur is None:
                return
            self.finish_shape(context)
            return
        if self.cur is None:
            return
        if self.points and (self.cur - self.points[-1]).length < 1e-9:
            return
        self.points.append(self.cur.copy())
        self.refresh(context)

    def finish_shape(self, context):
        _, _, _, spec = self.compute()
        if spec is None:
            self.report({'WARNING'}, "Invalid angle")
            return
        obj = self.build(context, spec)
        if obj is not None and spec[0] == 'dim':
            dim_store_def(obj, self, spec)
        self.dim_label = None
        self.reset_state()
        self.refresh(context)

    def invoke(self, context, event):
        self.dim_label = None
        return super().invoke(context, event)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


# ---- Cotations avancées : continue / ligne de base, ordonnée, longueur d'arc, déplacement d'une cote posée ----

def pick_dimension_at(op, kinds=None, px=16.0):
    """Cote sous le curseur (objet courbe portant sa définition), ou None."""
    mouse = getattr(op, "_mouse", None)
    if mouse is None or op.region is None:
        return None
    try:
        rv3d = region_rv3d(op.region, op.area)
    except (AttributeError, ReferenceError):
        return None
    m = Vector(mouse)
    best, best_d = None, px * px_scale()
    for o in dimension_objects():
        try:
            if o.type != 'CURVE' or "dessin_dim" not in o.keys() or not o.visible_get():
                continue
            if kinds is not None and _norm_cls(json.loads(o["dessin_dim"]).get("cls")) not in kinds:
                continue
            mw = o.matrix_world
            for sp in o.data.splines:
                pts = [project_px(rv3d, op.region, mw @ Vector(p.co[:3])) for p in sp.points]
                for a, b in zip(pts, pts[1:]):
                    if a is None or b is None:
                        continue
                    ab = b - a
                    t = max(0.0, min(1.0, (m - a).dot(ab) / max(ab.length_squared, 1e-12)))
                    d = (a + ab * t - m).length
                    if d < best_d:
                        best, best_d = o, d
            for ch in o.children:
                q = project_px(rv3d, op.region, ch.matrix_world.translation)
                if q is not None and (q - m).length < best_d:
                    best, best_d = o, (q - m).length
        except (ReferenceError, ValueError, KeyError, AttributeError):
            continue
    return best


def _dim_segments_world(spec):
    if spec is None or spec[0] != 'dim':
        return []
    return [(Vector(a), Vector(b)) for a, b in spec[1]["segments"]]


def _make_dim_from_def(context, data):
    """Crée une cote à partir d'une définition (même format que celle mémorisée par les outils de cote). Sans style :
    celui des nouvelles cotes."""
    from .settings import current_dim_style, dim_style_values
    st = context.scene.dessin
    if not data.get("style"):
        data = dict(data, style=current_dim_style(st))
    with dim_style_values(st, data["style"]):
        spec = _dim_replay_spec(data)
        if spec is None or spec[0] != 'dim':
            return None
        obj = build_cotation(context, spec[1])
    obj["dessin_dim"] = json.dumps(data)
    if "shape" not in data:
        from .param_shapes import associate_dimension
        associate_dimension(obj)
    return obj


def _lin_dir(data):
    """Direction mesurée d'une cote linéaire mémorisée."""
    if data.get("fixed_e"):
        return Vector(data["fixed_e"]).normalized()
    if data.get("uvn"):
        u, v, n = (Vector(x) for x in data["uvn"])
    else:
        u, v, n = plane_axes(data.get("axis", 2))
    p0, p1 = Vector(data["points"][0]), Vector(data["points"][1])
    d = p1 - p0
    mode = data.get("mode", 0)
    if mode == 1:
        return u
    if mode == 2:
        return v
    w = u * d.dot(u) + v * d.dot(v)
    return w.normalized() if w.length > 1e-12 else u


class DESSIN_OT_cotation_chain(DessinBase):
    bl_idname = "dessin.cotation_chain"
    bl_label = "Continue Dimension"
    bl_description = ("Chained dimensions, like DimContinue / DimBaseline: click a linear dimension, then the next points. "
                      "D: continue (end to end) / baseline (all from the first point, stacked). Stays active")

    TITLE = "Continue Dimension"
    NEEDED = 2
    HAS_MODE = True
    MODES = ("Continue", "Baseline")
    mode = 0
    LOCK_OK = False

    def lock_allowed(self):
        return False

    def prompt(self):
        if self._base is None:
            return f"click a linear dimension to continue from   [D: {self.MODES[self.mode]}]"
        return f"next point   [D: {self.MODES[self.mode]}]   (Enter: finish)"

    def invoke(self, context, event):
        self._mouse = None
        self._base = None
        self._prev = None
        self._k = 0
        self.hilite = []
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    def new_def(self):
        b = self._base
        if b is None or self.cur is None:
            return None
        data = dict(b)
        data.pop("txt", None)
        e = _lin_dir(b)
        u, v, n = (Vector(x) for x in b["uvn"]) if b.get("uvn") else plane_axes(b.get("axis", 2))
        f = n.cross(e)
        p0 = Vector(b["points"][0])
        cur0 = Vector(b["cur"])
        data["fixed_e"] = [float(x) for x in e]
        if self.mode == 0:
            data["points"] = [list(self._prev), [float(x) for x in self.cur]]
            data["cur"] = list(cur0)
        else:
            off0 = (cur0 - p0).dot(f)
            sgn = 1.0 if off0 >= 0 else -1.0
            st = bpy.context.scene.dessin
            from .settings import dim_text_height
            h = dim_text_height(st) or float(b["h"])
            data["points"] = [list(p0), [float(x) for x in self.cur]]
            data["cur"] = list(cur0 + f * (sgn * st.espacement_base * h * (self._k + 1)))
        if (Vector(data["points"][1]) - Vector(data["points"][0])).dot(e) == 0:
            return None
        return data

    def compute(self):
        self.hilite = []
        if self._base is None:
            o = pick_dimension_at(self, kinds=("dessin.cotation", "dessin.cotation_chain"))
            if o is not None:
                mw = o.matrix_world
                self.hilite = [(mw @ Vector(sp.points[0].co[:3]), mw @ Vector(sp.points[-1].co[:3])) for sp in o.data.splines]
                return [], [], "Linear dimension", None
            return [], [], "No linear dimension under the cursor", None
        data = self.new_def()
        if data is None:
            return [], [], "", None
        spec = _dim_replay_spec(data)
        segs = _dim_segments_world(spec)
        self.dim_label = (Vector(spec[1]["frame"][3]), spec[1]["text"]) if spec else None
        return [], [[a, b] for a, b in segs], self.MODES[self.mode], spec

    def click(self, context):
        if self._base is None:
            o = pick_dimension_at(self, kinds=("dessin.cotation", "dessin.cotation_chain"))
            if o is None:
                self.report({'INFO'}, "Click a linear dimension")
                return
            self._base = json.loads(o["dessin_dim"])
            self._base["cls"] = "dessin.cotation"
            self._prev = list(self._base["points"][1])
            self._k = 0
            self.refresh(context)
            return
        data = self.new_def()
        if data is None:
            return
        obj = _make_dim_from_def(context, data)
        if obj is None:
            self.report({'WARNING'}, "Invalid dimension")
            return
        self._prev = [float(x) for x in self.cur]
        self._k += 1
        self.dim_label = None
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        self.hilite = []
        super().cleanup(context)


class DESSIN_OT_cotation_ordinate(DessinBase):
    bl_idname = "dessin.cotation_ordinate"
    bl_label = "Ordinate Dimension"
    bl_description = ("Like DimOrdinate: click the base point (datum), then for each feature the point and the end of the leader. "
                      "The leader direction chooses X or Y (D: auto / X / Y). Stays active on the same datum")

    TITLE = "Ordinate Dimension"
    NEEDED = 3
    HAS_MODE = True
    MODES = ("Auto", "X datum", "Y datum")
    mode = 0
    LOCK_OK = False

    unit_for_text = DESSIN_OT_cotation.unit_for_text
    text_for = DESSIN_OT_cotation.text_for
    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right

    def lock_allowed(self):
        return False

    def prompt(self):
        n = len(self.points)
        m = self.MODES[self.mode]
        if n == 0:
            return f"base point (datum, 0,0)   [D: {m}]"
        if n == 1:
            return f"feature point   [D: {m}]"
        return f"end of the leader   [D: {m}]   (click: create)"

    def compute(self):
        self.dim_label = None
        n = len(self.points)
        if n == 0 or self.cur is None:
            return [], [], "", None
        if n == 1:
            return [self.points[0], self.cur], [], "", None
        st = bpy.context.scene.dessin
        u, v, nrm = _op_plane(self)
        o, p = self.points[0], self.points[1]
        d = self.cur - p
        if self.mode == 1:
            xdat = True
        elif self.mode == 2:
            xdat = False
        else:
            xdat = abs(d.dot(v)) >= abs(d.dot(u))
        meas, lead = (u, v) if xdat else (v, u)
        value = (p - o).dot(meas)
        text = self.text_for(value)
        L = d.dot(lead)
        if abs(L) < 1e-9:
            return [], [], "", None
        ld = lead if L > 0 else -lead
        end = p + ld * abs(L) + meas * d.dot(meas)
        h = self.text_height(end, ld)
        gap = st.decalage * h
        jog = d.dot(meas)
        k1 = p + ld * (abs(L) * 0.55)
        k2 = k1 + ld * (abs(L) * 0.15) + meas * jog
        segs = [(p + ld * min(gap, abs(L) * 0.3), k1), (k1, k2), (k2, end)] if abs(jog) > 1e-9 else [(p + ld * min(gap, abs(L) * 0.3), end)]
        right, towards = self.screen_right()
        te = ld.copy()
        if te.dot(right) < 0 or (abs(te.dot(right)) < 1e-6 and te.dot(towards) < 0):
            te = -te
        sign = 1.0 if nrm.dot(towards) >= 0 else -1.0
        Z = nrm * sign
        Y = Z.cross(te)
        loc = end + ld * (len(text) * 0.31 * h + st.ecart_texte * h)
        self.dim_label = (loc, text)
        kinds = "e" * len(segs)                  # la ligne de repère d'une ordonnée a l'aspect des lignes d'attache
        if st.tolerance == 'BASIC':
            for sg in text_box(loc, te, Y, text, h, 'CENTER', 'CENTER'):
                segs.append(sg)
                kinds += "a"
        spec = ("dim", {"segments": segs, "kinds": kinds, "text": text, "length": value, "height": h, "valign": 'CENTER',
                        "frame": (te, Y, Z, loc), "thickness": 0.05 * h * st.epaisseur_trait})
        return [], [[a, b] for a, b in segs], f"{'X' if xdat else 'Y'} = {text}", spec

    def build(self, context, spec):
        if spec[0] == 'dim':
            return build_cotation(context, spec[1])
        return super().build(context, spec)

    def finish_shape(self, context):
        _, _, _, spec = self.compute()
        if spec is None:
            self.report({'WARNING'}, "Invalid dimension")
            return
        obj = self.build(context, spec)
        if obj is not None:
            dim_store_def(obj, self, spec)
        datum = self.points[0].copy()
        self.dim_label = None
        self.reset_state()
        self.points = [datum]           # on reste sur le même point de base (comme DimOrdinate)
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_cotation_arc(DessinBase):
    bl_idname = "dessin.cotation_arc"
    bl_label = "Arc Length Dimension"
    bl_description = ("Arc length, like DimCurveLength on an arc: click an arc, then the position of the dimension arc. "
                      "Stays active to chain dimensions")

    TITLE = "Arc Length Dimension"
    NEEDED = 2
    LOCK_OK = False
    PLANAR = False

    unit_for_text = DESSIN_OT_cotation.unit_for_text
    text_for = DESSIN_OT_cotation.text_for
    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right
    find_circle = DESSIN_OT_cotation_rayon.find_circle
    find_edge_circle = DESSIN_OT_cotation_rayon.find_edge_circle

    def lock_allowed(self):
        return False

    def prompt(self):
        if not self.points:
            return "click an arc"
        return "position of the dimension arc   (click: create)"

    def invoke(self, context, event):
        self.circ = None
        self.arc_param = None
        self._mouse = None
        self.dim_label = None
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    @staticmethod
    def arc_of(info):
        """(angle de départ, balayage) d'un arc (échantillons ordonnés), ou None pour un cercle complet."""
        c, r, n, e1, e2, P, _tol = info
        P = np.asarray(P, dtype=np.float64)
        if len(P) < 3:
            return None
        if float(np.linalg.norm(P[0] - P[-1])) < 1e-6 * max(r, 1e-9) or float(np.linalg.norm(P[0] - P[-1])) < _tol * 0.5:
            return None
        c, e1, e2 = np.asarray(c), np.asarray(e1), np.asarray(e2)
        a = np.unwrap(np.arctan2((P - c) @ e2, (P - c) @ e1))
        sweep = float(a[-1] - a[0])
        if abs(sweep) < 1e-6 or abs(sweep) > TAU - 1e-4:
            return None
        return (float(a[0]), sweep)

    def arc_geometry(self):
        c, r, n, e1, e2 = self.circ[:5]
        return Vector(c), float(r), Vector(n), Vector(e1), Vector(e2)

    def compute(self):
        self.dim_label = None
        if self.cur is None:
            return [], [], "", None
        st = bpy.context.scene.dessin
        if not self.points:
            info = self.find_circle()
            self.circ = info
            if info is None:
                return [], [], "No arc under the cursor", None
            ap = self.arc_of(info)
            if ap is None:
                return [Vector(p) for p in info[5]], [], "Full circle: click an arc", None
            return [Vector(p) for p in info[5]], [], "Arc " + self.text_for(float(info[1]) * abs(ap[1])), None
        if self.circ is None or self.arc_param is None:
            return [], [], "", None
        c, r, nrm, e1, e2 = self.arc_geometry()
        a0, sweep = self.arc_param
        w = self.cur - c
        w = w - nrm * w.dot(nrm)
        R = w.length if w.length > 1e-9 else r * 1.2
        value = r * abs(sweep)
        text = self.text_for(value)
        amid = a0 + sweep * 0.5
        dm = e1 * math.cos(amid) + e2 * math.sin(amid)
        h = self.text_height(c + dm * R, dm)
        gap, ext, arrow = st.decalage * h, st.prolongement * h, st.fleche_taille * h
        k = max(2, int(abs(sweep) / (math.pi / 48)) + 1)
        arc = [c + (e1 * math.cos(a0 + sweep * i / k) + e2 * math.sin(a0 + sweep * i / k)) * R for i in range(k + 1)]
        segs = list(zip(arc[:-1], arc[1:]))
        nmain = len(segs)
        kinds = "d" * nmain
        sgn = 1.0 if sweep >= 0 else -1.0
        for ang, hide in ((a0, st.masquer_attache1), (a0 + sweep, st.masquer_attache2)):
            dr = e1 * math.cos(ang) + e2 * math.sin(ang)
            if abs(R - r) > gap and not hide:
                s_ = 1.0 if R > r else -1.0
                segs.append((c + dr * (r + s_ * gap), c + dr * (R + s_ * ext)))
                kinds += "e"
        tg0 = (-e1 * math.sin(a0) + e2 * math.cos(a0)) * sgn
        a1 = a0 + sweep
        tg1 = (e1 * math.sin(a1) - e2 * math.cos(a1)) * sgn
        for tip, inward, ang, which in ((arc[0], tg0, a0, 1), (arc[-1], tg1, a1, 2)):
            side = e1 * math.cos(ang) + e2 * math.sin(ang)
            for sg in arrow_segs(arrow_style(st, which), tip, inward, side, arrow):
                segs.append(sg)
                kinds += "a"
        right, towards = self.screen_right()
        te = (-e1 * math.sin(amid) + e2 * math.cos(amid)) * sgn
        if te.dot(right) < 0 or (abs(te.dot(right)) < 1e-6 and te.dot(towards) < 0):
            te = -te
        sign = 1.0 if nrm.dot(towards) >= 0 else -1.0
        Z = nrm * sign
        Y = Z.cross(te)
        mid = c + dm * R
        out = 1.0 if Y.dot(dm) >= 0 else -1.0
        loc = mid + Y * (out * st.ecart_texte * h)
        valign = 'BOTTOM' if out > 0 else 'TOP'
        # symbole d'arc (petit arc) au-dessus du texte ou devant lui, comme la cote de longueur d'arc d'un logiciel de DAO
        if st.symbole_arc == 'ABOVE':           # au-dessus du texte (côté +Y, le haut du texte à l'écran)
            sw = max(len(text) * 0.62 * h * 0.5, 0.6 * h)
            sc_ = loc + Y * (1.15 * h if out > 0 else 0.15 * h)
            sym = [sc_ + te * (sw * math.cos(math.radians(t))) + Y * (0.35 * h * math.sin(math.radians(t)))
                   for t in range(180, -1, -15)]
        elif st.symbole_arc == 'BEFORE':
            sw = 0.4 * h
            sc_ = loc - te * (text_width(text, h) * 0.5 + 0.7 * h) + Y * (0.35 * h if valign == 'BOTTOM' else -0.65 * h)
            sym = [sc_ + te * (sw * math.cos(math.radians(t))) + Y * (0.35 * h * math.sin(math.radians(t)))
                   for t in range(180, -1, -15)]
        else:
            sym = []
        for sg in zip(sym[:-1], sym[1:]):
            segs.append(sg)
            kinds += "a"
        if st.tolerance == 'BASIC':
            for sg in text_box(loc, te, Y, text, h, 'CENTER', valign):
                segs.append(sg)
                kinds += "a"
        self.dim_label = (loc, text)
        spec = ("dim", {"segments": segs, "kinds": kinds, "text": text, "length": value, "height": h, "valign": valign,
                        "frame": (te, Y, Z, loc), "thickness": 0.05 * h * st.epaisseur_trait})
        return [a for a, _b in segs[:nmain]] + [arc[-1]], [list(x) for x in segs[nmain:]], f"Arc length {text}", spec

    def click(self, context):
        if not self.points:
            info = self.find_circle()
            ap = self.arc_of(info) if info is not None else None
            if ap is None:
                self.report({'INFO'}, "Click an arc (not a full circle)")
                return
            self.circ = info
            self.arc_param = ap
            self.points.append(Vector(info[0]))
            self.refresh(context)
            return
        _, _, _, spec = self.compute()
        if spec is None:
            return
        obj = build_cotation(context, spec[1])
        dim_store_def(obj, self, spec)
        self.dim_label = None
        self.circ = None
        self.arc_param = None
        self.reset_state()
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_cotation_edit(DessinBase):
    bl_idname = "dessin.cotation_edit"
    bl_label = "Move Dimension Line"
    bl_description = ("Moves the dimension line (or the text of a radius / ordinate dimension) of a dimension already placed: "
                      "click the dimension, then its new position. Stays active")

    TITLE = "Move Dimension Line"
    NEEDED = 2
    LOCK_OK = False
    PLANAR = False

    def lock_allowed(self):
        return False

    def prompt(self):
        return "click a dimension" if self._dim is None else "new position of the dimension line   (click: apply)"

    def invoke(self, context, event):
        self._mouse = None
        self._dim = None
        self.hilite = []
        return super().invoke(context, event)

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    def moved_def(self):
        try:
            data = json.loads(self._dim["dessin_dim"])
        except (ReferenceError, KeyError, ValueError):
            self._dim = None
            return None
        mw = self._dim.matrix_world
        data["cur"] = [float(x) for x in self.cur]
        return data

    def compute(self):
        self.hilite = []
        if self._dim is None:
            o = pick_dimension_at(self)
            if o is not None:
                mw = o.matrix_world
                self.hilite = [(mw @ Vector(sp.points[0].co[:3]), mw @ Vector(sp.points[-1].co[:3])) for sp in o.data.splines]
                return [], [], "Dimension", None
            return [], [], "No dimension under the cursor", None
        if self.cur is None:
            return [], [], "", None
        data = self.moved_def()
        if data is None:
            return [], [], "", None
        spec = _dim_replay_spec(data)
        segs = _dim_segments_world(spec)
        self.dim_label = (Vector(spec[1]["frame"][3]), spec[1]["text"]) if spec else None
        return [], [[a, b] for a, b in segs], "", spec

    def click(self, context):
        if self._dim is None:
            o = pick_dimension_at(self)
            if o is None:
                self.report({'INFO'}, "Click a dimension")
                return
            self._dim = o
            self.points.append(self.cur.copy() if self.cur is not None else Vector())
            self.refresh(context)
            return
        data = self.moved_def()
        if data is not None:
            self._dim["dessin_dim"] = json.dumps(data)
            try:
                rebuild_dimension(context, self._dim)
            except (RuntimeError, ReferenceError, ValueError, KeyError):
                pass
        self._dim = None
        self.dim_label = None
        self.reset_state()
        self.refresh(context)

    def cleanup(self, context):
        self.dim_label = None
        self.hilite = []
        super().cleanup(context)


class DESSIN_OT_annotation(DessinBase):
    bl_idname = "dessin.annotation"
    bl_label = "Annotation (leader)"
    bl_description = ("Text note with a leader line: click the point to point at, click where the text goes, then type the text and press Enter. "
                      "Stays active to chain notes")

    TITLE = "Annotation"
    NEEDED = 3
    PLANAR = False
    LOCK_OK = False

    unit_for_text = DESSIN_OT_cotation.unit_for_text
    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right

    def lock_allowed(self):
        return False

    def invoke(self, context, event):
        self.note = ""
        self.dim_label = None
        return super().invoke(context, event)

    def reset_state(self):
        super().reset_state()
        self.note = ""

    def prompt(self):
        n = len(self.points)
        if n == 0:
            return "point to point at (the arrow)"
        if n == 1:
            return "where the text goes"
        return "type the text, Enter: create   (Backspace: erase, Esc: cancel)"

    def compute(self):
        self.dim_label = None
        n = len(self.points)
        if n == 0 or self.cur is None:
            return [], [], "", None
        tip = self.points[0]
        if n == 1:
            return [tip, self.cur], [], "", None
        st = bpy.context.scene.dessin
        anchor = self.points[1]
        d = anchor - tip
        if d.length < 1e-9:
            return [], [], "", None
        nrm = plane_axes(self.axis)[2]
        right, towards = self.screen_right()
        te = right - nrm * right.dot(nrm)
        if te.length < 1e-6:
            te = plane_axes(self.axis)[0].copy()
        te = te.normalized()
        sign = 1.0 if nrm.dot(towards) >= 0 else -1.0
        Z = nrm * sign
        Y = Z.cross(te)
        h = self.text_height(anchor, te)
        arrow = st.fleche_taille * h
        inward = d.normalized()
        side = nrm.cross(inward)
        segs = [(tip, anchor)]
        extra_a = arrow_extra(st.fleche_style, tip, inward, side, arrow)
        if extra_a is not None:
            segs.extend(extra_a)
        elif st.fleche_style == 'TRAIT':
            dd = (inward + side).normalized() * (arrow * 0.5)
            segs.append((tip - dd, tip + dd))
        else:
            back = tip + inward * arrow
            segs.append((tip, back + side * (arrow * 0.3)))
            segs.append((tip, back - side * (arrow * 0.3)))
        right_side = d.dot(te) >= 0
        loc = anchor + te * (0.4 * h * (1.0 if right_side else -1.0))
        halign = 'LEFT' if right_side else 'RIGHT'
        text = self.note
        self.dim_label = (loc + te * (len(text) * 0.31 * h * (1.0 if right_side else -1.0)), text + "|")
        thickness = 0.05 * h * st.epaisseur_trait
        spec = ("dim", {"segments": segs, "text": text, "length": 0.0, "height": h, "halign": halign, "valign": 'CENTER',
                        "frame": (te, Y, Z, loc), "thickness": thickness})
        return [tip, anchor], [list(x) for x in segs[1:]], "", spec

    def click(self, context):
        if self.cur is None:
            return
        if len(self.points) < 2:
            if self.points and (self.cur - self.points[-1]).length < 1e-9:
                return
            self.points.append(self.cur.copy())
            self.refresh(context)
            return
        self.finish_shape(context)

    def finish_shape(self, context):
        if not self.note.strip():
            self.report({'INFO'}, "Type the text first")
            return
        _, _, _, spec = self.compute()
        if spec is None:
            return
        obj = build_cotation(context, spec[1])
        obj["dessin_note"] = True
        self.dim_label = None
        self.reset_state()
        self.refresh(context)

    def modal(self, context, event):
        if (len(self.points) == 2 and event.value == 'PRESS' and not (event.ctrl or event.alt or event.oskey)
                and self.area is not None and context.area is not None
                and find_window_region(self.area, event.mouse_x, event.mouse_y) is not None
                and not self.mouse_over_ui(event)):
            if event.type in {'RET', 'NUMPAD_ENTER'}:
                self.finish_shape(context)
                return {'RUNNING_MODAL'}
            if event.type == 'BACK_SPACE':
                self.note = self.note[:-1]
                self.refresh(context)
                return {'RUNNING_MODAL'}
            ch = event.unicode
            if event.type == 'SPACE':
                ch = " "
            if ch and ch.isprintable():
                self.note += ch
                self.refresh(context)
                return {'RUNNING_MODAL'}
        return super().modal(context, event)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_text(DessinBase):
    bl_idname = "dessin.text"
    bl_label = "Text"
    bl_description = ("Single-line text like TEXT: click the insertion point (snaps and typed coordinates work), type the text; "
                      "Enter: next line below, Enter on an empty line: finish. Height: text size of the dimension settings")

    TITLE = "Text"
    NEEDED = 2
    PLANAR = False
    LOCK_OK = False

    text_height = DESSIN_OT_cotation.text_height
    screen_right = DESSIN_OT_cotation.screen_right

    def lock_allowed(self):
        return False

    def invoke(self, context, event):
        self.note = ""
        self.line = 0
        self.dim_label = None
        self.frame = None
        return super().invoke(context, event)

    def reset_state(self):
        super().reset_state()
        self.note = ""
        self.line = 0
        self.frame = None

    def prompt(self):
        if not self.points:
            return "insertion point (bottom left of the text)"
        return "type the text   (Enter: next line, Enter on an empty line: finish, Backspace: erase, Esc: finish)"

    def prompt_tail(self):
        return not self.points     # pendant la frappe, S, Maj+F et Espace sont du texte

    def coord_pre(self, context, event):
        if self.points:
            return None        # on tape le texte : les chiffres, @, # ... font partie du texte
        return DessinBase.coord_pre(self, context, event)

    def text_frame(self, p):
        """(X, Y, Z, hauteur) : X le long de l'écran dans le plan de construction, Z vers l'observateur."""
        nrm = plane_axes(self.axis)[2]
        right, towards = self.screen_right()
        te = right - nrm * right.dot(nrm)
        if te.length < 1e-6:
            te = plane_axes(self.axis)[0].copy()
        te = te.normalized()
        Z = nrm * (1.0 if nrm.dot(towards) >= 0 else -1.0)
        Y = Z.cross(te)
        return te, Y, Z, self.text_height(p, te)

    def line_origin(self):
        X, Y, Z, h = self.frame
        return self.points[0] - Y * (1.6 * h * self.line)

    def compute(self):
        self.dim_label = None
        if not self.points:
            return [], [], "", None
        if self.frame is None:
            self.frame = self.text_frame(self.points[0])
        X, Y, Z, h = self.frame
        o = self.line_origin()
        text = self.note
        w = len(text) * 0.62 * h
        self.dim_label = (o + X * (w / 2.0) + Y * (h * 0.2), text + "|")
        box = [o, o + X * max(w, h * 0.6), o + X * max(w, h * 0.6) + Y * h, o + Y * h, o]
        return [], [box], f"Height {self.fmt(h)}", None

    def click(self, context):
        if self.cur is None:
            return
        if not self.points:
            self.points.append(self.cur.copy())
            self.frame = self.text_frame(self.points[0])
            self.refresh(context)
            return
        self.commit_line(context)          # un clic pendant la saisie valide la ligne, comme Entrée

    def commit_line(self, context):
        """Crée la ligne tapée ; retourne False si elle était vide (fin de la commande)."""
        if not self.note.strip():
            return False
        X, Y, Z, h = self.frame
        o = self.line_origin()
        fc = bpy.data.curves.new("Text", 'FONT')
        fc.body = self.note
        fc.size = h
        fc.align_x = 'LEFT'
        fc.align_y = 'BOTTOM_BASELINE'
        obj = bpy.data.objects.new("Text", fc)
        obj.matrix_world = Matrix(((X.x, Y.x, Z.x, o.x), (X.y, Y.y, Z.y, o.y), (X.z, Y.z, Z.z, o.z), (0.0, 0.0, 0.0, 1.0)))
        obj["dessin_text"] = True
        try:
            context.collection.objects.link(obj)
        except (AttributeError, RuntimeError):
            context.scene.collection.objects.link(obj)
        self.note = ""
        self.line += 1
        self.refresh(context)
        return True

    def modal(self, context, event):
        if (self.points and event.value == 'PRESS' and not (event.ctrl or event.alt or event.oskey)
                and self.area is not None and context.area is not None
                and find_window_region(self.area, event.mouse_x, event.mouse_y) is not None
                and not self.mouse_over_ui(event)):
            if event.type in {'RET', 'NUMPAD_ENTER'}:
                if not self.commit_line(context):
                    self.finished = True
                    self.dim_label = None
                    return self.exit(context)
                return {'RUNNING_MODAL'}
            if event.type == 'ESC':
                self.finished = self.line > 0
                self.dim_label = None
                return self.exit(context)
            if event.type == 'BACK_SPACE':
                self.note = self.note[:-1]
                self.refresh(context)
                return {'RUNNING_MODAL'}
            ch = " " if event.type == 'SPACE' else event.unicode
            if ch and ch.isprintable():
                self.note += ch
                self.refresh(context)
                return {'RUNNING_MODAL'}
        return super().modal(context, event)

    def cleanup(self, context):
        self.dim_label = None
        super().cleanup(context)


class DESSIN_OT_dist(DessinBase):
    bl_idname = "dessin.dist"
    bl_label = "Distance"
    bl_description = ("Like DIST: distance, X / Y / Z deltas and angles between two points (snaps and typed coordinates work). "
                      "Nothing is created; the result is copied to the clipboard")

    TITLE = "Distance"
    NEEDED = 2
    PLANAR = False      # vraie distance 3D entre les points accrochés
    NUMFIELDS = 0

    def prompt(self):
        return "first point" if not self.points else "second point"

    def measure(self, a, b):
        u, v, n = plane_axes(self.axis)
        d = b - a
        du, dv, dn = d.dot(u), d.dot(v), d.dot(n)
        flat = math.hypot(du, dv)
        ang = math.degrees(math.atan2(dv, du)) % 360.0 if flat > 1e-12 else 0.0
        elev = math.degrees(math.atan2(dn, flat)) if d.length > 1e-12 else 0.0
        return d.length, du, dv, dn, ang, elev

    def compute(self):
        if not self.points or self.cur is None:
            return [], [], "", None
        a = self.points[0]
        L, du, dv, dn, ang, elev = self.measure(a, self.cur)
        info = (f"Distance {self.fmt(L)}   dX {self.fmt(du)}   dY {self.fmt(dv)}   dZ {self.fmt(dn)}   "
                f"Angle in plane {ang:.2f}°   From plane {elev:.2f}°")
        return [a, self.cur], [], info, None

    def click(self, context):
        if self.cur is None:
            return
        if not self.points:
            self.points.append(self.cur.copy())
            self.refresh(context)
            return
        a, b = self.points[0], self.cur.copy()
        L, du, dv, dn, ang, elev = self.measure(a, b)
        msg = (f"Distance = {self.fmt(L)},  Angle in XY plane = {ang:.2f}°,  Angle from XY plane = {elev:.2f}°   "
               f"Delta X = {self.fmt(du)},  Delta Y = {self.fmt(dv)},  Delta Z = {self.fmt(dn)}")
        try:
            context.window_manager.clipboard = _num(L / self.unit_f)
        except (AttributeError, RuntimeError):
            pass
        cmd_result(msg)                     # dans la barre de commande (et la barre d'infos de Blender)
        self.report({'INFO'}, msg)
        self.finished = True


class DESSIN_OT_id_point(DessinBase):
    bl_idname = "dessin.id_point"
    bl_label = "ID Point"
    bl_description = ("Like ID: click a point (snaps work) to read its X, Y, Z coordinates (world, and construction plane if it is not the world). "
                      "Nothing is created; the coordinates are copied to the clipboard")

    TITLE = "ID"
    NEEDED = 2
    PLANAR = False
    NUMFIELDS = 0
    LOCK_OK = False

    def lock_allowed(self):
        return False

    def prompt(self):
        return "point"

    def coords_text(self, p):
        f = self.unit_f
        txt = f"X = {p.x / f:.4f}   Y = {p.y / f:.4f}   Z = {p.z / f:.4f}"
        if self.axis == 3:
            u, v, n = plane_axes(self.axis)
            o = plane_origin(self.axis)
            d = p - o
            txt += f"   (CPlane: x = {d.dot(u) / f:.4f}   y = {d.dot(v) / f:.4f}   z = {d.dot(n) / f:.4f})"
        return txt + (f"   [{self.unit_label}]" if self.unit_label else "")

    def compute(self):
        if self.cur is None:
            return [], [], "", None
        return [], [], self.coords_text(self.cur), None

    def click(self, context):
        if self.cur is None:
            return
        p = self.cur.copy()
        msg = self.coords_text(p)
        f = self.unit_f
        try:
            context.window_manager.clipboard = f"{_num(p.x / f)}, {_num(p.y / f)}, {_num(p.z / f)}"
        except (AttributeError, RuntimeError):
            pass
        cmd_result("ID: " + msg)
        self.report({'INFO'}, "ID: " + msg)
        self.finished = True


class DESSIN_OT_dimstyle_add(bpy.types.Operator):
    bl_idname = "dessin.dimstyle_add"
    bl_label = "New Dimension Style"
    bl_description = "Creates a dimension style starting from the current one, and makes it current"
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.StringProperty(name="Name", default="My style")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=260)

    def execute(self, context):
        from .settings import _unique_style_name
        st = context.scene.dessin
        ensure_dim_styles(st)
        it = st.dim_styles.add()
        it.name = _unique_style_name(st, self.name.strip() or "Style")
        it["prev_name"] = it.name
        it.data = json.dumps(dimstyle_snapshot(st))
        st.dim_style_index = len(st.dim_styles) - 1
        return {'FINISHED'}


class DESSIN_OT_dimstyle_update(bpy.types.Operator):
    bl_idname = "dessin.dimstyle_update"
    bl_label = "Update Dimension Style"
    bl_description = "Overwrites the selected dimension style with the current settings"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.dessin
        return 0 <= st.dim_style_index < len(st.dim_styles)

    def execute(self, context):
        st = context.scene.dessin
        st.dim_styles[st.dim_style_index].data = json.dumps(dimstyle_snapshot(st))
        return {'FINISHED'}


class DESSIN_OT_dimstyle_remove(bpy.types.Operator):
    bl_idname = "dessin.dimstyle_remove"
    bl_label = "Delete Dimension Style"
    bl_description = "Deletes the selected dimension style"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.dessin
        return 0 <= st.dim_style_index < len(st.dim_styles)

    @classmethod
    def description(cls, context, properties):
        return "Deletes the selected dimension style; its dimensions take the style that becomes current"

    def execute(self, context):
        from .settings import dim_style_of
        st = context.scene.dessin
        if len(st.dim_styles) < 2:
            self.report({'WARNING'}, "A drawing keeps at least one dimension style")
            return {'CANCELLED'}
        gone = st.dim_styles[st.dim_style_index].name
        st.dim_styles.remove(st.dim_style_index)
        st.dim_style_current = ""                       # (le style supprimé ne doit pas être réenregistré)
        st.dim_style_index = max(0, min(st.dim_style_index, len(st.dim_styles) - 1))
        new = st.dim_styles[st.dim_style_index].name
        from .settings import _RESTYLE, dimstyle_apply
        busy = _RESTYLE["busy"]
        _RESTYLE["busy"] = True
        try:
            dimstyle_apply(st, st.dim_styles[st.dim_style_index])
        finally:
            _RESTYLE["busy"] = busy
        st.dim_style_current = new
        n = 0
        for o in list(dimension_objects(context.scene)):
            try:
                if o.type == 'CURVE' and "dessin_dim" in o.keys() and dim_style_of(o) == gone:
                    data = json.loads(o["dessin_dim"])
                    data["style"] = new
                    o["dessin_dim"] = json.dumps(data)
                    rebuild_dimension(context, o)
                    n += 1
            except (KeyError, ValueError, TypeError, ReferenceError, RuntimeError):
                continue
        if n:
            self.report({'INFO'}, f"{n} dimension(s) now use the style « {new} »")
        return {'FINISHED'}


class DESSIN_UL_dimstyles(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "name", text="", emboss=False, icon='DRIVER_DISTANCE')


def loop_area(pts):
    """Aire d'un contour fermé (méthode de Newell : fonctionne aussi dans un plan quelconque). Calculée autour du premier
    point, en double précision : loin de l'origine (plan géoréférencé), les produits perdaient des chiffres."""
    if not pts:
        return 0.0
    ox, oy, oz = (float(c) for c in pts[0][:3])
    P = [(float(p[0]) - ox, float(p[1]) - oy, float(p[2]) - oz) for p in pts]
    nx = ny = nz = 0.0
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)


def measure_edge_loops(edges, coords):
    """edges : [(i, j)] ; coords : {i: Vector}. Retourne (périmètre total, aire des contours fermés)."""
    perim = sum((coords[i] - coords[j]).length for i, j in edges)
    adj = {}
    for i, j in edges:
        adj.setdefault(i, []).append(j)
        adj.setdefault(j, []).append(i)
    seen, area = set(), 0.0
    for start in adj:
        if start in seen:
            continue
        comp, stack = [], [start]
        while stack:
            v = stack.pop()
            if v in seen:
                continue
            seen.add(v)
            comp.append(v)
            stack.extend(adj[v])
        if len(comp) >= 3 and all(len(adj[v]) == 2 for v in comp):
            order, prev, cur = [start], None, start
            while True:
                nxt = [w for w in adj[cur] if w != prev]
                nx = nxt[0] if nxt else adj[cur][0]
                if nx == start or len(order) > len(comp):
                    break
                order.append(nx)
                prev, cur = cur, nx
            area += loop_area([coords[v] for v in order])
    return perim, area


def selection_measure(context):
    """(aire, périmètre, centre, libellé) de la sélection : faces d'un maillage, ou contours (courbes, arêtes). None si rien."""
    import bmesh
    area = perim = 0.0
    pts_all = []
    count = 0
    if context.mode == 'EDIT_MESH':
        sources = [(o, bmesh.from_edit_mesh(o.data), True, False) for o in context.objects_in_mode_unique_data
                   if o.type == 'MESH']
    else:
        _lt = lt_suspend(context, context.selected_objects)       # courbes à tirets : leur trait entier
        dg = context.evaluated_depsgraph_get()
        sources = []
        try:
            for o in context.selected_objects:
                if o.type not in {'MESH', 'CURVE'}:
                    continue
                if "dessin_hatch" in o.keys():
                    # hachure : l'aire de sa zone (contour moins trous), pas les traits de son motif
                    try:
                        from .properties_panel import measure_hatch
                        mh = measure_hatch(o)
                    except (ImportError, AttributeError, RuntimeError, ValueError, KeyError):
                        mh = None
                    if mh:
                        perim += mh["Perimeter"][1]
                        area += mh["Area"][1]
                        pts_all.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
                        count += 1
                    continue
                if o.type == 'CURVE':
                    # courbe : la vraie courbe (cercle exact, Bézier intégrée), comme le panneau, et non son tracé à
                    # 96 côtés par tour (aire d'un cercle trop petite de 0,07 %)
                    try:
                        from .properties_panel import measure_curve
                        mc = measure_curve(o)
                    except (ImportError, AttributeError, RuntimeError):
                        mc = None
                    if mc:
                        perim += mc.get("Length", ("", 0.0))[1]
                        area += mc.get("Area", ("", 0.0))[1]
                        pts_all.extend(o.matrix_world @ Vector(c) for c in o.bound_box)
                        count += 1
                        continue
                try:
                    me = o.evaluated_get(dg).to_mesh()
                except RuntimeError:
                    continue
                bm = bmesh.new()
                bm.from_mesh(me)
                o.evaluated_get(dg).to_mesh_clear()
                sources.append((o, bm, False, True))
        finally:
            lt_resume(_lt)
    for o, bm, only_sel, free in sources:
        mw = o.matrix_world
        faces = [f for f in bm.faces if f.select or not only_sel]
        if faces:
            ecount = {}
            for f in faces:
                w = [mw @ v.co for v in f.verts]
                area += loop_area(w)
                pts_all.extend(w)
                for e in f.edges:
                    ecount[e] = ecount.get(e, 0) + 1
            for e, k in ecount.items():
                if k == 1:
                    perim += (mw @ e.verts[0].co - mw @ e.verts[1].co).length
            count += len(faces)
        else:
            edges = [e for e in bm.edges if e.select or not only_sel]
            if edges:
                coords = {v.index: mw @ v.co for e in edges for v in e.verts}
                p_, a_ = measure_edge_loops([(e.verts[0].index, e.verts[1].index) for e in edges], coords)
                perim += p_
                area += a_
                pts_all.extend(coords.values())
                count += len(edges)
        if free:
            bm.free()
    if not count or not pts_all:
        return None
    center = sum(pts_all, Vector((0.0, 0.0, 0.0))) / len(pts_all)
    return area, perim, center


class DESSIN_OT_mesure_aire(DessinBase):
    bl_idname = "dessin.mesure_aire"
    bl_label = "Area / Perimeter"
    bl_description = ("Quick measure (nothing is added to the scene): click the corners of a contour to read its area and "
                      "perimeter. D: Inside (click inside an area closed by curves or crossing lines: the islands are "
                      "deducted), then Selection. The result is copied to the clipboard")

    TITLE = "Area / Perimeter"
    NEEDED = 1000
    HAS_MODE = True
    MODES = ("Points", "Inside", "Selection")
    mode = 0
    PLANAR = False
    LOCK_OK = True

    def invoke(self, context, event):
        self.dim_label = None
        self.last = None
        self._sel = (-1, None)
        self._mouse = None
        self.hilite = []
        self._rf = None
        return super().invoke(context, event)

    def kind(self):
        return self.MODES[self.mode % len(self.MODES)]

    def prompt(self):
        if self.kind() == "Selection":
            return "area and perimeter of the selection   [D: Points]"
        if self.kind() == "Inside":
            return "click inside a closed area   [D: Selection]"
        n = len(self.points)
        if n < 2:
            return "click the corners of the contour   [D: Inside]"
        return "next corner   [click the first point, or Enter: close and measure]   [D: Inside]"

    def update_cursor(self, context, event):
        region = find_window_region(self.area, event.mouse_x, event.mouse_y)
        self._mouse = (event.mouse_x - region.x, event.mouse_y - region.y) if region is not None else None
        super().update_cursor(context, event)

    def inside_region(self):
        try:
            return region_under_mouse(self, bpy.context, self._mouse, islands=True)
        except (ValueError, RuntimeError, ReferenceError, AttributeError):
            return None

    def inside_text(self, rg):
        area, outer, total, cen = region_measure(rg)
        text = self.result_text(area, outer)
        if len(rg[4]) > 1:
            n = len(rg[4]) - 1
            text += f"   ({n} island{'s' if n > 1 else ''} deducted)"
        return text, cen

    def area_text(self, a):
        k = self.unit_f * self.unit_f
        s = fixed(a / k, 3).rstrip('0').rstrip('.')
        return f"{s} {self.unit_label}²".strip() if self.unit_label else s

    def dist_text(self, d):
        return self.fmt(d)

    def result_text(self, area, perim):
        return f"A = {self.area_text(area)}   P = {self.dist_text(perim)}"

    def selection_result(self, context):
        key = _HOVER["version"]
        if self._sel[0] != key:
            try:
                self._sel = (key, selection_measure(context))
            except (RuntimeError, ReferenceError, AttributeError):
                self._sel = (key, None)
        return self._sel[1]

    def compute(self):
        self.dim_label = None
        self.hilite = []
        if self.kind() == "Inside":
            if self.last is not None:
                self.dim_label = (self.last[1], self.last[0])
            rg = self.inside_region()
            if rg is None:
                return [], [], (self.last[0] if self.last else "No closed area under the cursor"), None
            self.hilite = region_hilite(rg)
            text, cen = self.inside_text(rg)
            self.dim_label = (cen, text)
            return [], [], text, None
        if self.kind() == "Selection":
            res = self.selection_result(bpy.context)
            if res is None:
                return [], [], "Nothing selected (faces, closed curves or edge loops)", None
            area, perim, center = res
            text = self.result_text(area, perim)
            self.dim_label = (center, text)
            return [], [], text, None
        if self.last is not None and not self.points:
            self.dim_label = (self.last[1], self.last[0])
        if self.cur is None or not self.points:
            return [], [], (self.last[0] if self.last else ""), None
        pts = list(self.points) + [self.cur]
        if len(pts) == 2:
            d = (pts[1] - pts[0]).length
            return pts, [], f"Length {self.dist_text(d)}", None
        area = loop_area(pts)
        perim = sum((pts[i] - pts[(i + 1) % len(pts)]).length for i in range(len(pts)))
        text = self.result_text(area, perim)
        cen = sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
        self.dim_label = (cen, text)
        return pts + [pts[0]], [], text, None

    def close_contour(self, context):
        pts = list(self.points)
        if len(pts) < 3:
            return False
        area = loop_area(pts)
        perim = sum((pts[i] - pts[(i + 1) % len(pts)]).length for i in range(len(pts)))
        text = self.result_text(area, perim)
        cen = sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
        self.last = (text, cen)
        try:
            context.window_manager.clipboard = text
        except (AttributeError, RuntimeError):
            pass
        cmd_result("Area / Perimeter: " + text + "   (copied)")
        self.report({'INFO'}, text + "   (copied)")
        self.reset_state()
        self.refresh(context)
        return True

    def click(self, context):
        if self.kind() == "Selection":
            return
        if self.kind() == "Inside":
            rg = self.inside_region()
            if rg is None:
                self.report({'INFO'}, "Click inside an area closed by curves")
                return
            text, cen = self.inside_text(rg)
            self.last = (text, cen)
            try:
                context.window_manager.clipboard = text
            except (AttributeError, RuntimeError):
                pass
            cmd_result("Area / Perimeter: " + text + "   (copied)")
            self.report({'INFO'}, text + "   (copied)")
            self.reset_state()
            self.refresh(context)
            return
        if len(self.points) >= 3 and (self.cur - self.points[0]).length <= 1e-6 * max(1.0, self.points[0].length):
            self.close_contour(context)
            return
        self.points.append(self.cur.copy())
        self.last = None
        self.refresh(context)

    def modal(self, context, event):
        if (event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS' and self.kind() == "Points"
                and len(self.points) >= 3 and self.area is not None
                and find_window_region(self.area, event.mouse_x, event.mouse_y) is not None
                and not self.mouse_over_ui(event)):
            self.close_contour(context)
            return {'RUNNING_MODAL'}
        return super().modal(context, event)

    def cleanup(self, context):
        self.dim_label = None
        self.hilite = []
        super().cleanup(context)


class DESSIN_OT_cotations_supprimer(bpy.types.Operator):
    bl_idname = "dessin.cotations_supprimer"
    bl_label = "Delete All Dimensions"
    bl_description = "Deletes the objects in the «Dimensions» collection"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        objs = dimension_objects()
        if not objs:
            return {'CANCELLED'}
        for o in objs:
            data = o.data
            bpy.data.objects.remove(o)
            if data is not None and data.users == 0:
                try:
                    bpy.data.curves.remove(data)
                except (RuntimeError, ReferenceError):
                    pass
        return {'FINISHED'}


def draw_cotation_style(layout, st, compact=False):
    """Réglages du style de cote courant, en onglets comme la fenêtre de style de cote d'un logiciel de DAO."""
    if compact:
        col = layout.column(align=True)
        col.prop(st, "couleur")
        col.prop(st, "taille_texte")
        col.prop(st, "decimales")
        return
    row = layout.row(align=True)
    row.prop(st, "dim_tab", expand=True)
    box = layout.box()
    _dim_group(box.column(align=True), st, st.dim_tab)


DIM_GROUPS = (('LINES', "Lines", False), ('SYMBOLS', "Symbols and arrows", True), ('TEXT', "Text", True),
              ('FIT', "Fit", True), ('UNITS', "Primary units", True), ('ALT', "Alternate units", True),
              ('TOL', "Tolerances", True))


def draw_dim_style_groups(layout, st, fold):
    """Réglages du style de cote courant en panneaux repliables (un par onglet de la fenêtre de style de cote)."""
    for key, title, closed in DIM_GROUPS:
        body = fold(layout, "dim_" + key.lower(), title, closed)
        _dim_group(body.column(align=True), st, key)


def _dim_group(col, st, tab):
    """Un groupe de réglages du style de cote (onglet)."""
    if tab == 'LINES':
        col.label(text="Dimension lines")
        col.prop(st, "couleur")
        col.prop(st, "type_ligne_cote", text="Linetype")
        col.prop(st, "epaisseur_trait")
        col.prop(st, "depassement_cote")
        col.prop(st, "espacement_base")
        r = col.row(align=True)
        r.prop(st, "masquer_cote1", text="Hide line 1", toggle=True)
        r.prop(st, "masquer_cote2", text="Hide line 2", toggle=True)
        col.separator()
        col.label(text="Extension lines")
        col.prop(st, "couleurs_separees")
        if st.couleurs_separees:
            col.prop(st, "couleur_attache", text="Color")
        col.prop(st, "type_ligne_attache", text="Linetype")
        col.prop(st, "prolongement")
        col.prop(st, "decalage")
        r = col.row(align=True)
        r.prop(st, "masquer_attache1", text="Hide line 1", toggle=True)
        r.prop(st, "masquer_attache2", text="Hide line 2", toggle=True)
        col.prop(st, "attache_fixe")
        if st.attache_fixe:
            col.prop(st, "longueur_attache")
        col.separator()
        col.prop(st, "visible_rendu")
    elif tab == 'SYMBOLS':
        col.label(text="Arrowheads")
        col.prop(st, "fleche_style", text="First")
        col.prop(st, "fleche_style2", text="Second")
        col.prop(st, "fleche_taille")
        col.separator()
        col.label(text="Center marks")
        col.prop(st, "marque_centre", text="")
        if st.marque_centre != 'NONE':
            col.prop(st, "taille_centre")
        col.separator()
        col.label(text="Arc length symbol")
        col.prop(st, "symbole_arc", text="")
        col.separator()
        col.label(text="Radius jog dimension")
        col.prop(st, "angle_brisure")
    elif tab == 'TEXT':
        col.label(text="Text appearance")
        col.prop(st, "police")
        if st.couleurs_separees:
            col.prop(st, "couleur_texte", text="Text color")
        else:
            col.prop(st, "couleurs_separees", text="Own text color")
        col.prop(st, "fond_texte")
        if st.fond_texte == 'COLOR':
            col.prop(st, "couleur_fond")
        col.prop(st, "taille_texte")
        col.separator()
        col.label(text="Text placement")
        col.prop(st, "position_texte", text="Vertical")
        col.prop(st, "ecart_texte")
        col.separator()
        col.label(text="Text alignment")
        col.prop(st, "alignement_texte", text="")
    elif tab == 'FIT':
        col.label(text="When there is not enough room between the extension lines, move outside:")
        col.prop(st, "ajustement", text="")
        col.separator()
        col.label(text="Scale for dimension features")
        col.prop(st, "echelle_cote")
    elif tab == 'UNITS':
        col.label(text="Linear dimensions")
        col.prop(st, "unite_cote", text="Unit")
        col.prop(st, "decimales")
        col.prop(st, "separateur")
        col.prop(st, "arrondi")
        col.prop(st, "prefixe")
        col.prop(st, "suffixe")
        col.prop(st, "unite")
        col.prop(st, "facteur_mesure")
        r = col.row(align=True)
        r.prop(st, "supprimer_zeros_tete", text="Leading zeros", toggle=True, invert_checkbox=False)
        r.prop(st, "supprimer_zeros", text="Trailing zeros", toggle=True)
        col.separator()
        col.label(text="Angular dimensions")
        col.prop(st, "format_angle", text="Format")
        col.prop(st, "decimales_angle")
    elif tab == 'ALT':
        col.prop(st, "unites_alt")
        sub = col.column(align=True)
        sub.enabled = st.unites_alt
        sub.prop(st, "unite_alt")
        sub.prop(st, "decimales_alt")
        sub.prop(st, "arrondi_alt")
        sub.prop(st, "position_alt", text="")
    elif tab == 'TOL':
        col.prop(st, "tolerance", text="Method")
        sub = col.column(align=True)
        sub.enabled = st.tolerance not in ('NONE', 'BASIC')
        sub.prop(st, "decimales_tol")
        sub.prop(st, "tol_plus")
        r = sub.row()
        r.enabled = st.tolerance in ('DEVIATION', 'LIMITS')
        r.prop(st, "tol_moins")


class DESSIN_OT_dimstyle_assign(bpy.types.Operator):
    bl_idname = "dessin.dimstyle_assign"
    bl_label = "Apply Style to Selection"
    bl_description = "Gives the selected dimensions the current dimension style"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return any(dim_owner(o) is not None for o in context.selected_objects)

    def execute(self, context):
        from .settings import current_dim_style
        st = context.scene.dessin
        name = current_dim_style(st)
        done = set()
        for o in list(context.selected_objects):
            d = dim_owner(o)
            if d is None or d.name in done:
                continue
            done.add(d.name)
            try:
                data = json.loads(d["dessin_dim"])
            except (KeyError, ValueError, TypeError):
                continue
            data["style"] = name
            d["dessin_dim"] = json.dumps(data)
            new = rebuild_dimension(context, d)
            if new:
                try:
                    new.select_set(True)
                except (RuntimeError, ReferenceError):
                    pass
        self.report({'INFO'}, f"{len(done)} dimension(s) now use the style « {name} »")
        return {'FINISHED'}


class DESSIN_PT_cotation(bpy.types.Panel):
    bl_label = "Dimension"
    bl_idname = "DESSIN_PT_cotation"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Wanderer"

    def draw(self, context):
        st = context.scene.dessin
        lay = self.layout
        box = lay.box()
        box.label(text="Styles  ·  the selected style is used by new dimensions; its settings below update its dimensions")
        row = box.row()
        row.template_list("DESSIN_UL_dimstyles", "", st, "dim_styles", st, "dim_style_index", rows=3)
        col = row.column(align=True)
        col.operator(DESSIN_OT_dimstyle_add.bl_idname, icon='ADD', text="")
        col.operator(DESSIN_OT_dimstyle_remove.bl_idname, icon='REMOVE', text="")
        box.operator(DESSIN_OT_dimstyle_assign.bl_idname, icon='CHECKMARK')
        draw_cotation_style(lay, st)        # (la cote sélectionnée : onglet Properties)
        lay.separator()
        lay.operator(DESSIN_OT_cotations_supprimer.bl_idname, icon='TRASH')


class DESSIN_PT_hatch(bpy.types.Panel):
    bl_label = "Hatch"
    bl_idname = "DESSIN_PT_hatch"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Wanderer"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        st = context.scene.dessin
        lay = self.layout
        lay.label(text="New hatches")         # (les hachures sélectionnées : onglet Properties)
        row = lay.row()
        row.template_icon_view(st, "hatch_pattern", show_labels=True, scale=5.0, scale_popup=4.0)
        col = row.column(align=True)
        col.prop(st, "hatch_pattern", text="")
        col.prop(st, "hatch_scale")
        col.prop(st, "hatch_rotation")
        col.prop(st, "hatch_spacing")
        row = lay.row(align=True)
        row.operator("dessin.hatch_import", text="Import .pat", icon='IMPORT')
        if st.hatch_pattern.startswith("PAT"):
            row.operator("dessin.hatch_pattern_remove", text="", icon='X')
        lay.prop(st, "hatch_boundary")
        row = lay.row(align=True)
        row.operator(DESSIN_OT_hatch.bl_idname, text="Hatch")
        row.operator(DESSIN_OT_hatch_region.bl_idname, text="By Point")


def _late_imports():
    """Noms définis dans des modules chargés après celui-ci : ils ne servent qu'à l'exécution des outils."""
    global DESSIN_OT_hatch, DESSIN_OT_hatch_base, DESSIN_OT_hatch_boundary, DESSIN_OT_hatch_explode
    global region_hilite, region_measure, region_under_mouse
    from .boundary import region_hilite, region_measure, region_under_mouse
    global DESSIN_OT_hatch_match, DESSIN_OT_hatch_region, cmd_log, is_hatch, draw_hatch_editor
    from .hatch import (
        DESSIN_OT_hatch, DESSIN_OT_hatch_base, DESSIN_OT_hatch_boundary, DESSIN_OT_hatch_explode,
    DESSIN_OT_hatch_match, DESSIN_OT_hatch_region, draw_hatch_editor, is_hatch,
    )
    global cmd_result
    from .cplane import cmd_log, cmd_result
    global layout_dim_factor
    from .layout import layout_dim_factor


def _norm_cls(name):
    from .settings import norm_cls
    return norm_cls(name)


def fixed(v, nd):
    from .units_text import fixed as _f
    return _f(v, nd)


def _num(v):
    from .units_text import num_text
    return num_text(v, 6)
