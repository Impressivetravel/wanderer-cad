"""Wanderer CAD : outils non destructifs (résultats modifiables par les modificateurs de Blender).

Bend / Twist / Taper / Stretch (Simple Deform), Flow Along Curve et Array Along Curve (Geometry Nodes), Cage Edit
(Lattice), le groupe de nœuds d'Offset Surface avec History, et Merge Points / Reduce Mesh (nettoyages figés). Les
réglages se changent ensuite dans la liste des modificateurs (Properties)."""

import math

import bpy
from mathutils import Matrix, Vector

from .core import _link_object
from .cplane import nothing_done
from .history import (HISTORY_KEY, _GN, _gn_group, _sock, gn_input_set, history_set)

DEFORM_TYPES = {'MESH', 'CURVE'}


# ----------------------------------------------------------------------------------------------------------------
# aides
# ----------------------------------------------------------------------------------------------------------------

def _usable(o, types):
    return (o is not None and o.type in types and "dessin_dim" not in o.keys() and "dessin_hatch" not in o.keys()
            and not o.get("dessin_text"))


def _selection(context, types=DEFORM_TYPES, exclude=None):
    return [o for o in context.selected_objects if _usable(o, types) and o is not exclude]


def _local_box(o):
    B = [Vector(c) for c in o.bound_box]
    lo = Vector((min(b.x for b in B), min(b.y for b in B), min(b.z for b in B)))
    hi = Vector((max(b.x for b in B), max(b.y for b in B), max(b.z for b in B)))
    return lo, hi


def apply_modifier(context, o, md):
    """Fige un modificateur (History = No). False si Blender refuse (données partagées entre plusieurs objets...)."""
    try:
        with context.temp_override(object=o, active_object=o, selected_objects=[o], selected_editable_objects=[o]):
            bpy.ops.object.modifier_apply(modifier=md.name)
        return True
    except RuntimeError:
        return False


def curve_usable(o):
    """Courbe lue telle quelle par Geometry Nodes (History) : pas d'épaisseur, de remplissage ni de type de ligne
    tireté (ces courbes arrivent en maillage et le résultat serait vide)."""
    try:
        cu = o.data
        if cu.bevel_depth > 0.0 or cu.extrude > 0.0 or cu.bevel_object is not None:
            return False
        if cu.dimensions == '2D' and cu.fill_mode != 'NONE' and any(sp.use_cyclic_u for sp in cu.splines):
            return False
        return not any(m.type == 'NODES' and m.show_viewport for m in o.modifiers)
    except (AttributeError, ReferenceError):
        return False


def _ref(o):
    o["wd_history_ref"] = 1


def _origin_empty(context, o, P_local, name, size):
    """Repère (Empty) d'un modificateur, attaché à l'objet : il le suit quand on le déplace, et le déplacer seul change
    l'endroit d'où part la déformation."""
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = 'ARROWS'
    e.empty_display_size = max(size, 1e-3)
    for c in (o.users_collection or [context.scene.collection]):
        c.objects.link(e)
    mw = o.matrix_world
    loc, rot, _s = mw.decompose()
    e.parent = o
    e.matrix_parent_inverse = mw.inverted_safe()
    e.matrix_world = Matrix.LocRotScale(mw @ P_local, rot, None)
    e.hide_render = True
    _ref(e)
    return e


# ----------------------------------------------------------------------------------------------------------------
# 3. Bend / Twist / Taper / Stretch
# ----------------------------------------------------------------------------------------------------------------

DEFORM_METHODS = (
    ('BEND', "Bend", "Bends the object around the axis (Bend)"),
    ('TWIST', "Twist", "Twists the object around the axis (Twist)"),
    ('TAPER', "Taper", "Makes the object thinner or wider along the axis (Taper)"),
    ('STRETCH', "Stretch", "Stretches or squashes the object along the axis, its sides follow (Stretch)"),
)
# Bend de Blender : la déformation se fait le long de l'axe suivant (X autour de Z, Y autour de X, Z autour de Y)
BEND_ALONG = {'Z': 0, 'X': 1, 'Y': 2}


