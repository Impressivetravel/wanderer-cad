"""Wanderer CAD : Dynamic Input, comme dans AutoCAD.

Près du curseur, pendant une commande :
- premier point (Pointer Input) : champs X et Y avec les coordonnées du curseur ; on tape X, virgule ou Tab, Y, Entrée
  (coordonnées absolues dans le plan de construction ; # et @ gardent leur sens) ;
- point suivant (Dimension Input) : distance et angle depuis le dernier point ; le nombre tapé va dans la distance, Tab
  passe à l'angle (la valeur tapée se verrouille, cadenas), Entrée pose le point ; une virgule après un nombre passe en
  coordonnées relatives (x,y depuis le dernier point) ;
- autres valeurs (rayon, hauteur, facteur...) : les champs de la commande, Tab de l'un à l'autre ;
- invite dynamique : la phrase de l'invite à côté du curseur ; flèche bas : les options de la commande, flèche haut / bas
  pour choisir, Entrée ou clic.
Le réglage est celui des préférences (Dynamic Input) ; la case du menu Gizmo et la commande dynmode le basculent, et un
raccourci peut lui être donné dans les préférences (aucun par défaut : F12 lance le rendu dans Blender)."""

import math

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from .core import plane_axes, plane_origin, pref

DIGITS = "0123456789.-"
NO_OPTION_KEYS = {"Esc", "Enter", "Enter/Space", "Space", "Tab", "S"}


def dyn_enabled():
    return bool(pref("dyn_input"))


def dyn_toggle(context=None):
    """Raccourci / dynmode : bascule Dynamic Input (réglage des préférences)."""
    ctx = context or bpy.context
    try:
        prefs = ctx.preferences.addons[__package__].preferences
        prefs.dyn_input = not prefs.dyn_input
        on = prefs.dyn_input
    except (KeyError, AttributeError, ReferenceError):
        return "Dynamic Input: not available"
    for win in ctx.window_manager.windows:
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()
    return "Dynamic Input " + ("on" if on else "off")


def active(op):
    """Dynamic Input s'applique à cette commande, à cet instant."""
    return (dyn_enabled() and getattr(op, "COORD_OK", False) and not getattr(op, "selecting", False)
            and getattr(op, "from_state", None) is None and getattr(op, "area", None) is not None)


def polar(op):
    return bool(getattr(op, "DYN_POLAR", False)) and bool(getattr(op, "points", None))


def _sync(op):
    """Nouveau point posé (ou commande remise à zéro) : l'angle tapé et le champ actif repartent de zéro."""
    n = len(getattr(op, "points", ()) or ())
    if getattr(op, "_dyn_n", None) != n:
        op._dyn_n = n
        op.dyn_angle = ""
        op.dyn_field = 0
        op.dyn_menu = None


