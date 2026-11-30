# Wanderer CAD 2.96.131 — what's new since 2.96.130

131 reorganizes the **N sidebar** around a new **Properties for Wanderer** panel and an **Outliner**, makes it much easier to **go back to Blender's own tools**, makes **Quick Type** visible, adds a **zoom menu**, and polishes the **bottom bars** (sharper text, smooth shapes, right size on Retina screens).

After updating, **restart Blender** (or disable and re-enable Wanderer): Blender can keep drawing the previous version until then.

## Sidebar (N)

- Two tabs: **Properties** (Properties · Layers · Outliner) and **Wanderer** (Tools · Filters · Layout), each with its own inner tabs. The Tools list is always open.
- **Properties for Wanderer** shows and edits the selection: layer, color (By Layer), linetype, print width, material, display, geometry, measurements (lengths, areas and volumes in m² / m³), and the hatch, dimension, block, group and clipping plane of the selection.
- **Materials** work as in Blender's Material tab: slot list, + / −, the menu (Copy Material, Copy to Selected, Paste, Remove Unused Slots, Remove All), move up / down, Assign / Select / Deselect in Edit Mode. With several objects, the active object's slots are shown.
- **Outliner**: collections and their objects, as in Blender's Outliner. Color tags and colored indent lines, right-click menus, double-click to rename, Shift + click (recursive), Ctrl + click (isolate), Shift + click range select, Shift + A over the list (expand / collapse all), keys H, Alt + H, A, Alt + A, X, Delete, F2, period. Filter menu for the restriction columns and object types.
- **Layer commands** like AutoCAD: **Isolate Layer**, **Freeze Layer**, **Unisolate**, **Thaw All Layers** (command line, right-click menu, Properties).
- **Info line** under the viewport statistics: collection path and material of the selection, in Blender's own text style.

## Back to Blender, and Quick Type

- The **W** at the top of the toolbar (now before Select) switches **only the viewport you click in** to Blender's tools. That viewport becomes plain Blender: no bottom bars, no Quick Type, Space and the middle button work as in Blender. Click W again to come back.
- **Quick Type** has a **switch at the end of the command line**, with a tooltip about its shortcuts. When it is on, the field says "Type any letter to start a command". Shift + Q still toggles it.
- The command line says which key opens it: "Type a command by pressing Space" (or Enter).
- Preferences: under the workflow presets, a line says whether Quick Type is on and how to switch it.
- With Quick Type on, **Space repeats the last command** directly, as in AutoCAD, also when Quick Type turns on by itself in 2D views (#29).

## Navigation

- New **zoom menu** in the toolbar: **Zoom Window** (drag a rectangle, Ctrl: zoom out), **Zoom Extents**, **Zoom Selected** (act at once) and **Zoom Target** (click the point, then the size of the area). Commands `zw`, `z`, `zs`, `zt`.
- In **2D views** the middle button (or your orbit button) always **pans**, as in Rhino and AutoCAD; the option was removed (#9).
- Orbiting out of a 2D view is now **Shift + middle button** by default (and with the AutoCAD preset), so **Alt + middle drag** gives back Blender's gestures to switch views. Rhino preset: Ctrl + Shift + right button; 3ds Max preset: Alt + middle still orbits.
- In 2D views the **Clip End follows the zoom**, so drawings stay visible when you zoom out (#48).

## Toolbar

- Shorter names: **Move, Copy, Rotate, Polyline, Pen, Plane, Dimension**.
- Solids in two menus: **Box** (Box, Pyramid, Truncated Pyramid) and **Cylinder** (Cylinder, Cone, Truncated Cone, Tube, Sphere, Ellipsoid, Truncated Sphere, Torus).
- Surfaces: **Plane**, **Planar Surface** (with Edge Surface, Network Surface, Patch) and **Surface from Corner Points** side by side.
- Icon colors renamed **Wanderer Classic**, **Wanderer Blueprint**, **Wanderer Ochre**; Target removed.

## Tools

- **Polyline**, curves, Pen and Surface from Corner Points: a point snapped on an object keeps its **real 3D position**, so a line can join two points at different heights (#33). Free points stay in the plane through the last point; the Project snap still flattens everything.
- **Polyline**: press **A** (or **R**) to draw **arcs** tangent to the previous segment, **L** to go back to lines, like the Arc option of PLINE in AutoCAD (#47). Backspace removes a whole arc; clicking the first point in arc mode closes the shape with an arc. A polyline with arcs is made of true arcs (a Bézier curve), without arcs it stays a polyline as before.
- **Smash**, **Squish**, **SquishBack** and **Flow Along Surface** (#52), in the menu of Unroll Surface. Wanderer works with meshes, not NURBS: the results follow the faces of the surface, so a denser surface gives a more precise pattern.
  - **Smash** flattens any surface, even one that does not unroll (quick, approximate lengths).
  - **Squish** flattens it as a material would: Fabric, Leather, Stiff sheet or your own tension, compression and shear (a small window opens under the mouse; the pattern updates as you change the material, Enter to close).
  - Both color the pattern by stretch (blue: compressed, red: stretched; Viewport Shading, Solid, Color: Attribute) and keep the link with the surface.
  - **SquishBack** brings curves, texts and objects drawn on a pattern back onto the 3D surface.
  - **Flow Along Surface** wraps objects lying on a flat base (a Plane) onto a curved surface: select the objects and the base, click the target last, Enter.
  - A closed surface has to be opened first (cut it, or mark a seam).
- **Make 2D** works from the **current view, in perspective too**, keeps **silhouettes** apart, and can put the result on sublayers **Visible / Silhouette / Hidden** (#39).
- **Gizmo**: click an arrow, type a value, **Space** applies it like Enter (#31).
- **Gizmo**: **double-click** a move or scale arrow to **mirror** the selection across that axis, through the object's origin, like Mirror in 3ds Max (with the copy key: mirror a copy; in Edit Mode always a separate copy, never an extrusion). The object keeps its rotation: only the scale on that axis turns negative. Turn it on in the preferences (Gizmo: « Double-click an arrow: mirror »); the 3ds Max preset turns it on.
- Prompts: cleaner separators; key pairs like "Enter / Space" stay together.

## Bottom bars

- Sharper text and brighter labels, like Blender's own text.
- Smooth (anti-aliased) rounded shapes.
- Right size on **Retina** and scaled screens (they were about 20 % too big on a Mac).

## Fixes

- A copy (copy key while moving, Clone Options) of an object with a negative scale came out with every scale negative and turned by 180°.
- Command line: the suggestion list widens to show long command names in full, instead of overlapping them with their alias.
- **Tab** stops the command in progress and switches mode, as in Blender. A command started in Edit Mode that works in Object Mode (Extrude Surface...) no longer stays armed in Edit Mode (#21).
- **Esc** always leaves an armed tool, even with « Return to Select » off: a tool could restart its command again and again (Slice, for example).
- Blender could crash when quitting, on Windows mostly, if another add-on with its own tools was enabled (#51).

## Fixed issues

#9, #21, #29, #31, #39, #47, #48, #49, #51, #52.