class DESSIN_OT_deform(bpy.types.Operator):
    bl_idname = "dessin.deform"
    bl_label = "Bend / Twist / Taper / Stretch"
    bl_description = ("Bends, twists, tapers or stretches the selected objects. With History, the result stays editable: "
                      "the value is changed in the list of modifiers (Properties) and moving the small axes placed on "
                      "the object moves where the deformation starts")
    bl_options = {'REGISTER', 'UNDO'}

    method: bpy.props.EnumProperty(name="Deform", items=DEFORM_METHODS, default='BEND')
    axis: bpy.props.EnumProperty(
        name="Axis", default='Z',
        items=(('X', "X", "The X axis of the object"), ('Y', "Y", "The Y axis of the object"),
               ('Z', "Z", "The Z axis of the object")))
    angle: bpy.props.FloatProperty(name="Angle", subtype='ANGLE', default=math.radians(45.0),
                                   min=-math.tau * 4, max=math.tau * 4,
                                   description="Total angle of the bend or of the twist")
    factor: bpy.props.FloatProperty(name="Factor", default=0.5, soft_min=-2.0, soft_max=2.0,
                                    description="Amount of taper or stretch (0: no change)")
    origin: bpy.props.EnumProperty(
        name="From", default='BASE',
        items=(('BASE', "Start", "The deformation starts at one end of the object"),
               ('CENTER', "Center", "The deformation is centered on the object"),
               ('ORIGIN', "Origin", "The deformation starts at the origin of the object")))
    history: bpy.props.BoolProperty(name="History", default=True,
                                    description="Keeps the result editable (modifier) instead of a frozen shape")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(_selection(context))

    def invoke(self, context, event):
        self.history = _hist_default(self.bl_idname)
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        col = self.layout.column()
        col.row(align=True).prop(self, "method", expand=True)
        if self.method in {'BEND', 'TWIST'}:
            col.prop(self, "angle")
        else:
            col.prop(self, "factor")
        row = col.row(align=True)
        row.label(text="Around" if self.method == 'BEND' else "Along")
        row.prop(self, "axis", expand=True)
        col.prop(self, "origin")
        col.prop(self, "history")

    def execute(self, context):
        objs = _selection(context)
        if not objs:
            return nothing_done(self, "Bend / Twist / Taper / Stretch: select the objects to deform first")
        history_set(self.bl_idname, self.history)
        a = "XYZ".index(self.axis)
        along = BEND_ALONG[self.axis] if self.method == 'BEND' else a
        title = dict((k, n) for k, n, _d in DEFORM_METHODS)[self.method]
        done, frozen_fail = 0, 0
        for o in objs:
            lo, hi = _local_box(o)
            c = (lo + hi) / 2.0
            if self.origin == 'ORIGIN':
                P = Vector()
            elif self.origin == 'CENTER':
                P = c
            else:
                P = c.copy()
                P[along] = lo[along]
            size = max((hi - lo).length * 0.15, 1e-3)
            e = _origin_empty(context, o, P, title + " Origin", size)
            md = o.modifiers.new(title, 'SIMPLE_DEFORM')
            md.deform_method = self.method
            md.deform_axis = self.axis
            md.origin = e
            if self.method in {'BEND', 'TWIST'}:
                md.angle = self.angle
            else:
                md.factor = self.factor
            if self.history:
                o[HISTORY_KEY] = o.get(HISTORY_KEY) or title
            else:
                ok = apply_modifier(context, o, md)
                if not ok:
                    o.modifiers.remove(md)
                    frozen_fail += 1
                bpy.data.objects.remove(e)
                if not ok:
                    continue
            done += 1
        if frozen_fail:
            self.report({'WARNING'}, f"{title}: {frozen_fail} object(s) could not be frozen (shared data?)")
        if not done:
            return {'CANCELLED'}
        self.report({'INFO'}, f"{title}: {done} object(s)")
        return {'FINISHED'}


_HIST_DEFAULT_ON = {"dessin.deform", "dessin.flow_crv", "dessin.array_crv"}


def _hist_default(key):
    """History de ces commandes : Yes la première fois (leur intérêt), puis le dernier choix."""
    from .history import _HISTORY_MEM
    if key not in _HISTORY_MEM:
        return key in _HIST_DEFAULT_ON
    return bool(_HISTORY_MEM[key])


# ----------------------------------------------------------------------------------------------------------------
# groupes de nœuds
# ----------------------------------------------------------------------------------------------------------------

def _axis_vectors(g, axis_socket):
    """Axe choisi (0 X, 1 Y, 2 Z) et les deux suivants (repère direct) en vecteurs unitaires."""
    def eq(k):
        c = g.node("FunctionNodeCompare", data_type='INT', operation='EQUAL')
        ins = [s for s in c.inputs if s.enabled and s.type == 'INT'] or [s for s in c.inputs if s.enabled]
        g.link(axis_socket, ins[0])                 # (Blender 4.2 : prises A / B de chaque type ; 5.x : deux prises)
        ins[1].default_value = k
        return c.outputs[0]
    e0, e1, e2 = eq(0), eq(1), eq(2)

    def comb(x, y, z):
        cb = g.node("ShaderNodeCombineXYZ")
        for i, s in enumerate((x, y, z)):
            g.link(s, cb.inputs[i])
        return cb.outputs[0]
    return comb(e0, e1, e2), comb(e2, e0, e1), comb(e1, e2, e0)