def angle_typed(op):
    s = getattr(op, "dyn_angle", "")
    if s in ("", "-", ".", "-."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _uv(op):
    u, v, _n = plane_axes(op.axis)
    return u, v


def live_distance(op):
    if not op.points or op.cur is None:
        return None
    return (op.cur - op.points[-1]).length / (op.unit_f or 1.0)


def live_angle(op):
    if not op.points or op.cur is None:
        return None
    u, v = _uv(op)
    d = op.cur - op.points[-1]
    if d.length < 1e-12:
        return 0.0
    return math.degrees(math.atan2(d.dot(v), d.dot(u))) % 360.0


def live_xy(op):
    if op.cur is None:
        return None
    u, v = _uv(op)
    d = op.cur - plane_origin(op.axis)
    f = op.unit_f or 1.0
    return d.dot(u) / f, d.dot(v) / f


def constrain(op):
    """Angle tapé (verrouillé) : le curseur glisse sur la direction de cet angle depuis le dernier point."""
    if not (active(op) and polar(op)) or op.cur is None or getattr(op, "coord_pt", None) is not None:
        return
    _sync(op)
    u, v = _uv(op)
    last = op.points[-1]
    a = angle_typed(op)
    if a is None:
        # comme AutoCAD, l'angle tapé se compte depuis l'axe X du côté où se trouve le curseur (30 sous l'axe : -30°) :
        # ce côté suit la souris tant que l'angle n'est pas tapé
        side = (op.cur - last).dot(v)
        if abs(side) > 1e-12:
            op._dyn_side = 1.0 if side > 0 else -1.0
        return
    a = a * getattr(op, "_dyn_side", 1.0)
    d = u * math.cos(math.radians(a)) + v * math.sin(math.radians(a))
    t = None
    if _num(op.typed[0]):
        try:
            t = op.typed_value(0)              # distance tapée aussi : le point est déjà à sa place
        except (ValueError, TypeError, AttributeError):
            t = None
    op.cur = last + d * (abs(t) if t is not None else (op.cur - last).dot(d))


def options(op):
    """Options de l'invite (puces à une touche) : [(touche, libellé, (type, caractère))]."""
    from .command_line import cmd_chip_key, cmd_parse_prompt
    try:
        _t, _rest, _d, chips, _e = cmd_parse_prompt(f"{op.TITLE} : {op.prompt()}")
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return []
    import re
    # options écrites dans une phrase entre crochets (« [click the first point or C: close] ») : aussi des options
    for k, lab in re.findall(r"(?<![\w/])([A-Z]|Backspace): ([^,;\]\)|]+?)(?=\s*[,;\]\)|]|\s{2,}|$)", op.prompt()):
        if not any(k == c[0] for c in chips):
            chips.append((k, lab.strip()))
    out = []
    for k, lab in chips:
        if not k or k in NO_OPTION_KEYS:
            continue
        key = cmd_chip_key(k)
        if key is None or not lab:
            continue
        out.append((k, lab[:1].upper() + lab[1:], key))
    return out


def prompt_text(op):
    from .command_line import cmd_parse_prompt
    try:
        _t, rest, _d, _c, _e = cmd_parse_prompt(f"{op.TITLE} : {op.prompt()}")
    except (AttributeError, TypeError, ValueError, RuntimeError):
        return ""
    return rest[:1].upper() + rest[1:] if rest else ""


def _num(s):
    return bool(s) and s not in ("-", ".", "-.")


def handle(op, context, event):
    """Touches de Dynamic Input, avant la saisie ordinaire. Retourne un résultat de modal, ou None pour continuer."""
    if not active(op) or event.value != 'PRESS':
        return None
    _sync(op)
    et = event.type
    mods = event.ctrl or event.alt or event.oskey
    ch = event.unicode or ""

    # ---- menu des options (flèche bas) ----
    menu = getattr(op, "dyn_menu", None)
    if menu is not None:
        opts = options(op)
        if not opts:
            op.dyn_menu = None
        elif et in {'UP_ARROW', 'DOWN_ARROW'}:
            op.dyn_menu = (menu + (1 if et == 'DOWN_ARROW' else -1)) % len(opts)
            op.refresh(context)
            return {'RUNNING_MODAL'}
        elif et in {'RET', 'NUMPAD_ENTER', 'SPACE'} or et == 'LEFTMOUSE':
            idx = menu
            if et == 'LEFTMOUSE':
                idx = _menu_hit(op, event)
                if idx is None:
                    op.dyn_menu = None
                    op.refresh(context)
                    return None
            op.dyn_menu = None
            return _choose(op, context, event, opts[idx][2])
        elif et == 'ESC':
            op.dyn_menu = None
            op.refresh(context)
            return {'RUNNING_MODAL'}
        else:
            op.dyn_menu = None
    if et == 'DOWN_ARROW' and not mods and not getattr(op, "DYN_NO_ARROW", False) and options(op):
        op.dyn_menu = 0
        op.refresh(context)
        return {'RUNNING_MODAL'}

    if mods:
        return None

    # ---- premier point : X, Y ----
    if not op.points:
        if not op.coord and ch and ch in DIGITS:
            op.coord = ch
            op.coord_update()
            op.refresh(context)
            return {'RUNNING_MODAL'}
        if et == 'TAB':
            if not op.coord:                    # Tab sans rien taper : X garde sa valeur (verrouillée), on passe à Y
                lv = live_xy(op)
                if lv is None:
                    return None
                op.coord = _fmt(lv[0]) + ","
            elif "," not in op.coord:
                op.coord += ","
            op.coord_update()
            op.refresh(context)
            return {'RUNNING_MODAL'}
        return None

    if op.coord:
        if et == 'TAB':
            if "," not in op.coord and "<" not in op.coord:
                op.coord += ","
                op.coord_update()
            op.refresh(context)
            return {'RUNNING_MODAL'}
        return None

    # ---- point suivant : distance et angle ----
    if not polar(op):
        return None
    if et == 'TAB':
        op.dyn_field = 1 - op.dyn_field
        op.update_cursor(context, event)
        return {'RUNNING_MODAL'}
    if op.dyn_field == 1:
        if et == 'BACK_SPACE' and op.dyn_angle:
            op.dyn_angle = op.dyn_angle[:-1]
            op.update_cursor(context, event)
            return {'RUNNING_MODAL'}
        if ch and ch in DIGITS and not (ch == "-" and op.dyn_angle) and not (ch == "." and "." in op.dyn_angle):
            op.dyn_angle += ch
            op.update_cursor(context, event)
            return {'RUNNING_MODAL'}
    elif ch == "," and _num(op.typed[0]):
        # virgule après un nombre : coordonnées relatives x,y depuis le dernier point
        op.coord, op.typed[0] = "@" + op.typed[0] + ",", ""
        op.coord_update()
        op.refresh(context)
        return {'RUNNING_MODAL'}
    if et in {'RET', 'NUMPAD_ENTER', 'SPACE'} and angle_typed(op) is not None and op.cur is not None:
        dist = op.typed[0] if _num(op.typed[0]) else f"{live_distance(op) or 0.0:.6f}"
        op.coord = f"{dist}<{angle_typed(op) * getattr(op, '_dyn_side', 1.0):g}"
        op.typed = ['', '', '']
        op.dyn_angle, op.dyn_field = "", 0
        ok = op.coord_confirm(context)
        if ok and op.finished:
            return op.exit(context)
        op.refresh(context)
        return {'RUNNING_MODAL'}
    return None


def _choose(op, context, event, key):
    from .command_line import CmdKeyEvent
    op.refresh(context)
    return op.modal(context, CmdKeyEvent(event, key[0], key[1]))


def _menu_hit(op, event):
    try:
        x, y = event.mouse_x - op.region.x, event.mouse_y - op.region.y
    except (AttributeError, ReferenceError):
        return None
    for i, (x0, y0, x1, y1) in enumerate(getattr(op, "_dyn_rects", ()) or ()):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return i
    return None


# --------------------------------------------------------------------------------------------------------------------
# dessin
# --------------------------------------------------------------------------------------------------------------------

# couleurs d'AutoCAD : bulles gris clair à texte noir, champ actif au cadre blanc, valeur proposée surlignée en bleu
BG = (0.86, 0.86, 0.86, 0.97)
TIP_BG = (0.69, 0.69, 0.69, 0.97)      # bulle d'invite : gris moyen, comme AutoCAD sur Mac
MENU_BG = (0.97, 0.97, 0.97, 0.98)     # liste des options : blanche
EDGE = (0.50, 0.50, 0.50, 1.0)
EDGE_ON = (0.95, 0.95, 0.95, 1.0)
BG_ON = (0.10, 0.11, 0.13, 0.55)
TXT = (0.06, 0.06, 0.06, 1.0)
TXT_ON = (0.97, 0.97, 0.97, 1.0)
SEL_BG = (0.12, 0.33, 0.80, 1.0)
GUIDE = (0.80, 0.80, 0.80, 0.85)
FONT = 9.0          # taille du texte (points d'interface, multipliée par la densité de l'écran)


def _fmt(x, nd=4):
    s = f"{x:.{nd}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _rect(sh, x0, y0, x1, y1, col):
    sh.uniform_float("color", col)
    batch_for_shader(sh, 'TRIS', {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)]}).draw(sh)


