# Works, drafts and the mod library

[Documentation](../README.md) · [Русская версия](../ru/works-and-mods.md)

The app keeps your edits between sessions in two ways: silent drafts and saved works. This page explains how they differ, how undo works, how to open someone else's VPK mod and build on top of it, and how to merge several mods into one file.

## Drafts

While **Settings → Keep a draft of edits** is on (it is by default), every edit of an item is written to disk right away: images on cards, parts, material maps, per-texture settings, a custom model and its fit, the QC, team mode, festive lights, War Paint layouts. You never have to remember to save, and a crash or a power cut doesn't lose your work.

A draft belongs to the item, and it's not a mod or a work yet. When you open the same item from the catalog later, it opens with its game look, and the **Restore edits** button under the album offers the draft back.

If you open an item from the catalog and start editing without pressing **Restore edits**, the earlier draft isn't lost: the app sets it aside and says so at the bottom. The **Restore edits** button stays under the album and swaps the two: the earlier edits come back on screen, and the new ones are set aside. Press it again to swap them back.

> [!NOTE]
> A draft has one set of edits set aside: if you start from a clean item a third time, the very first ones are replaced. A saved work keeps all of them, and each press of **Restore edits** shows the next set in turn.

**Discard edits** throws away the current edits, the draft on disk and the edits set aside, and returns the item to its game look.

Drafts take disk space, mostly for copies of your images. **Settings → Delete drafts…** lists them with their sizes. Everything is ticked by default; untick what you want to keep and press **Delete**. Saved works aren't in that list and aren't affected.

With **Keep a draft of edits** turned off, the app writes nothing on its own. Only **Save work** stores the item then.

## Saved works

**Save work** under the album turns the item's edits into a work. Works are what you come back to: they're listed in the catalog, in the **Custom Mod** category, with their names and when they were saved ("today", "yesterday", "3 days ago"). A work's cover is a shot of the model with your edits. It's taken when you save the work and refreshed every time you open it.

Clicking a work opens the item together with all its edits. A cosmetic opens on the style where you left it, with the edits of its other styles in place. A work made on top of a VPK mod reopens the mod first and then puts your edits back.

Once the item is saved as a work, further edits keep being written into it, and the button under the album turns into **Delete work**. That button deletes the work and returns the item to its game look.

### What a work contains

| Part of the item | In the work |
|---|---|
| Images on cards, for every team, style and variant | yes |
| Painting by parts: colors, images and their placement, cuts, outlines | yes |
| Material maps and per-texture settings | yes |
| Custom model, its fit and its QC edit | yes |
| Team mode (**Make team-colored**), festive lights, War Paint layouts | yes |
| VMT edits | no: they belong to the material name, see [Materials and effects](materials.md#good-to-know) |
| Build settings: resolution, format, file name | no: they're the same for all items |

## Undo and redo

Every item has one history of edits: <kbd>Ctrl</kbd>+<kbd>Z</kbd> undoes the last one, <kbd>Ctrl</kbd>+<kbd>Y</kbd> (or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd>) redoes it. The history covers images, parts, a custom model and the rest of the item's work. It starts over when you open another item.

The particle editor keeps a separate history of its own, with the same keys and the **Undo** and **Redo** buttons under the preview.

## The mod library

The **Custom Mod** category also holds VPK mods you've opened: your older builds or someone else's mods.

**Add a mod…** picks a `.vpk` or a `.zip` from disk. You can also drag files onto the library: a single file opens right away, several just go into the library. The **or a folder as in tf/custom…** link on the same card picks a mod folder. An archive or a folder is packed into a VPK: ready VPKs inside an archive are taken as they are, a multi-part one (`_dir.vpk` with `_000.vpk`) is rebuilt as one file, and every folder with `materials`, `models` or `sound` becomes a mod of its own. If there are several mods inside, all of them go to the library and the app asks which one to open now. The app copies it into its library and opens it: the mod's model and textures replace what was on screen, and the title shows the mod's name. From there you can work with it like with any item: repaint its textures, cut it into parts, apply a War Paint. **Build VPK** makes a new mod based on the opened one, with your changes on top.

If the mod has several models, the app asks which one to show. The mod is built in full whatever you pick. A mod without a model of its own opens too: for a repaint of a body, hands, a projectile or a medkit the app shows the game model it found by the texture paths, a skybox mod shows as a cubemap of its own textures (a replacement in the album shows on the sky right away), and for a spray the view stays empty and you edit the textures in the album. Your last choice of model is marked again the next time you open the mod.

The library keeps a copy, so the mod stays available even if you delete or move the original file. Under the mod's name is the item it replaces, and the file size shows in the tooltip. The cover is that item's backpack icon, and once you've opened the mod, a shot of its model. The **×** on a card removes the copy from the library together with your edits of that mod; if they are saved as a work, the app warns you first. The file you originally opened stays where it was.

A few things work differently for opened mods. The VMT editor can't edit a mod's materials. The first-person view and War Paints rely on knowing which weapon the mod replaces: the app recognizes it after showing the mod, and until then they aren't available. When the mod brings a model of its own, War Paints work in universal mode only.

## Merging several mods into one

**Tools → Merge several VPKs into one** combines mods from the export folder into a single file. It's handy for sharing a set of skins, or for keeping `tf/custom` tidy.

It all happens in one window:

1. Mark at least two mods. Under each name you see what is inside, and the size is on the right.
2. If the mods change the same thing, the window shows it right under the list: which item, which mods and whose version stays. This works for mods without models too, such as two repaints of one Scattergun. A file can have only one version in a VPK, and the mod higher in the list wins. Change the order with the arrows on the right.
3. Enter a name for the result (`merged_mod.vpk` by default) and press **Merge**.

The merged mod appears in the export folder.

## See also

- [Settings and data folders](settings.md): where drafts, works and the library are stored.
- [Installing mods and troubleshooting](troubleshooting.md): checking a mod with Diagnostics.