def _frame_curve(g, curve, upright_socket):
    """Courbe avec ses normales : à torsion minimale, ou horizontales (la section reste droite) si upright."""
    mt = g.node("GeometryNodeSetCurveNormal")
    g.link(curve, mt.inputs["Curve"])
    mz = g.node("GeometryNodeSetCurveNormal")
    g.link(curve, mz.inputs["Curve"])
    try:
        mt.inputs["Mode"].default_value = "Minimum Twist"
        mz.inputs["Mode"].default_value = "Z Up"
    except (KeyError, TypeError):
        mt.mode, mz.mode = 'MINIMUM_TWIST', 'Z_UP'
    sw = g.node("GeometryNodeSwitch", input_type='GEOMETRY')
    g.link(upright_socket, sw.inputs[0])
    g.link(mt.outputs[0], sw.inputs[1])
    g.link(mz.outputs[0], sw.inputs[2])
    return sw.outputs[0]


def _build_flow(ng):
    """Flow Along Curve : l'objet (sa boîte, le long de l'axe choisi) est posé sur la courbe depuis son début ; la
    distance au centre de la boîte devient la distance à la courbe (repère de la courbe)."""
    _sock(ng, "Geometry", 'NodeSocketGeometry')
    _sock(ng, "Curve", 'NodeSocketObject', desc="Curve the object follows")
    s = _sock(ng, "Axis", 'NodeSocketInt', 0, desc="Axis of the object laid along the curve (0: X, 1: Y, 2: Z)")
    s.min_value, s.max_value = 0, 2
    _sock(ng, "Stretch", 'NodeSocketBool', False, desc="The object is stretched to the length of the curve")
    _sock(ng, "Keep Z Up", 'NodeSocketBool', True, desc="The object stays upright along the curve")
    _sock(ng, "Geometry", 'NodeSocketGeometry', in_out='OUTPUT')
    g = _GN(ng)
    gi = g.node("NodeGroupInput")
    go = g.node("NodeGroupOutput")
    crv = _frame_curve(g, g.curve_of(gi.outputs["Curve"]), gi.outputs["Keep Z Up"])
    A, A2, A3 = _axis_vectors(g, gi.outputs["Axis"])
    bb = g.node("GeometryNodeBoundBox")
    g.link(gi.outputs["Geometry"], bb.inputs[0])
    lo, hi = bb.outputs["Min"], bb.outputs["Max"]
    c = g.vec('SCALE', g.vec('ADD', lo, hi), scale=0.5)
    P = g.node("GeometryNodeInputPosition").outputs[0]
    s_ = g.vec('DOT_PRODUCT', g.vec('SUBTRACT', P, lo), A)
    L = g.vec('DOT_PRODUCT', g.vec('SUBTRACT', hi, lo), A)
    cl = g.node("GeometryNodeCurveLength")
    g.link(crv, cl.inputs[0])
    k = g.math('DIVIDE', cl.outputs[0], g.math('MAXIMUM', L, 1e-9))
    sw = g.node("GeometryNodeSwitch", input_type='FLOAT')
    g.link(gi.outputs["Stretch"], sw.inputs[0])
    sw.inputs[1].default_value = 1.0
    g.link(k, sw.inputs[2])
    dist = g.math('MULTIPLY', s_, sw.outputs[0])
    sc = g.node("GeometryNodeSampleCurve", mode='LENGTH', use_all_curves=True)
    g.link(crv, sc.inputs["Curves"])
    g.link(dist, sc.inputs["Length"])
    T = g.vec('NORMALIZE', sc.outputs["Tangent"])
    N = g.vec('NORMALIZE', sc.outputs["Normal"])
    B = g.vec('CROSS_PRODUCT', T, N)
    d = g.vec('SUBTRACT', P, c)
    u = g.vec('DOT_PRODUCT', d, A2)
    v = g.vec('DOT_PRODUCT', d, A3)
    # repère de la courbe (T, -N, -B) ↔ (A, A2, A3) : courbe le long de X à plat, normale -Y (vérifié), donc -B = Z :
    # le dessus de l'objet reste vers le haut
    pos = g.vec('ADD', sc.outputs["Position"], g.vec('ADD', g.vec('SCALE', N, scale=g.math('MULTIPLY', u, -1.0)),
                                                       g.vec('SCALE', B, scale=g.math('MULTIPLY', v, -1.0))))
    sp = g.node("GeometryNodeSetPosition")
    g.link(gi.outputs["Geometry"], sp.inputs["Geometry"])
    g.link(pos, sp.inputs["Position"])
    g.link(sp.outputs[0], go.inputs[0])