def _frame(sh, x0, y0, x1, y1, col):
    sh.uniform_float("color", col)
    batch_for_shader(sh, 'LINE_STRIP', {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]}).draw(sh)


def _dashed(sh, pts, s, col=GUIDE):
    """Trait pointillé (lignes de cote de Dynamic Input) le long de la ligne brisée pts."""
    seg = []
    dash, gap = 3.0 * s, 2.5 * s
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = Vector(a), Vector(b)
        L = (b - a).length
        if L < 1e-6:
            continue
        d = (b - a) / L
        t = 0.0
        while t < L:
            seg += [tuple(a + d * t), tuple(a + d * min(L, t + dash))]
            t += dash + gap
    if seg:
        sh.uniform_float("color", col)
        batch_for_shader(sh, 'LINES', {"pos": seg}).draw(sh)


def _lock(sh, x, y, s, col):
    """Petit cadenas (valeur verrouillée), bas gauche en (x, y)."""
    _frame(sh, x, y, x + 5 * s, y + 4 * s, col)
    pts = [(x + 1 * s + 3 * s * (0.5 - 0.5 * math.cos(math.pi * k / 8)), y + 4 * s + 2.5 * s * math.sin(math.pi * k / 8))
           for k in range(9)]
    sh.uniform_float("color", col)
    batch_for_shader(sh, 'LINE_STRIP', {"pos": pts}).draw(sh)


