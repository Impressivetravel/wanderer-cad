# Wanderer CAD 2.96.133 — fixes

Small fixes, but important ones for drawing with SmartTrack and for switching back to Blender's tools.

- **SmartTrack on the same polyline** ([#58](https://github.com/Impressivetravel/wanderer-cad/issues/58)): the points already placed in the running command (all but the last) can be snapped to again (End), as the vertices of the segments already drawn in AutoCAD. Hover the first point of the polyline you are drawing to acquire it and get its tracking lines, and close cleanly on it. In 2.96.132 this only worked with another curve.
- **Where Polar or Ortho meets SmartTrack** ([#58](https://github.com/Impressivetravel/wanderer-cad/issues/58)): near the crossing of a SmartTrack line and the Polar (or Ortho) line from the last point, the cursor snaps exactly to the intersection, and both lines stay visible ("Y ∩ Polar 225°"). Before, the Polar line disappeared as soon as a SmartTrack line showed up.
- **W (Blender's tools) brings Blender's gizmos back**: in a view switched to Blender's tools, the Move / Rotate / Scale tool gizmo and the object gizmos (Viewport Gizmos > Object Gizmos) that Wanderer had hidden for its own Gizmo come back, in Object and Edit Mode, with the select tools too; the view behaves as if the add-on were not there. Back to Wanderer's tools, its Gizmo takes over again. Gizmos you turned off yourself stay off.
- **Toolbar icons** for Level Marker and Material Tag (they showed the box selection icon).

---

# Wanderer CAD 2.96.132 — what's new since 2.96.131

132 adds **Dynamic Input** next to the cursor, a family of **non-destructive deformations** (Bend, Twist, Taper, Stretch, Flow and Array Along Curve, Cage Edit), **parametric shapes** that keep their dimensions, **AutoCAD layer commands**, **material tags and level markers**, **dimensions exported as real DXF dimensions**, and **tooltips in all eleven languages**.

After updating, **restart Blender** (or disable and re-enable Wanderer): Blender can keep drawing the previous version until then.

## Dynamic Input

- Fields next to the cursor, as in AutoCAD: the prompt, then X / Y for the first point, then **distance and angle** for the next ones (Polyline, Move, Copy...). Tab moves to the next field, a comma after a number gives a relative point, Enter validates.
- The down arrow of the prompt opens the **options** of the running command.
- While tracking, the bubble shows **Extension / Polar / Ortho: distance < angle**.
- Turn it on in the **Gizmo menu**, with the `dynmode` command, or in the preferences. No default shortcut (F12 renders in Blender): assign one in Preferences > Shortcuts.
- **Dynamic Input size** (50 to 250 %) in the Gizmo section of the preferences.

## Non-destructive tools

- **Bend, Twist, Taper, Stretch** on the selected objects. With History the angle or factor stays editable in the modifier list.
- **Flow Along Curve** lays objects along a curve and bends them with it; **Array Along Curve** copies them along a curve, evenly spaced. Both follow the curve when you edit it.
- **Cage Edit**: a cage of control points around the objects; move the points to deform them.
- **Merge Points** and **Reduce Mesh** clean heavy or broken imports (always applied).

## Parametric shapes

- Rectangles, circles, arcs, regular polygons and ellipses drawn with Wanderer **keep their dimensions**: change width, height, radius or sides in **Properties > Shape** and the shape redraws.
- **Driving dimensions**: type a new value in a dimension placed on a parametric shape, and the shape changes to match.
- What depends on them follows: an extrusion with History, an Offset with History and the dimensions placed on their points. As with Rhino's History, the shape becomes a plain curve as soon as you edit it another way (Trim, Join, moved points).

## Properties and modifiers

- **Modifiers** section in Properties: the list of the active object's modifiers, with their main value, **Move up / down**, **Remove**, **Freeze** (apply) and **Freeze All**.
- **Extrusion height at the Gizmo**: drag the extrusion handle of an object extruded with History to change its height ("Height Z +0.300 m" while dragging). H toggles History in Offset / Extrude.
- **Cutters** of the editable booleans: show, hide or select them (`cutters`, `selcutters`).
- New **Styles** section in the Properties tab: dimension styles, hatch patterns and the blocks of the drawing (thumbnails or list), each one ready to pick.

## Layers, as in AutoCAD

- New commands: **LAYOFF**, **LAYON**, **LAYLCK**, **LAYULK**, **LAYMCUR**, **LAYCUR**, **LAYMCH**, **COPYTOLAYER**, **LAYMRG**, **LAYDEL** and **LAYNEW** (new layer). LAYOFF, LAYLCK, LAYULK and LAYCUR keep going until Enter or Esc; with objects already selected they act at once.
- They join HIDEOBJECTS, ISOLATEOBJECTS, UNISOLATEOBJECTS, LAYISO, LAYUNISO, LAYFRZ and LAYTHW.
- Reminder: a Wanderer layer **is** a Blender collection, so layers and the Outliner always show the same thing.

## Annotation

- **Material Tag** (`mtag`): a leader whose text is read from the material of the face it points at (its Spec / Code, or its name). Change the material and the tag follows.
- **Level Marker** (`level`): the level symbol of elevations and sections, with a free label and the height read in the model; in plan (D), the floor level symbol.
- **2D Look presets** for materials: cut pattern, surface pattern and fill color for the drawings.
- **Dimension styles** with the settings of a CAD dimension style dialog: lines, extension lines, arrowheads, text, fit, primary units, alternate units and tolerances. **Apply Style to Selection** gives selected dimensions the current style.

## DXF

- Dimensions are exported as **real DXF dimensions (DIMENSION) with their dimension style**, so they stay editable in AutoCAD; DXF import reads the dimension styles of the file.

## Copy and workflow

- **Repeat copies at the Gizmo**: right after a copy, type `*5` then Enter for 5 copies at the same spacing, or `/5` to divide the gap into 5. One Ctrl+Z undoes the series.
- **Your own workflow presets**: next to Rhino, AutoCAD, 3ds Max and Blender, the + button saves your settings as a preset. Right-click: rename, duplicate, update, delete. They survive restarts and reinstalls.

## Languages

- **Tooltips** (tools, commands, settings, tool instructions) now follow the add-on language in all eleven languages, like the tool names. Changing language does not need a restart.
- **Simplified Chinese**: every tool name and a large part of the tooltips come from the translation by **@wesd6r** ([#55](https://github.com/Impressivetravel/wanderer-cad/pull/55)), now switchable with the other languages. Thank you!

## Fixes and improvements

**Errors and crashes**
- Very zoomed-out perspective views no longer stop the drawing tools with "matrix does not have an inverse" ([#56](https://github.com/Impressivetravel/wanderer-cad/issues/56)).
- Closing or merging a viewport while a command runs (leaving the 4 views, for example) no longer risks a crash.
- Disabling the add-on from a script or while changing files no longer crashes Blender; timers left waiting are stopped, so the OSnap bar no longer comes back in the status bar after disabling, and group selection no longer runs endlessly.

**Drawing and editing**
- SmartTrack: only points you hover give tracking lines, as in Rhino and AutoCAD. Points already placed no longer pull the cursor onto every previous vertex; Ortho and Polar still work from the last point.
- Fillet / Chamfer on a polyline: corners are rounded in drawing order; a corner without enough room stays sharp instead of silently getting a smaller radius.
- Offset of a smooth curve stays a Bézier curve (not a dense polyline), fitted to the true curve within 0.002 % of its size.
- Explode on an object whose shape comes from modifiers (History, Array, Mirror, SubD) now warns you to freeze them first, instead of exploding the base mesh and losing what was shown.
- PushPull works on objects whose modifiers change the faces.
- Copying an object that is the source of a History link gives the copy its own identity, so renaming one no longer mixes them up.
- After an undo, the size shown in Properties for a parametric shape is right again.

**Surfaces**
- Flow Along Surface follows the U / V grid of the target, with **Swap directions**, **Flip length** and **Flip width** options: a flat strip goes from one end of a curved band to the other ([#52](https://github.com/Impressivetravel/wanderer-cad/issues/52)). With History, the objects follow the target when its shape changes.
- Unroll straightens a band made of rows and columns of quads into a rectangle with the same divisions, instead of refusing it.

**Dimensions and DXF**
- Dimensions placed before dimension styles existed receive the current style.
- Dimensions on a layout follow the units of their model (feet and inches included with "Scene default").
- DXF import reads the dimension units of the file (drawing units and DIMLFAC).

**Speed**
- Box selection in scenes of thousands of objects no longer rereads millions of points and edges each time.
- The Layers panel and the command bar redraw with much less work (the bar no longer rereads its pixels on every hover).
- Intersect, Section and Contour join thousands of segments at once on large models.

**Interface**
- Ctrl + Space (maximize the viewport) keeps the Wanderer toolbar and the open groups.
- The tooltips of the preferences follow the add-on language from the first start.
- Contour, Cage Edit, Reduce Mesh and Merge Points no longer create a History link that brought nothing.