def _build_array_crv(ng):
    """Array Along Curve : copies de l'objet réparties le long de la courbe (origine de l'objet sur chaque point),
    tournées avec elle si Align."""
    _sock(ng, "Geometry", 'NodeSocketGeometry')
    _sock(ng, "Curve", 'NodeSocketObject', desc="Curve along which the copies are placed")
    s = _sock(ng, "Count", 'NodeSocketInt', 5, desc="Number of copies (evenly spaced, both ends of an open curve)")
    s.min_value = 1
    _sock(ng, "Align", 'NodeSocketBool', True, desc="The copies turn with the curve")
    _sock(ng, "Keep Z Up", 'NodeSocketBool', True, desc="The copies stay upright when they turn with the curve")
    _sock(ng, "Keep Original", 'NodeSocketBool', False, desc="Also keeps the object where it is")
    _sock(ng, "Geometry", 'NodeSocketGeometry', in_out='OUTPUT')
    g = _GN(ng)
    gi = g.node("NodeGroupInput")
    go = g.node("NodeGroupOutput")
    crv = _frame_curve(g, g.curve_of(gi.outputs["Curve"]), gi.outputs["Keep Z Up"])
    cp = g.node("GeometryNodeCurveToPoints", mode='COUNT')
    g.link(crv, cp.inputs["Curve"])
    g.link(gi.outputs["Count"], cp.inputs["Count"])
    # rotation des points : X le long de la tangente, Z vers -B (même repère que Flow Along Curve)
    T = cp.outputs["Tangent"]
    N = cp.outputs["Normal"]
    a1 = g.node("FunctionNodeAlignRotationToVector", axis='X', pivot_axis='AUTO')
    g.link(T, a1.inputs["Vector"])
    a2 = g.node("FunctionNodeAlignRotationToVector", axis='Z', pivot_axis='X')
    g.link(a1.outputs[0], a2.inputs["Rotation"])
    g.link(g.vec('CROSS_PRODUCT', N, T), a2.inputs["Vector"])      # -B = N × T (vers le haut sur une courbe à plat)
    rs = g.node("GeometryNodeSwitch", input_type='ROTATION')
    g.link(gi.outputs["Align"], rs.inputs[0])
    g.link(a2.outputs[0], rs.inputs[2])
    ip = g.node("GeometryNodeInstanceOnPoints")
    g.link(cp.outputs["Points"], ip.inputs["Points"])
    g.link(gi.outputs["Geometry"], ip.inputs["Instance"])
    g.link(rs.outputs[0], ip.inputs["Rotation"])
    rz = g.node("GeometryNodeRealizeInstances")
    g.link(ip.outputs[0], rz.inputs[0])
    keep = g.node("GeometryNodeSwitch", input_type='GEOMETRY')
    g.link(gi.outputs["Keep Original"], keep.inputs[0])
    g.link(gi.outputs["Geometry"], keep.inputs[2])
    j = g.node("GeometryNodeJoinGeometry")
    g.link(keep.outputs[0], j.inputs[0])
    g.link(rz.outputs[0], j.inputs[0])
    g.link(j.outputs[0], go.inputs[0])


