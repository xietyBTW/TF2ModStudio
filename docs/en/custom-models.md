# Custom models

[Documentation](../README.md) · [Русская версия](../ru/custom-models.md)

A reskin changes the texture. A custom model changes the shape: your geometry takes the place of the game's model, keeps the item's slot and file paths, and gets compiled into a real TF2 model. The app takes care of the compiling, so you don't need to write a QC or run `studiomdl` yourself.

The app accepts two kinds of model files:

- **SMD**, exported from Blender (with the Source Tools add-on) or another 3D editor. This is the format TF2 models are built from, and it gives you full control over bones and materials.
- **OBJ, GLB or glTF**, the formats you usually get from model sites. The app reads them itself and turns them into an SMD, so you don't need a 3D editor at all.

## How it works

1. The app decompiles the original item with Crowbar to get its QC and its reference mesh.
2. Your geometry replaces the reference mesh.
3. The QC is adjusted to your model, and `studiomdl.exe` from your TF2 installation compiles it into an MDL.
4. The model, the textures and the materials are packed into the VPK.

The decompiled original is kept in a cache, so the next builds of the same item are faster. When the game updates its model archives, the cache entry is rebuilt by itself.

## Loading a model

1. Pick the item you want to replace. Your model takes over its slot and its paths, so in game it appears wherever this item would.
2. Press **Replace model** under the 3D view.
3. In the file dialog, select the model **together with** the files it needs: the `.mtl` of an OBJ, the `.bin` of a glTF, the texture images. Hold <kbd>Ctrl</kbd> to select several files. They are stored side by side, so the references inside the model resolve.
4. The app asks **How to use the model?** and lists the materials it found in the file. The answer decides everything after this point, see the next section.