def _box(sh, x, y, text, s, on=False, typed=False, locked=False, select=False):
    """Champ de saisie ; (x, y) : coin bas gauche. Retourne sa largeur. Champ actif : cadre blanc, valeur proposée
    surlignée en bleu (la frappe la remplace) ; les autres : bulle gris clair."""
    blf.size(0, FONT * s)
    w, _h = blf.dimensions(0, text or "0")
    pad = 2.5 * s
    lk = 7 * s if locked else 0
    W, H = w + 2 * pad + lk, 12.5 * s
    _rect(sh, x, y, x + W, y + H, BG_ON if on else BG)
    if select:
        _rect(sh, x + pad + lk - 1 * s, y + 1.5 * s, x + pad + lk + w + 1 * s, y + H - 1.5 * s, SEL_BG)
    _frame(sh, x, y, x + W, y + H, EDGE_ON if on else EDGE)
    tc = TXT_ON if on else TXT
    if locked:
        _lock(sh, x + 2 * s, y + 3 * s, s, tc)
    blf.color(0, *tc)
    blf.position(0, x + pad + lk, y + 3.3 * s, 0)
    blf.draw(0, text)
    return W


def _tip(sh, x, y, text, s, arrow=False):
    """Bulle d'invite (gris clair, texte noir) ; (x, y) : coin haut gauche. Retourne (largeur, hauteur)."""
    blf.size(0, FONT * s)
    w, _h = blf.dimensions(0, text)
    ar = 12 * s if arrow else 0
    W, H = w + 6 * s + ar, 12 * s
    _rect(sh, x, y - H, x + W, y, TIP_BG)
    _frame(sh, x, y - H, x + W, y, EDGE)
    blf.color(0, *TXT)
    blf.position(0, x + 3 * s, y - H + 3.2 * s, 0)
    blf.draw(0, text)
    if arrow:            # petit bouton à flèche (les options : flèche bas), comme AutoCAD
        bx0, by0, bx1, by1 = x + W - 10 * s, y - H + 2.5 * s, x + W - 3 * s, y - 2.5 * s
        _rect(sh, bx0, by0, bx1, by1, MENU_BG)
        _frame(sh, bx0, by0, bx1, by1, EDGE)
        ax, ay = (bx0 + bx1) / 2, (by0 + by1) / 2
        sh.uniform_float("color", TXT)
        batch_for_shader(sh, 'TRIS', {"pos": [(ax - 2 * s, ay + 1 * s), (ax + 2 * s, ay + 1 * s), (ax, ay - 1.5 * s)]}).draw(sh)
    return W, H