def _build_offset(ng):
    """Offset Surface avec History : la surface d'un autre objet décalée le long de ses normales (épaisseur fermée si
    Solid, centrée si Both Sides). Chaque sommet est décalé de Distance / moyenne(N_sommet · N_face) le long de sa
    normale : distance exacte pour chaque face aux coins d'une boîte, comme le calcul sans History."""
    _sock(ng, "Geometry", 'NodeSocketGeometry')
    _sock(ng, "Surface", 'NodeSocketObject', desc="Surface that is offset (kept, the offset follows its changes)")
    _sock(ng, "Distance", 'NodeSocketFloat', 0.1, desc="Offset distance (negative: other side)")
    _sock(ng, "Solid", 'NodeSocketBool', False, desc="Closes the space between the surface and its offset")
    _sock(ng, "Both Sides", 'NodeSocketBool', False, desc="Solid: the thickness is centered on the surface")
    _sock(ng, "Geometry", 'NodeSocketGeometry', in_out='OUTPUT')
    try:
        ng.interface.items_tree["Distance"].subtype = 'DISTANCE'
    except (KeyError, AttributeError, TypeError):
        pass
    g = _GN(ng)
    gi = g.node("NodeGroupInput")
    go = g.node("NodeGroupOutput")
    oi = g.node("GeometryNodeObjectInfo", transform_space='RELATIVE')
    g.link(gi.outputs["Surface"], oi.inputs["Object"])
    rz = g.node("GeometryNodeRealizeInstances")
    g.link(oi.outputs["Geometry"], rz.inputs[0])
    # décalage unitaire exact de chaque sommet, gardé dans un attribut (il suit les sommets copiés par l'extrusion)
    Nrm = g.node("GeometryNodeInputNormal").outputs[0]
    f1 = g.node("GeometryNodeFieldOnDomain", domain='FACE', data_type='FLOAT_VECTOR')
    g.link(Nrm, f1.inputs[0])
    f2 = g.node("GeometryNodeFieldOnDomain", domain='POINT', data_type='FLOAT_VECTOR')
    g.link(f1.outputs[0], f2.inputs[0])
    k = g.math('MAXIMUM', g.vec('DOT_PRODUCT', Nrm, f2.outputs[0]), 0.2)
    unit = g.vec('SCALE', Nrm, scale=g.math('DIVIDE', 1.0, k))
    st = g.node("GeometryNodeStoreNamedAttribute", data_type='FLOAT_VECTOR', domain='POINT')
    g.link(rz.outputs[0], st.inputs["Geometry"])
    st.inputs["Name"].default_value = "wd_offset"
    g.link(unit, st.inputs["Value"])
    src = st.outputs[0]
    na = g.node("GeometryNodeInputNamedAttribute", data_type='FLOAT_VECTOR')
    na.inputs["Name"].default_value = "wd_offset"
    U = na.outputs[0] if na.outputs[0].type == 'VECTOR' else na.outputs["Attribute"]
    D = gi.outputs["Distance"]
    # surface seule : décalée de Distance
    sp = g.node("GeometryNodeSetPosition")
    g.link(src, sp.inputs["Geometry"])
    g.link(g.vec('SCALE', U, scale=D), sp.inputs["Offset"])
    # épaisseur : base (décalée de -|D| si Both Sides), extrusion sans décalage, puis le dessus posé à |D| (ou 2|D|)
    absd = g.math('ABSOLUTE', D)
    both = gi.outputs["Both Sides"]
    sb = g.node("GeometryNodeSwitch", input_type='FLOAT')
    g.link(both, sb.inputs[0])
    sb.inputs[1].default_value = 0.0
    g.link(g.math('MULTIPLY', absd, -1.0), sb.inputs[2])
    base = g.node("GeometryNodeSetPosition")
    g.link(src, base.inputs["Geometry"])
    g.link(g.vec('SCALE', U, scale=sb.outputs[0]), base.inputs["Offset"])
    se = g.node("GeometryNodeSwitch", input_type='FLOAT')
    g.link(both, se.inputs[0])
    g.link(D, se.inputs[1])
    g.link(g.math('MULTIPLY', absd, 2.0), se.inputs[2])
    ex = g.node("GeometryNodeExtrudeMesh", mode='FACES')
    g.link(base.outputs[0], ex.inputs["Mesh"])
    ex.inputs["Offset Scale"].default_value = 0.0
    ex.inputs["Individual"].default_value = False
    # sommets du dessus : ceux qui touchent une face « Top » de l'extrusion
    tf = g.node("GeometryNodeFieldOnDomain", domain='FACE', data_type='FLOAT')
    g.link(ex.outputs["Top"], tf.inputs[0])
    tp = g.node("GeometryNodeFieldOnDomain", domain='POINT', data_type='FLOAT')
    g.link(tf.outputs[0], tp.inputs[0])
    top = g.node("FunctionNodeCompare", data_type='FLOAT', operation='GREATER_THAN')
    ins = [x for x in top.inputs if x.enabled]
    g.link(tp.outputs[0], ins[0])
    ins[1].default_value = 1e-6
    up = g.node("GeometryNodeSetPosition")
    g.link(ex.outputs["Mesh"], up.inputs["Geometry"])
    g.link(top.outputs[0], up.inputs["Selection"])
    g.link(g.vec('SCALE', U, scale=se.outputs[0]), up.inputs["Offset"])
    fl = g.node("GeometryNodeFlipFaces")
    g.link(base.outputs[0], fl.inputs[0])
    j = g.node("GeometryNodeJoinGeometry")
    g.link(fl.outputs[0], j.inputs[0])
    g.link(up.outputs[0], j.inputs[0])
    mg = g.node("GeometryNodeMergeByDistance")
    g.link(j.outputs[0], mg.inputs[0])
    mg.inputs["Distance"].default_value = 1e-6
    # extrusion vers l'intérieur (Distance < 0, sans Both Sides) : les faces seraient retournées
    neg = g.node("FunctionNodeCompare", data_type='FLOAT', operation='LESS_THAN')
    ins = [x for x in neg.inputs if x.enabled]
    g.link(se.outputs[0], ins[0])
    ins[1].default_value = 0.0
    fl2 = g.node("GeometryNodeFlipFaces")
    g.link(mg.outputs[0], fl2.inputs[0])
    sneg = g.node("GeometryNodeSwitch", input_type='GEOMETRY')
    g.link(neg.outputs[0], sneg.inputs[0])
    g.link(mg.outputs[0], sneg.inputs[1])
    g.link(fl2.outputs[0], sneg.inputs[2])
    out = g.node("GeometryNodeSwitch", input_type='GEOMETRY')
    g.link(gi.outputs["Solid"], out.inputs[0])
    g.link(sp.outputs[0], out.inputs[1])
    g.link(sneg.outputs[0], out.inputs[2])
    rm = g.node("GeometryNodeRemoveAttribute")
    g.link(out.outputs[0], rm.inputs[0])
    rm.inputs["Name"].default_value = "wd_offset"
    g.link(rm.outputs[0], go.inputs[0])


