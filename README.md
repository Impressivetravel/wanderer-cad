# Wanderer CAD

Precision drawing and modeling tools for Blender, with a workflow that feels familiar if you come from other CAD software: a command line, object snaps, tracking, dimensions, hatches, blocks and layers.

> **Status: stable (2.96.133).** Free and open source (GPL-3.0-or-later). Feedback and bug reports are very welcome.
>
> **Now on [Blender Extensions](https://extensions.blender.org/add-ons/wanderer/):** install and update it from inside Blender.
>
> **New:** Wanderer CAD now has a [YouTube channel (@WandererCAD)](https://www.youtube.com/@WandererCAD), where the video tutorials will be published, and an [X account (@WandererCAD)](https://x.com/WandererCAD) for news.

[![Support Wanderer CAD on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/hostylmatic)

![Wanderer CAD: precision drawing and modeling, without leaving the Blender viewport](docs/images/slides/01-wanderer-cad.jpg)

## A quick tour

| | |
|---|---|
| ![A command line, like CAD software](docs/images/slides/02-command-line.jpg) | ![The Gizmo](docs/images/slides/03-gumball.jpg) |
| ![Object snaps and SmartTrack](docs/images/slides/04-snaps-smarttrack.jpg) | ![Control points you can see](docs/images/slides/05-curves.jpg) |
| ![Extrude, with History](docs/images/slides/06-extrude-history.jpg) | ![Dimensions](docs/images/slides/07-dimensions.jpg) |
| ![Layouts, from the model to a sheet](docs/images/slides/08-layouts.jpg) | ![Layers and selection filters](docs/images/slides/09-layers-filters.jpg) |
| ![Properties and layers](docs/images/slides/10-properties-layers.jpg) | ![Every tool, by family](docs/images/slides/11-tools-panel.jpg) |
| ![Your workflow in one click](docs/images/slides/12-presets-preferences.jpg) | ![Six themes](docs/images/slides/13-themes.jpg) |
| ![Help where you need it](docs/images/slides/14-tooltips-display-as.jpg) |  |

## Features

- **Command line** at the bottom of the viewport: type a command name or an alias, then Enter or Space. Typed values (lengths, angles, coordinates) work with most tools, and **Ctrl/Cmd + V pastes numbers or a whole list of coordinates** into the running command. You can add **your own aliases** (`aliasedit`, as in AutoCAD and Rhino), and the interface and its tooltips speak **eleven languages**, each with the command aliases that language uses in AutoCAD and Rhino. With **Quick Type** (the switch at the end of the line, or `Shift + Q`), any letter starts a command, and Space on an empty line repeats the last one.
- **Drawing**: polylines, control point curves, interpolated curves, rectangles, circles, ellipses, arcs, polygons, points, construction lines. `C` closes a curve, `F3` switches object snaps, **Enter repeats the last typed value**.
- **Curve editing**: join, explode, trim, split, divide, overkill, fillet, chamfer, extend, offset, rebuild, simplify, change degree, insert and remove control points, match and blend curves.
- **Curves from objects**: Intersect, Section, Contour, Duplicate Border, Duplicate Edge, Project.
- **Transform**: move, copy, rotate, scale (reference points, 1D, 2D, to size), mirror, rectangular and polar arrays, align, stretch, **Orient**. Move, rotate and scale also work on curve points in Edit Mode. After a Gizmo copy, type `*5` or `/5` for a series of copies.
- **Gizmo**: move, rotate and scale handles on the selection, plus an **extrusion sphere** and a **cut handle**: a closed flat curve cuts the solids on its way, or adds to them with Ctrl/Cmd.
- **Surfaces and solids**: planar, edge and network surfaces, patch, extrude (straight, along a curve, both sides, tapered, to a point), revolve, loft, sweep, **Pipe**, booleans (each result is checked: closed solid, coherent volume), **PushPull on flat and curved faces**, fillet and chamfer on edges and between surfaces, extend, split at isocurve, untrim, offset surface, **Extract Surface**, **Merge All Faces**, **Unroll Surface**, **Rebuild Surface**. Explode separates a solid into its smooth surfaces.
- **Non-destructive deformations**: Bend, Twist, Taper, Stretch, Flow and Array Along Curve, Cage Edit, with their values still editable in the modifier list (move up / down, remove, freeze). Merge Points and Reduce Mesh clean heavy imports.
- **Parametric shapes**: rectangles, circles, arcs, polygons and ellipses keep their dimensions; change them in Properties > Shape and what depends on them (extrusions, offsets, dimensions) follows.
- **History** (option `H`, off by default) keeps the result editable: Extrude, Revolve, Thicken, Pipe and the booleans create a Blender modifier instead of a fixed mesh, so the height, the angle, the thickness or the radius can still be changed in the Modifiers tab, and a boolean follows its operand when you move it.
- **SubD**: boxes, spheres, cylinders, cones, tori and planes, loft, sweep, revolve and MultiPipe over a quad control cage, with cage editing tools (crease, insert edge, bevel, inset, bridge...) and live symmetry.
- **Precision**: object snaps (End, Near, Point, Mid, Cen, Int, Perp, Tan, Quad, Knot, Vertex) from the status bar or the OSnap menu, **one-shot snaps** (hold Shift over the snap boxes and click the ones you want for the next point), **Grid Snap** (`F9`, 10 cm by default), Ortho, axis locks (`X` / `Y` / `Z`), smart tracking (X / Y / Z lines and **the extension of the segment that ends at a tracked point**), polar tracking. A snap budget keeps very large scenes responsive.
- **Dynamic Input** as in AutoCAD: distance, angle and coordinate fields next to the cursor, with the options of the running command (Gizmo menu or `dynmode`).
- **Annotation**: linear, continued / baseline, ordinate, radius, angle and arc length dimensions with **dimension styles** (lines, arrowheads, text, fit, units, alternate units, tolerances), center marks, text, **material tags** and **level markers** that read the model, area and length measurement, **Make 2D** drawings from a 3D model.
- **Layouts**: paper sheets (A5 to A0, Letter, ANSI, Arch, custom) with **viewports on the model at scale** (hidden lines removed or dashed), with grips and a double-click to work inside them as in AutoCAD, a title block, dimensions on the sheet that give the length of the model and follow their viewport, and vector **PDF / SVG / DXF** export.
- **DXF**: import a drawing with its layers, colors, blocks and text; export the model (lines, polylines, true arcs and circles, 3D faces, text, and dimensions as real DXF dimensions with their style) or the sheets. Read and written by the add-on itself, nothing to install. For a DWG, save it as DXF from your CAD program first.
- **Hatches**: 22 patterns with scale, rotation and spacing, hatch by picking a point, match, base point, boundary, explode.
- **Blocks**: make, insert, edit in place (every copy follows), explode, select copies.
- **Layers** built on Blender collections (a layer *is* a collection): colors, sublayers, visibility and lock, saved layer states, and the AutoCAD layer commands (LAYISO, LAYFRZ, LAYOFF, LAYLCK, LAYMCUR, LAYCUR, LAYMCH, COPYTOLAYER, LAYMRG, LAYDEL, LAYNEW...).
- **Selection**: select, box, circle, lasso, selection filters, and `Ctrl/Cmd + Shift` sub-object selection (vertex, edge, face, or an area of points) straight into Edit Mode.
- **Sidebar (N)**: a **Properties** tab (the selection's layer, color, material slots as in Blender, size, areas and volumes), **Layers** and an **Outliner**, and a **Wanderer** tab with every tool by family, the selection filters and the layouts.
- **Back to Blender**: the **W** at the top of the toolbar switches one viewport to Blender's own tools and shortcuts, and back.
- **Zoom** like in Rhino and AutoCAD: Zoom Window, Zoom Extents, Zoom Selected, Zoom Target. In 2D views the middle button pans.
- **Groups**, named view tabs and navigation presets.
- **Four views** as in Rhino (Top, Perspective, Front, Right), each with its own display, the toolbar full height at the left and one set of bars under them.
- **Lock** objects as in Rhino (Freeze in 3ds Max): still visible and snappable, no longer selectable; Unlock All and Unlock Selected from the right-click menu.
- **Mac**: `Cmd` acts as `Ctrl` in every gesture.
- **Look**: icon styles Wanderer Classic, Wanderer Blueprint and Wanderer Ochre. A **Presets** row sets the whole workflow to Rhino, AutoCAD, 3ds Max or Blender in one click, and the + button saves your own presets.

## Video tutorials

Twenty-two short videos (about 1.5 to 2 minutes each, with voice-over) take you through Wanderer CAD one topic at a time, from the command line to a printed sheet. Click a picture to watch it here.

The **[Wanderer CAD YouTube channel](https://www.youtube.com/@WandererCAD)** has just been created: these tutorials will be published there soon, with subtitles in 11 languages (English, French, German, Spanish, Italian, Portuguese, Russian, Turkish, Chinese, Japanese, Korean). New videos will be announced on [X](https://x.com/WandererCAD).

| | | |
|---|---|---|
| [![01. The command line](docs/images/tutorials/tutorial-01-command-line.jpg)](docs/videos/Wanderer_01_Command_Line.mp4)<br>**01. The command line**<br><sub>Space, names and aliases, suggestions, prompt, repeat, Quick Type, aliasedit</sub> | [![02. Getting started](docs/images/tutorials/tutorial-02-getting-started.jpg)](docs/videos/Wanderer_02_Getting_Started.mp4)<br>**02. Getting started**<br><sub>Workflow presets, language, icon colors, toolbar, sidebar, Return to Select</sub> | [![03. Precise input](docs/images/tutorials/tutorial-03-precise-input.jpg)](docs/videos/Wanderer_03_Precise_Input.mp4)<br>**03. Precise input**<br><sub>Typed lengths, Tab, coordinates (#, @, &lt;), last value, Ortho, Polar, Grid Snap</sub> |
| [![04. Object snaps & SmartTrack](docs/images/tutorials/tutorial-04-snaps-smarttrack.jpg)](docs/videos/Wanderer_04_Snaps_SmartTrack.mp4)<br>**04. Object snaps & SmartTrack**<br><sub>OSnap list, one-shot snap, S / X keys, SmartTrack guides, From (Shift+F)</sub> | [![05. CPlanes & views](docs/images/tutorials/tutorial-05-cplanes-views.jpg)](docs/videos/Wanderer_05_CPlanes_Views.mp4)<br>**05. CPlanes & views**<br><sub>View tabs, 2D views, CPlane commands, Auto CPlane, 4 Views, zoom (zw, z, zs, zt)</sub> | [![06. 2D drawing](docs/images/tutorials/tutorial-06-2d-drawing.jpg)](docs/videos/Wanderer_06_2D_Drawing.mp4)<br>**06. 2D drawing**<br><sub>Polyline, Circle, Arc, Polygon, Ellipse, curves, Pen, Sketch</sub> |
| [![07. Editing curves](docs/images/tutorials/tutorial-07-editing-curves.jpg)](docs/videos/Wanderer_07_Editing_Curves.mp4)<br>**07. Editing curves**<br><sub>Trim, Extend, Fillet / Chamfer Curve, Offset, Break, Stretch, Divide</sub> | [![08. Transform & Gizmo](docs/images/tutorials/tutorial-08-transform-gizmo.jpg)](docs/videos/Wanderer_08_Transform_Gizmo.mp4)<br>**08. Transform & Gizmo**<br><sub>Move, Copy, Rotate, Scale, Mirror, Arrays, Align, Gizmo handles and menu</sub> | [![09. Solids](docs/images/tutorials/tutorial-09-solids.jpg)](docs/videos/Wanderer_09_Solids.mp4)<br>**09. Solids**<br><sub>Box and primitives, Extrude with History, PushPull, Booleans, Fillet Edge, Shell</sub> |
| [![10. Surfaces](docs/images/tutorials/tutorial-10-surfaces.jpg)](docs/videos/Wanderer_10_Surfaces.mp4)<br>**10. Surfaces**<br><sub>Loft, Sweep, Revolve, Planar, Corner Points, Edge Surface, Blend Surface</sub> | [![11. SubD](docs/images/tutorials/tutorial-11-subd.jpg)](docs/videos/Wanderer_11_SubD.mp4)<br>**11. SubD**<br><sub>SubD primitives, To SubD, Crease, Insert Edge, Inset, Symmetry, MultiPipe</sub> | [![12. Dimensions & notes](docs/images/tutorials/tutorial-12-dimensions-notes.jpg)](docs/videos/Wanderer_12_Dimensions_Notes.mp4)<br>**12. Dimensions & notes**<br><sub>Linear, chain, radius, angular, ordinate, arc length, text, measure, styles</sub> |
| [![13. Hatches, blocks & groups](docs/images/tutorials/tutorial-13-hatches-blocks.jpg)](docs/videos/Wanderer_13_Hatches_Blocks.mp4)<br>**13. Hatches, blocks & groups**<br><sub>Hatch, Hatch Region, Edit Hatch, Blocks, Block Edit, Groups, linetypes</sub> | [![14. Layers & selection](docs/images/tutorials/tutorial-14-layers-selection.jpg)](docs/videos/Wanderer_14_Layers_Selection.mp4)<br>**14. Layers & selection**<br><sub>Layers panel, layer states, window / crossing, filters, Select Similar, Lock</sub> | [![15. Make 2D & sections](docs/images/tutorials/tutorial-15-make2d-sections.jpg)](docs/videos/Wanderer_15_Make2D_Sections.mp4)<br>**15. Make 2D & sections**<br><sub>Make 2D, Section, Contour, Intersect, Clipping Plane, Slice</sub> |
| [![16. From model to sheet](docs/images/tutorials/tutorial-16-model-to-sheet.jpg)](docs/videos/Wanderer_16_Model_To_Sheet.mp4)<br>**16. From model to sheet**<br><sub>The Wassily chair on an A3 sheet: viewports at scale, display, Detail View, title block, PDF</sub> | [![17. Working with AutoCAD files](docs/images/tutorials/tutorial-17-autocad-files.jpg)](docs/videos/Wanderer_17_AutoCAD_Files.mp4)<br>**17. Working with AutoCAD files**<br><sub>Import DXF, Overkill, Export DXF, acad.pgp aliases, AutoCAD preset, languages</sub> | [![18. Curve control points](docs/images/tutorials/tutorial-18-curve-control-points.jpg)](docs/videos/Wanderer_18_Curve_Control_Points.mp4)<br>**18. Curve control points**<br><sub>Control points, Insert / Remove, Rebuild, Change Degree, Blend / Match, Pipe</sub> |
| [![19. Surface editing](docs/images/tutorials/tutorial-19-surface-editing.jpg)](docs/videos/Wanderer_19_Surface_Editing.mp4)<br>**19. Surface editing**<br><sub>Fillet Surface, Extend, Offset, Split, Untrim, Extract, Unroll, Intersect</sub> | [![20. Lights, cameras & walk](docs/images/tutorials/tutorial-20-lights-cameras.jpg)](docs/videos/Wanderer_20_Lights_Cameras.mp4)<br>**20. Lights, cameras & walk**<br><sub>Point / Spot / Sun / Area lights, cameras, Camera View, Walk, display modes</sub> | [![21. Navigation & properties](docs/images/tutorials/tutorial-21-navigation-properties.jpg)](docs/videos/Wanderer_21_Navigation_Properties.mp4)<br>**21. Navigation & properties**<br><sub>Navigation styles, side views, zoom tools, Properties tab, Display As, Isolate, overlays</sub> |
| [![22. Move, Copy, Rotate & Mirror](docs/images/tutorials/tutorial-22-move-copy-rotate-mirror.jpg)](docs/videos/Wanderer_22_Move_Copy_Rotate_Mirror.mp4)<br>**22. Move, Copy, Rotate & Mirror**<br><sub>Step by step: base points, typed distances, axis locks, copies, reference rotation, mirror in 2D and 3D</sub> |  |  |

*The tutorials are reconstructions built from the add-on itself and checked against captures of the real interface; they are not screen recordings. What you see on screen is what the add-on does.*

## Layouts: from the model to a sheet

A layout is a tab next to the view tabs. It is a paper sheet in millimetres: viewports show the model in a view and at a scale, dimensions placed on a viewport give the real length of the model, and the sheet is exported as a vector PDF at the exact paper size.

![A layout with four viewports at scale and a title block](docs/images/layout-01-sheet.jpg)

*`layout` creates the sheet (paper size, orientation, title block and viewports), `mv` draws another viewport, `detailview` adds an enlarged view of a part, and `dim` snaps to the linework of a viewport to give the real length of the model. Changing the scale of a viewport or panning it takes its dimensions along.*

![The title block, filled from Page Setup](docs/images/layout-02-title-block.jpg)

*`pagesetup` fills the title block (project, title, date...); fields like Scale stay automatic. `pdf` then writes the sheet as a vector PDF at the exact paper size, with hidden edges dashed.*

## The interface

Layers are Blender collections, with a color, visibility, lock and saved states. Selection filters decide what a click can pick. Everything else lives in the add-on preferences: language, icon style, Gizmo behaviour, snap budget, curve quality.

| | |
|---|---|
| ![Layers panel](docs/images/ui-layers.jpg) | ![Selection filters panel](docs/images/ui-selection-filters.jpg) |
| **Layers.** Blender collections shown like layers, each with its color; sublayers, layer states, a search field, and per-layer visibility, lock, viewport and render switches. | **Selection filters.** What a click is allowed to pick. Shift on the bottom button turns everything off, a click on one line keeps only that type. |

The mouse navigation of the viewport can follow the program you come from — Blender, Rhino, SolidWorks, AutoCAD / Revit / Inventor / Fusion, Maya / Cinema 4D / Houdini, 3DS Max — or any combination of buttons you set yourself.

![Navigation style](docs/images/ui-navigation-style.jpg)

Everything else is in the add-on preferences, in nine sections: Presets, Appearance, Navigation and mouse, Command line and aliases, Drawing, Gizmo, Toolbar, Performance and Shortcuts.

![Add-on preferences](docs/images/wassily-preferences.jpg)

*The Presets row sets the workflow (Rhino, AutoCAD, 3ds Max, Blender) in one click. Every option a preset sets stays editable in the sections underneath.*

The right-click menu gained a **Display As** submenu (Bounds, Wire, Solid, Textured) for the selected objects, with a dot on the current choice.

![Display As in the object context menu](docs/images/wassily-display-as.jpg)

## Installation

Requires **Blender 4.2 or newer**. Developed and tested on Blender 5.1 and 5.2.

**From Blender (recommended).** Wanderer CAD is on [Blender Extensions](https://extensions.blender.org/add-ons/wanderer/).

1. In Blender: *Edit > Preferences > Get Extensions*. If asked, allow online access.
2. Search for **Wanderer CAD** and click **Install**.
3. Updates then appear in the same place: click **Update** when a new version is out.

You can also click **Get Add-on** on the [Wanderer CAD page](https://extensions.blender.org/add-ons/wanderer/) and drag the button into Blender.

**From the zip.** For a version not yet on Blender Extensions, or a computer without internet access:

1. Download the latest `wanderer-x.y.z.zip` from the [Releases](../../releases) page.
2. In Blender: *Edit > Preferences > Get Extensions*, open the drop-down menu at the top right and choose **Install from Disk...**, then select the zip.
3. Enable **Wanderer CAD**.

If you installed an older version from a zip, remove it first and restart Blender before installing from Blender Extensions, so that only one copy is enabled.

**Themes (optional).** Six Wanderer themes, each on Blender Extensions: [Blueprint](https://extensions.blender.org/themes/wanderer-theme-blueprint/), [Carbon](https://extensions.blender.org/themes/wanderer-theme-carbon/) and [Midnight](https://extensions.blender.org/themes/wanderer-theme-midnight/) (dark), [Graphite](https://extensions.blender.org/themes/wanderer-theme-graphite/), [Vellum](https://extensions.blender.org/themes/wanderer-theme-vellum/) and [Ivory](https://extensions.blender.org/themes/wanderer-theme-ivory/) (light). All of them are on [my author page](https://extensions.blender.org/author/97222/).

- **From Blender:** *Edit > Preferences > Get Extensions*, search for **Wanderer**, and click **Install** on the themes you want. Then choose one in *Preferences > Themes*.
- **From the zip:** the six themes also come in one file, `wanderer_themes-x.y.z.zip`, next to the add-on on each release. Install it with *Install from Disk...* (or drag it into Blender).

## What changed

See [CHANGELOG.md](CHANGELOG.md).

## Source layout

The add-on is a package of 72 modules in `wanderer_cad/` (one per family of tools: `tools_draw`, `transform`, `booleans`, `gumball`, `pushpull`, `rhino_commands`, `layers`, `layout`...). `__init__.py` only loads them.

## Build the zip yourself

```
python scripts/build_zip.py
```

The zip is written to `dist/`.

## Feedback

Please open an [issue](../../issues) with your Blender version, what you did and what you expected. Screenshots help.

For news and new tutorials, follow [@WandererCAD on YouTube](https://www.youtube.com/@WandererCAD) and [on X](https://x.com/WandererCAD).

## Support the project

I'm a designer, not a developer. I first made Wanderer CAD for myself: I was modeling in Rhino and then moving to Blender, and each time I had to switch the way I work. I wanted the same shortcuts and the same tools on both sides. It isn't meant to replace a CAD program, but to bring more precise tools to a Blender workflow, so that people coming from Rhino or AutoCAD can keep their habits: same commands, same shortcuts.

It became a project close to my heart. I share it so that as many people as possible can benefit from it, hoping it answers your needs as well as it answers mine.

Wanderer CAD has now been downloaded more than 2,000 times, and that is a real pleasure to see. Thank you for joining the Wanderers!

Thanks to **[@wesd6r](https://github.com/wesd6r)** for the Simplified Chinese translation ([#55](https://github.com/Impressivetravel/wanderer-cad/pull/55)).

If you would like to support me, you can leave a small tip on [Ko-fi](https://ko-fi.com/hostylmatic). Every contribution helps keep the project going.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