def draw(op, context):
    """Champs, invite et options de Dynamic Input près du curseur (appelé par le dessin en pixels de l'outil)."""
    selecting = bool(getattr(op, "selecting", False))
    if not (dyn_enabled() and getattr(op, "COORD_OK", False) and getattr(op, "area", None) is not None):
        return
    if not selecting and (not active(op) or op.cur is None):
        return                   # (pendant la sélection des objets : seulement la bulle d'invite, comme AutoCAD)
    _sync(op)
    from .drawing import project_px, ui_density
    from .views import _CMD
    region, rv3d = context.region, context.region_data
    m = _CMD["mouse"].get(op.area.as_pointer())
    if m is None or rv3d is None:
        return
    mx, my = m
    s = ui_density() * max(0.5, min(2.5, (pref("dyn_scale") or 100) / 100.0))   # (Retina : 2 ; taille réglable)
    sh = gpu.shader.from_builtin('UNIFORM_COLOR')
    sh.bind()
    gpu.state.blend_set('ALPHA')
    gpu.state.line_width_set(1.0)

    coord = op.coord or ""
    raw = coord.lstrip("#@")
    gap = 6 * s
    fields = False
    tip_x, tip_y = mx + 10 * s, my - 14 * s          # coin haut gauche de la bulle d'invite (en bas à droite du curseur)
    if selecting:
        pass
    elif (coord and ("," in coord or coord[0] in "#@" or not op.points)) and "<" not in coord:
        # ---- Pointer Input : X , Y (dès qu'on tape une coordonnée, comme AutoCAD) ----
        parts = raw.split(",")
        xs, ys = parts[0], (parts[1] if len(parts) > 1 else "")
        fld = 1 if len(parts) > 1 else 0
        if not ys and not op.points:
            lv = live_xy(op)
            ys = _fmt(lv[1]) if lv else ""
        x0, y0 = tip_x, tip_y - 12.5 * s
        w = _box(sh, x0, y0, xs or " ", s, on=fld == 0, typed=True, locked=fld == 1)
        _box(sh, x0 + w + gap, y0, ys or " ", s, on=fld == 1, typed=bool(parts[1:] and parts[1]),
             select=fld == 1 and not (parts[1:] and parts[1]) and bool(ys))
        tip_y = y0 - gap
    elif polar(op) and not coord:
        # ---- Dimension Input (comme AutoCAD) : cote de la longueur parallèle au segment, du côté opposé à l'axe X ;
        # angle sur un arc de rayon égal au segment, depuis l'axe X (0 à 180°, du côté du curseur) ----
        last = op.points[-1]
        p0, p1 = project_px(rv3d, region, last), project_px(rv3d, region, op.cur)
        u, _v = _uv(op)
        pu = project_px(rv3d, region, last + u * max((op.cur - last).length, 1e-6))
        if p0 is not None and p1 is not None and (p1 - p0).length > 4 * s:
            dvec = (p1 - p0).normalized()
            du = (pu - p0).normalized() if (pu is not None and (pu - p0).length > 1e-3) else Vector((1.0, 0.0))
            left = Vector((-dvec.y, dvec.x))
            side = dvec.x * du.y - dvec.y * du.x          # > 0 : l'axe X est à gauche du segment
            nrm = -left if side > 1e-6 else (left if side < -1e-6 else (left if left.y >= 0 else -left))
            off = 24 * s
            q0, q1 = p0 + nrm * off, p1 + nrm * off
            sh.uniform_float("color", GUIDE)
            batch_for_shader(sh, 'LINES', {"pos": [tuple(p0), tuple(q0 + nrm * 3 * s), tuple(p1), tuple(q1 + nrm * 3 * s),
                                                    tuple(q0), tuple(q1)]}).draw(sh)
            dt = op.typed[0] if _num(op.typed[0]) else ""
            dist_txt = dt or _fmt(live_distance(op) or 0.0)
            mid = (q0 + q1) / 2
            blf.size(0, FONT * s)
            tw = blf.dimensions(0, dist_txt)[0] + 5 * s
            _box(sh, mid.x - tw / 2, mid.y - 6 * s, dist_txt, s, on=op.dyn_field == 0, typed=bool(dt),
                 locked=bool(dt) and op.dyn_field != 0, select=not dt and op.dyn_field == 0)
            ang = live_angle(op) or 0.0
            shown = ang if ang <= 180.0 else 360.0 - ang
            at = op.dyn_angle if angle_typed(op) is not None else ""
            ang_txt = (at or _fmt(shown, 0)) + "°"
            r = (p1 - p0).length
            a0 = math.atan2(du.y, du.x)
            a1 = math.atan2(dvec.y, dvec.x)
            da = (a1 - a0 + math.pi) % math.tau - math.pi      # le plus court chemin de l'axe X au segment
            c = p1 + Vector((0.0, -12 * s))
            if abs(da) > 1e-3:
                n = max(8, int(abs(da) * 32))
                arc = [tuple(p0 + Vector((math.cos(a0 + da * k / n), math.sin(a0 + da * k / n))) * r) for k in range(n + 1)]
                sh.uniform_float("color", GUIDE)
                batch_for_shader(sh, 'LINES', {"pos": [tuple(p0), tuple(p0 + du * r)]}).draw(sh)
                batch_for_shader(sh, 'LINE_STRIP', {"pos": arc}).draw(sh)
                am = a0 + da / 2
                c = p0 + Vector((math.cos(am), math.sin(am))) * (r + 10 * s)
            tw = blf.dimensions(0, ang_txt)[0] + 5 * s
            _box(sh, c.x - tw / 2, c.y - 6 * s, ang_txt, s, on=op.dyn_field == 1, typed=bool(at),
                 locked=bool(at) and op.dyn_field != 1, select=not at and op.dyn_field == 1)
    elif op.points and getattr(op, "NUMFIELDS", 0) and not coord:
        fields = True        # autres valeurs (rayon, côtés, hauteur...) : à droite de l'invite, voir plus bas
    elif "<" in coord:
        x0, y0 = tip_x, tip_y - 12.5 * s
        _box(sh, x0, y0, coord, s, on=True, typed=True)
        tip_y = y0 - gap

    # ---- bulle : repérage Ortho / Polar (comme AutoCAD), sinon l'invite et la flèche des options ----
    opts = options(op)
    op._dyn_rects = []
    txt = ""
    try:
        st = context.scene.dessin
        lab = getattr(op, "track_label", "") or ""
        if selecting:
            pass
        elif op.points and not coord and live_distance(op) and (lab or st.ortho or st.polar):
            # repérage : « Extension: 16.6577 < 14° », sinon « Ortho » / « Polar », comme AutoCAD
            w0 = lab.split()[0] if lab else ""
            name = ({"Ext": "Extension", "Polar": "Polar", "Ortho": "Ortho"}.get(w0) or (lab[:1].upper() + lab[1:])
                    if lab else ('Ortho' if st.ortho else 'Polar'))
            txt = f"{name}: {live_distance(op):.4f} < {_fmt(live_angle(op) or 0.0, 0)}°"
    except AttributeError:
        pass
    show_opts = False
    if not txt:
        txt = prompt_text(op)
        show_opts = bool(opts)
        if txt and show_opts:
            txt += " or"                      # « Specify next point or ▾ » : les options sont derrière la flèche
        elif txt and txt[-1] not in ":.?)":
            txt += ":"
    if txt:
        W, H = _tip(sh, tip_x, tip_y, txt, s, arrow=show_opts)
        if fields:
            x0, y0 = tip_x + W + 3 * s, tip_y - H
            live = live_distance(op) if op.NUMFIELDS == 1 else None
            for i in range(op.NUMFIELDS):
                t = op.typed[i] if i < len(op.typed) else ""
                ftxt = t or (_fmt(live) if (i == 0 and live is not None) else "")
                w = _box(sh, x0, y0, ftxt or " ", s, on=op.field == i, typed=bool(t), locked=bool(t) and op.field != i,
                         select=not t and op.field == i and bool(ftxt))
                x0 += w + 3 * s
        menu = getattr(op, "dyn_menu", None)
        if menu is not None and opts:
            ih = 13 * s
            blf.size(0, FONT * s)
            mw = max(blf.dimensions(0, f"{lab}   {k}")[0] for k, lab, _key in opts) + 16 * s
            top = tip_y - H - 1 * s
            _rect(sh, tip_x, top - ih * len(opts) - 2 * s, tip_x + mw, top, MENU_BG)
            _frame(sh, tip_x, top - ih * len(opts) - 2 * s, tip_x + mw, top, EDGE)
            for i, (k, lab, _key) in enumerate(opts):
                yy = top - 1 * s - ih * (i + 1)
                if i == menu:
                    _rect(sh, tip_x + 1 * s, yy, tip_x + mw - 1 * s, yy + ih, SEL_BG)
                op._dyn_rects.append((tip_x, yy, tip_x + mw, yy + ih))
                blf.color(0, *(TXT_ON if i == menu else TXT))
                blf.position(0, tip_x + 6 * s, yy + 3.5 * s, 0)
                blf.draw(0, lab)
                kw = blf.dimensions(0, k)[0]
                blf.position(0, tip_x + mw - 6 * s - kw, yy + 3.5 * s, 0)
                blf.draw(0, k)
    gpu.state.blend_set('NONE')