def flow_group():
    return _gn_group("Wanderer Flow Along Curve", _build_flow)


def array_crv_group():
    return _gn_group("Wanderer Array Along Curve", _build_array_crv)


def offset_group():
    return _gn_group("Wanderer Offset Surface", _build_offset)


def history_offset_surface(context, src, dist, solid, both):
    """Offset Surface avec History : nouvel objet (même repère que la surface) construit par Geometry Nodes."""
    me = bpy.data.meshes.new("Offset " + src.name)
    obj = bpy.data.objects.new("Offset " + src.name, me)
    for c in (src.users_collection or [context.scene.collection]):
        c.objects.link(obj)
    # repère sans échelle : la surface arrive mise à l'échelle, Distance et normales sont des valeurs vraies (monde)
    loc, rot, _sc = src.matrix_world.decompose()
    obj.matrix_world = Matrix.LocRotScale(loc, rot, None)
    md = obj.modifiers.new("Offset Surface", 'NODES')
    md.node_group = offset_group()
    gn_input_set(md, "Surface", src)
    gn_input_set(md, "Distance", float(dist))
    gn_input_set(md, "Solid", bool(solid))
    gn_input_set(md, "Both Sides", bool(both))
    obj[HISTORY_KEY] = "Offset Surface"
    _ref(src)
    return obj


# ----------------------------------------------------------------------------------------------------------------
# 6. Flow Along Curve  /  7. Array Along Curve
# ----------------------------------------------------------------------------------------------------------------

def _curve_and_objects(context, types):
    crv = context.view_layer.objects.active
    if crv is None or crv.type != 'CURVE':
        return None, []
    return crv, [o for o in _selection(context, types) if o is not crv]


class _CurveModifierOp(bpy.types.Operator):
    bl_options = {'REGISTER', 'UNDO'}
    history: bpy.props.BoolProperty(name="History", default=True,
                                    description="Keeps the result editable (modifier) instead of a frozen shape")
    keep_up: bpy.props.BoolProperty(name="Keep Z up", default=True,
                                    description="The objects stay upright along the curve (otherwise they twist with it)")

    @classmethod
    def poll(cls, context):
        a = context.view_layer.objects.active if context.view_layer else None
        return context.mode == 'OBJECT' and a is not None and a.type == 'CURVE' and len(context.selected_objects) >= 2

    def invoke(self, context, event):
        self.history = _hist_default(self.bl_idname)
        return context.window_manager.invoke_props_dialog(self, width=320)

    def run(self, context, title, group, settings):
        crv, objs = _curve_and_objects(context, DEFORM_TYPES)
        if crv is None or not objs:
            return nothing_done(self, f"{title}: select the objects, then the curve last")
        if not curve_usable(crv):
            return nothing_done(self, f"{title}: the curve must be a plain curve (no thickness, fill or dashed linetype)")
        history_set(self.bl_idname, self.history)
        n = fail = kept = 0
        for o in objs:
            md = o.modifiers.new(title, 'NODES')
            md.node_group = group()
            gn_input_set(md, "Curve", crv)
            for k, v in settings(o).items():
                gn_input_set(md, k, v)
            if self.history or o.type != 'MESH':
                # (une courbe ne peut pas recevoir le résultat figé : elle garde le modificateur, donc History)
                o[HISTORY_KEY] = o.get(HISTORY_KEY) or title
                _ref(crv)
                kept += o.type != 'MESH' and not self.history
            elif not apply_modifier(context, o, md):
                o.modifiers.remove(md)
                fail += 1
                continue
            n += 1
        if kept:
            self.report({'WARNING'}, f"{title}: {kept} curve(s) keep History (a curve cannot hold the frozen result)")
        if fail:
            self.report({'WARNING'}, f"{title}: {fail} object(s) could not be frozen (shared data?)")
        self.report({'INFO'}, f"{title}: {n} object(s)")
        return {'FINISHED'} if n else {'CANCELLED'}