When the weapon has festive lights, the app first asks **What to replace?**: **The weapon itself** or one of its lights. See [Festive weapons](#festive-weapons-and-their-lights).

The status line reports what the app did on its own, for example how many textures it found in the file or how much it had to simplify the mesh.

## Two ways to use a model

| Choice | What happens | When to use |
|---|---|---|
| **With its own materials and bones** | Every material of your model gets its own texture card. Bones named like the game's bones keep moving in the weapon's animations, and bones of your own stay in the model after the build. The card of a material named like the game's shows the game texture until you put your own. The QC can be edited. | Models made for this item: rigged to its skeleton, with your own material setup. |
| **Shape only - item materials** | All materials of your model collapse into the weapon's own material: one texture for everything, and the game's texture cards. The whole model is bound to a single bone. On a weapon the model takes the place of the game model's main part: the state switch, the projectile in the weapon and first person work as with the game model, and the build asks nothing. | Downloaded models and quick swaps, when you only need the shape. |

The price of **Shape only** is that the model moves as one solid piece. A magazine that used to drop out during the reload animation now stays fused to the gun, because it no longer has a bone of its own. If parts need to keep moving, rig your model to the weapon's skeleton and load it **With its own materials and bones**.

## Fitting the model

Downloaded models rarely come at the right size and angle. Once a custom model is on screen, the **Fit the model** icon appears in the view. It turns on fitting mode:

- A translucent **ghost of the original item** appears as a reference.
- A toolbar on the right edge of the view offers **Move**, **Rotate** and **Scale**, plus **Reset fitting** and **Done**.
- A small panel shows the same values as numbers.
- **Fit automatically** on the same toolbar puts the model in place of the original by size, rotation and position. Adjust it by hand from there.

The controls follow Blender:

| Keys | What they do |
|---|---|
| <kbd>G</kbd>, <kbd>R</kbd>, <kbd>S</kbd> | Start moving, rotating or scaling. The model follows the mouse with no button held. |
| <kbd>X</kbd>, <kbd>Y</kbd>, <kbd>Z</kbd> | Lock the operation to an axis. Press the same key again to unlock. |
| Left click | Confirm the operation. |
| <kbd>Esc</kbd> or right click | Cancel the operation. |
| <kbd>Esc</kbd> with no operation running, or <kbd>Enter</kbd> | Finish fitting. |

You can also drag the gizmo in the view; the toolbar icons switch its tool. The numeric panel is there for exact values:

| Field | Meaning |
|---|---|
| **Scale** | One factor for all three axes. |
| **Rotation, °** | Degrees around X, Y (up) and Z (along the barrel), in the weapon's axes. |
| **Offset** | Game units along the same axes. |

The fit is baked into the vertices of the SMD instead of being written into the QC as `$scale`. A `$scale` would stretch the skeleton and the attachment points too (muzzle flash, shell ejection, the spot where an unusual effect hangs), and the weapon would drift out of the hands. The app rebuilds the SMD shortly after you stop changing the fit. The **First person** view and the build both use the fitted model. For an SMD of your own, bones and weights stay as they were; only the vertices move.

## Game limits

The engine has hard limits per model (from `studio.h` in the Source SDK):

| Limit | Value | What the app does |
|---|---|---|
| Triangles | 65,536 | Simplifies the mesh automatically. |
| Vertices | 65,536, counted after splitting along UV seams and hard edges | Simplifies the mesh automatically. |
| Materials | 32 | Can't be fixed automatically. Merge materials in a 3D editor. |

Automatic simplification uses meshoptimizer and keeps the UV layout. It brings the model down to about 60,000 triangles, recalculates the normals and keeps edges sharper than 60 degrees hard. A sculpt with a million triangles takes a few seconds, and the status line reports the result as `simplified: N → M triangles`.

## Bones and animation

- **OBJ** has no bones. The model is one rigid piece, and moving parts such as a magazine or a bolt won't animate.
- **GLB and glTF** can carry a skin from Blender. Name the bones the way the game does (`weapon_bone`, `weapon_bone_1` and so on; look at the original's QC via **Tools → Extract model (SMD)**), model the weapon in the original's pose, and load it **With its own materials and bones**. Bones are matched by name, and part animations work. Bones the game doesn't have (for a `$jigglebone`, for example) stay in the model: the build adds them to the skeleton after the game's bones and describes them in the QC, otherwise the compiler would fold them into their parent. A bone of your own with no parent is attached to the grip bone, so the model stays in the hand.
- Bones with names the game doesn't know are attached to the grip bone.
- A mesh without a skin that is parented to a bone in Blender follows that bone as a whole.

## Textures from the file

The base color of the model lands in the album by itself: `map_Kd` from an OBJ's MTL file, or `baseColorTexture` from a glTF. With **With its own materials and bones** each material gets its own texture; with **Shape only** the texture goes onto the main material. Other PBR maps (metallic, roughness, normal) mean nothing to TF2's shaders and are ignored.

A model without a UV layout can't carry a texture. Unwrap it in a 3D editor first.

## Styles and Australium

In the **Shape only** mode the model wears the weapon's materials, so styles and the **Australium** switch work as on the game model.

In the **With its own materials and bones** mode your model's materials have no game counterparts for styles or gold, so the build assembles the model's skin table itself. Pick a style in the style bar, for example Bloody on the Flying Guillotine. If the weapon has an Australium version, it shows up in that bar too. Then press **+**, choose a material that should look different in this style, and put your own image on its card. Materials you don't add keep the base texture in every skin, which is how the game works. The skin number is the game's own, so the gold turns on wherever the regular Australium would.

## A separate look for BLU

With **Shape only** the weapon's own teams work: if it has **RED** and **BLU** in the game, your model has them too.

With **With its own materials and bones** your model starts out the same for both teams. Press **Make team-colored** under the model, switch to **BLU** and drop the images for the blue team onto the cards. A material without its own blue image looks the same as on RED, and for a material named like the game's you can pick **Game** or **Same as RED**. A style's image stays the same for both teams. **Remove team colors** brings back one look for everyone.

The button isn't there for weapons where the game uses the blue team's place for a style: on the Hot Hand, for example, that place holds its levels.

## Editing the QC

**Edit QC** appears for models loaded **With its own materials and bones**. It opens the compile script the app prepared for your model: the game's QC adapted to your mesh. You can change it, for example add a `$bodygroup`, adjust an attachment or a material folder.

The title of the window says whether you're looking at the **auto QC** or at your **custom edit**. <kbd>Ctrl</kbd>+<kbd>S</kbd> saves, **Back to auto QC** throws your edit away. The app keeps the `$texturegroup` line in sync with the model's styles itself, and your other edits stay as they are. The QC edit is part of the item's work and can be undone like any other edit.

For **Shape only** models the QC isn't editable: the build assembles it from the game's QC every time.

## Model states

Some weapons switch geometry by themselves in game: the bottle breaks, the Caber loses its head after the explosion, the Dalokohs Bar gets bitten. These are separate parts of the model, and the **Model state** switch under the 3D view shows each of them, in the item view and in first person.

On the game model of a weapon every state can get a model of its own. **Replace model** asks what to replace: pick **State: …** with the state you want. The custom model sits on the bones of the game state and shows up in the view right away, and the state's button gets a dot. **Remove custom model** brings back the game one.

- An **SMD** stays where you placed it against the game model and is drawn with the weapon's texture through your UV layout.
- An **OBJ or GLB** is fitted into the size of the game state. Each such state gets a material of its own: a **State: …** card appears in the album with the picture from the file, and the mod gets this material with its own VMT and texture. States you didn't give a model keep the game texture. This way the whole and the bitten bar can have different pictures. The album shows only the cards of what is in the view right now.

**Fit the model** works for a state's custom model too. When the view shows only that state, as with the Dalokohs Bar, fitting is the same as for a whole-weapon model: the ghost of the game state, the gizmo, the keys and auto fit. When other parts of the weapon are visible next to it, fitting goes by numbers: relative to where the model landed on load, around its centre. The item view adapts the camera to the model, so the size is easier to judge in first person, where the weapon is in the hand at its real scale. **Reset fitting** puts the model back where it landed on load.

Painting by parts is laid out on the main state. Replacing that state resets the parts and the paint on them, the same as replacing the whole weapon. Custom models and materials of the other states stay.

A **Shape only** model takes the place of the main part, so on a weapon with states it replaces the main state (the whole bar), and the switch stays.

When your model replaced the whole weapon **With its own materials and bones**, there is no state switch, and the build asks what to use for each state you didn't give a model beforehand:

- **Keep the game one** leaves the state as it is in the game.
- **Choose an SMD file…** uses your own geometry for it, with bones and materials taken from the game's part.

Closing this question keeps the game's part and the build goes on.

## Projectile in the weapon

Some weapon models carry the projectile that gets loaded during the reload: the Loch-n-Load's grenade, the Flare Gun's flare. The game shows it only in first person, in the hand during the reload. The app shows it in the item view right away, so you can see it and edit it. The **Projectile in the weapon** row under the 3D view hides it (**hidden** / **shown**), but that only changes the preview.

- **Paint it.** On the Loch-n-Load the projectile is drawn on the weapon's texture, so the image on the weapon's card paints it too. The Flare Gun and the bow have a separate card for the projectile. In [painting by parts](model-parts.md) the projectile comes as separate parts after the parts of the weapon itself, and you can give them [their own material](model-parts.md#own-material-for-a-part).
- **Replace it.** **Replace model** asks what to replace: pick **Projectile in the weapon**. The custom model sits on the bone of the game's projectile, so the hand moves it during the reload as usual. An SMD stays where you placed it in your editor against the game model and is drawn with the game projectile's texture through your UV layout. An OBJ or GLB is fitted into the size of the game's projectile and gets a material of its own: its card appears in the album with the picture from the file, or plain grey if the file has none. This way paint on the projectile doesn't land on the weapon, and its texture doesn't break other models that share the game projectile's texture. The VMT of this material comes from the game's projectile, minus the maps laid out for its UV layout, such as the normal map. After the replacement the row is called **Custom projectile in the weapon**.
- **Restore it.** **Remove custom model** brings back the game's projectile. If something else is replaced too, the app asks which one to restore.

When the projectile's model changes, its paint by parts and the materials of its parts are reset: they were tied to the triangles of the previous model. Paint and part materials of the weapon itself stay. <kbd>Ctrl</kbd>+<kbd>Z</kbd> brings everything back along with the previous model.

This works on the game model of the weapon only. When the weapon itself is replaced with your model **With its own materials and bones**, the build asks about the projectile separately, like about the other [model states](#model-states). The projectile in flight, the one everyone sees, is a different model: it's in the **Projectiles** category (see [Special items](special-items.md#projectiles-health-and-ammo-taunt-props)).

## Festive weapons and their lights

Many weapons get festive lights in game: the festive version of the weapon or the Festivizer hangs a garland on top of the regular model. The **Version** row under the 3D view shows them: **Regular**, **Festive**, **Festivized**.

The lights are a separate model, and you can work on them separately:

- **Repaint them**: switch the version on and drop an image on the lights' card.
- **Replace them**: **Replace model** asks whether to replace **The weapon itself** or the lights. A custom garland keeps the bones of the stock one, so the game can hang it the usual way, and uses its own materials.
- **Fit them to your model**: with a custom weapon model, the lights still hang where they would on the stock weapon, and the row says so. **Fit the lights** opens the same fitting tools as for the model, plus **Bend**: drag the wire and the bulbs with the mouse, and change the grab radius with the wheel or the **Radius** field. **Straighten** removes all bends.
- **Wrap the model**: the lights seat themselves on your model the way they sat on the stock one. The wire and the bulbs keep the same height above the surface, and on a model larger or smaller than the stock one the garland stretches or shrinks with it while the bulbs keep their size. If you have already fitted the lights, their placement stays and the wrap starts from there. Paint and parts of the lights stay in place. You can still adjust them with **Bend** on top, and Ctrl+Z undoes the wrap. Wrapping removes earlier bends. Pieces that hung on a part your model doesn't have stay where they were.

Edits of the lights go into the mod as a separate model and don't affect other weapons. A dot next to the version name means its lights were changed.

### Make a weapon festive

Normally the game shows the lights only on the festive version of a weapon or with a Festivizer. **Make festive** under the 3D view builds the lights into the weapon model itself, so in game they hang on the regular weapon for anyone who installs the mod. If the weapon has two kinds of lights, the app asks which one to build in.

Only one set of lights can be built in, so instead of the version choice the row says which one it is. You can repaint, replace and fit them the same way as usual. The mod also empties the weapon's own lights, so the owner of a festive version doesn't see them twice. **Remove the lights** puts everything back.

## Removing a custom model

**Remove custom model** brings back the game model. If you replaced more than one model (the weapon, its lights, the projectile in the weapon), the app asks which one to restore. **Discard edits** under the album removes the custom model too, together with all other edits of the item.

## Troubleshooting

| Problem | What to check |
|---|---|
| The build fails at compiling | `studiomdl` rejected the model: often a broken bone hierarchy, a missing material or a flex it can't read. The error window shows its message under **Technical details**, and the log has the full output. |
| `studiomdl.exe` not found | The game folder in the settings is wrong or the game isn't fully installed. The file must exist at `<TF2>\bin\studiomdl.exe`. |
| The model is invisible or huge in game | Fit it with **Fit the model**, comparing with the ghost of the original. |
| Parts that should move are frozen | The model was loaded as **Shape only**, or its bones aren't named like the game's. |
| Purple and black checkerboard in game | A material of the model has no texture in the mod. Check that every card has an image: the build names the materials without one in its warnings, click the result to see them in the log. |
| The model became too simple | It was over the triangle or vertex limit and got simplified. Reduce it yourself in a 3D editor to keep control over the result. |
| FBX doesn't load | FBX isn't supported. Export to GLB or OBJ. |
| A glTF doesn't load | Its `.bin` file must be selected together with it. Saving the model as GLB (a single file) avoids the problem. |

## See also

- [War Paint](war-paint.md): War Paints on a custom model work in universal mode.
- [Painting by parts](model-parts.md): parts are rebuilt for your model's geometry, and they can get [a material of their own](model-parts.md#own-material-for-a-part) as on a game model.
- [Your first skin](reskin.md): textures, teams and building.