class DESSIN_OT_dyn_toggle(bpy.types.Operator):
    bl_idname = "dessin.dyn_toggle"
    bl_label = "Dynamic Input"
    bl_description = "Turns Dynamic Input on or off (fields next to the cursor, as in AutoCAD)"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from .cplane import cmd_log
        cmd_log(dyn_toggle(context))
        return {'FINISHED'}


DYN_KM = "3D View"
_KEYMAPS = []


def register_dyn_key():
    """Raccourci de Dynamic Input dans la vue 3D, sans touche par défaut (on la choisit dans les préférences). Il agit
    aussi pendant une commande : les outils laissent passer les touches qu'ils n'utilisent pas."""
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm is not None else None
    if kc is None:
        return
    km = kc.keymaps.new(name=DYN_KM, space_type='VIEW_3D')
    kmi = km.keymap_items.new(DESSIN_OT_dyn_toggle.bl_idname, 'NONE', 'PRESS')
    _KEYMAPS.append((km, kmi, km.name, kmi.idname))


def unregister_dyn_key():
    from .keymap_safe import remove_keymap_items
    remove_keymap_items(_KEYMAPS)


def user_dyn_kmi():
    """L'entrée de la configuration utilisateur (celle que l'on modifie dans les préférences ; Blender la garde)."""
    try:
        km = bpy.context.window_manager.keyconfigs.user.keymaps.get(DYN_KM)
        for kmi in (km.keymap_items if km is not None else ()):
            if kmi.idname == DESSIN_OT_dyn_toggle.bl_idname:
                return kmi
    except (AttributeError, RuntimeError, ReferenceError):
        pass
    return None


def dyn_key_text():
    """Touche donnée à Dynamic Input (« F12 », « Ctrl F12 »), ou "" s'il n'y en a pas."""
    kmi = user_dyn_kmi()
    if kmi is None or kmi.type == 'NONE' or not kmi.active:
        return ""
    try:
        return kmi.to_string()
    except (AttributeError, RuntimeError):
        return kmi.type


CLASSES = (DESSIN_OT_dyn_toggle,)


def _late_imports():
    pass