def _long_axis(o):
    lo, hi = _local_box(o)
    d = [(hi - lo)[i] * o.matrix_world.to_3x3().col[i].length for i in range(3)]
    return max(range(3), key=lambda i: d[i])


class DESSIN_OT_flow_crv(_CurveModifierOp):
    bl_idname = "dessin.flow_crv"
    bl_label = "Flow Along Curve"
    bl_description = ("Lays the selected objects along a curve and bends them with it, from its start. Select the objects, "
                      "then the curve last. With History, changing the curve changes the result")

    axis: bpy.props.EnumProperty(
        name="Along", default='AUTO',
        items=(('AUTO', "Longest", "The longest side of each object follows the curve"),
               ('X', "X", "The X axis of the object follows the curve"), ('Y', "Y", "The Y axis of the object follows the curve"),
               ('Z', "Z", "The Z axis of the object follows the curve")))
    stretch: bpy.props.BoolProperty(name="Stretch", default=False,
                                    description="Each object is stretched to the length of the curve")

    def draw(self, context):
        col = self.layout.column()
        col.row(align=True).prop(self, "axis", expand=True)
        col.prop(self, "stretch")
        col.prop(self, "keep_up")
        col.prop(self, "history")

    def execute(self, context):
        def settings(o):
            ax = _long_axis(o) if self.axis == 'AUTO' else "XYZ".index(self.axis)
            return {"Axis": ax, "Stretch": self.stretch, "Keep Z Up": self.keep_up}
        return self.run(context, "Flow Along Curve", flow_group, settings)


class DESSIN_OT_array_crv(_CurveModifierOp):
    bl_idname = "dessin.array_crv"
    bl_label = "Array Along Curve"
    bl_description = ("Copies the selected objects along a curve, evenly spaced (their origin on each point). Select the "
                      "objects, then the curve last. With History, the number of copies and the curve stay editable")

    count: bpy.props.IntProperty(name="Copies", default=5, min=1, soft_max=200,
                                 description="Number of copies along the curve")
    align: bpy.props.BoolProperty(name="Align", default=True, description="The copies turn with the curve")
    keep: bpy.props.BoolProperty(name="Keep original", default=False, description="Also keeps the object where it is")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "count")
        col.prop(self, "align")
        if self.align:
            col.prop(self, "keep_up")
        col.prop(self, "keep")
        col.prop(self, "history")

    def execute(self, context):
        def settings(o):
            return {"Count": self.count, "Align": self.align, "Keep Z Up": self.keep_up, "Keep Original": self.keep}
        return self.run(context, "Array Along Curve", array_crv_group, settings)


# ----------------------------------------------------------------------------------------------------------------
# 8. Cage Edit
# ----------------------------------------------------------------------------------------------------------------

class DESSIN_OT_cage_edit(bpy.types.Operator):
    bl_idname = "dessin.cage_edit"
    bl_label = "Cage Edit"
    bl_description = ("Puts a cage of control points around the selected objects: moving the points of the cage "
                      "(Edit Mode) deforms the objects smoothly. The cage stays: the objects follow it until frozen")
    bl_options = {'REGISTER', 'UNDO'}

    points_u: bpy.props.IntProperty(name="Points X", default=4, min=2, max=64, description="Points of the cage along X")
    points_v: bpy.props.IntProperty(name="Points Y", default=4, min=2, max=64, description="Points of the cage along Y")
    points_w: bpy.props.IntProperty(name="Points Z", default=4, min=2, max=64, description="Points of the cage along Z")
    smooth: bpy.props.BoolProperty(name="Smooth", default=True,
                                   description="Smooth deformation (otherwise straight between the points of the cage)")
    edit: bpy.props.BoolProperty(name="Edit the cage", default=True,
                                 description="Goes straight to editing the points of the cage")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(_selection(context))

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context):
        objs = _selection(context)
        if not objs:
            return nothing_done(self, "Cage Edit: select the objects to deform first")
        # boîte commune, dans le repère du premier objet si tous ont la même orientation, sinon celle du monde
        R = objs[0].matrix_world.to_3x3().normalized()
        same = all(abs(a - b) < 1e-5 for o in objs
                   for ra, rb in zip(o.matrix_world.to_3x3().normalized(), R) for a, b in zip(ra, rb))
        if not same:
            R = Matrix.Identity(3)
        Ri = R.transposed()
        pts = []
        for o in objs:
            for c in o.bound_box:
                pts.append(Ri @ (o.matrix_world @ Vector(c)))
        lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
        hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
        size = hi - lo
        m = max(max(size), 1e-6)
        dims = Vector([max(s, m * 0.02) for s in size])
        # un peu plus grande que les objets : leurs bords suivent aussi les points de la cage
        dims *= 1.002
        center = R @ ((lo + hi) / 2.0)
        lt = bpy.data.lattices.new("Cage")
        lt.points_u, lt.points_v, lt.points_w = self.points_u, self.points_v, self.points_w
        kind = 'KEY_BSPLINE' if self.smooth else 'KEY_LINEAR'
        lt.interpolation_type_u = lt.interpolation_type_v = lt.interpolation_type_w = kind
        cage = bpy.data.objects.new("Cage", lt)
        for c in (objs[0].users_collection or [context.scene.collection]):
            c.objects.link(cage)
        cage.matrix_world = Matrix.LocRotScale(center, R.to_quaternion(), dims)
        cage.show_in_front = True
        _ref(cage)
        for o in objs:
            md = o.modifiers.new("Cage", 'LATTICE')
            md.object = cage
        for o in context.selected_objects:
            o.select_set(False)
        cage.select_set(True)
        context.view_layer.objects.active = cage
        if self.edit:
            try:
                bpy.ops.object.mode_set(mode='EDIT')
            except RuntimeError:
                pass
        self.report({'INFO'}, f"Cage Edit: {len(objs)} object(s), move the points of the cage")
        return {'FINISHED'}


# ----------------------------------------------------------------------------------------------------------------
# 10. Merge Points (Weld)  /  Reduce Mesh (Decimate)
# ----------------------------------------------------------------------------------------------------------------

def _mesh_count(objs):
    return sum(len(o.data.vertices) for o in objs if o.type == 'MESH')


class _MeshModOp(bpy.types.Operator):
    # Merge Points / Reduce Mesh : nettoyages faits une fois, sur le maillage lui-même (sans History, comme dans Rhino)
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and bool(_selection(context, {'MESH'}))

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def run(self, context, title, kind, setup):
        objs = _selection(context, {'MESH'})
        if not objs:
            return nothing_done(self, f"{title}: select meshes first")
        before = after = fail = 0
        for o in objs:
            n0 = len(o.data.vertices)
            md = o.modifiers.new(title, kind)
            setup(md)
            o.modifiers.move(len(o.modifiers) - 1, 0)     # (appliqué au maillage de base, avant les autres modificateurs)
            if not apply_modifier(context, o, md):
                o.modifiers.remove(md)
                fail += 1
                continue
            before += n0
            after += len(o.data.vertices)
        if fail:
            self.report({'WARNING'}, f"{title}: {fail} object(s) could not be changed (data shared with other objects?)")
        if fail == len(objs):
            return {'CANCELLED'}
        self.report({'INFO'}, f"{title}: {before} → {after} points")
        return {'FINISHED'}


class DESSIN_OT_weld_points(_MeshModOp):
    bl_idname = "dessin.weld_points"
    bl_label = "Merge Points"
    bl_description = ("Merges the points of the selected meshes that are closer than the distance (closes small gaps "
                      "after an import)")

    distance: bpy.props.FloatProperty(name="Distance", default=0.001, min=0.0, soft_max=0.1, subtype='DISTANCE',
                                      description="Points closer than this become one")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "distance")

    def execute(self, context):
        def setup(md):
            md.merge_threshold = self.distance
        return self.run(context, "Merge Points", 'WELD', setup)


class DESSIN_OT_reduce_mesh(_MeshModOp):
    bl_idname = "dessin.reduce_mesh"
    bl_label = "Reduce Mesh"
    bl_description = ("Reduces the number of faces of the selected meshes while keeping their shape (heavy imports, "
                      "scans)")

    ratio: bpy.props.FloatProperty(name="Keep", default=0.5, min=0.0, max=1.0, subtype='FACTOR',
                                   description="Share of the faces kept (0.5: half)")
    planar: bpy.props.BoolProperty(name="Flat faces only", default=False,
                                   description="Only merges faces lying in the same plane (keeps the shape exactly)")
    angle: bpy.props.FloatProperty(name="Angle", default=math.radians(1.0), min=0.0, max=math.pi, subtype='ANGLE',
                                   description="Flat faces only: faces closer than this angle count as flat")

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "planar")
        col.prop(self, "angle" if self.planar else "ratio")

    def execute(self, context):
        def setup(md):
            if self.planar:
                md.decimate_type = 'DISSOLVE'
                md.angle_limit = self.angle
            else:
                md.ratio = self.ratio
        return self.run(context, "Reduce Mesh", 'DECIMATE', setup)


CLASSES = (DESSIN_OT_deform, DESSIN_OT_flow_crv, DESSIN_OT_array_crv, DESSIN_OT_cage_edit, DESSIN_OT_weld_points,
           DESSIN_OT_reduce_mesh)


def _late_imports():
    pass
