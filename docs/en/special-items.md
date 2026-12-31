# Characters, effects and skyboxes

[Documentation](../README.md) · [Русская версия](../ru/special-items.md)

Most of the **Weapons** section works like the [first skin guide](reskin.md) describes. This page covers the categories that behave differently: class bodies and hands, the **Special** category, projectiles, pickups and taunt props, and skyboxes. All of them are in the **Category** list of the catalog.

## Characters

The **Character** category lists what each class is made of. Filter by **Class** to see one class at a time.

### Player Skin

**Player Skin** is the class's body: head, clothes, gear. A body is built from a couple dozen materials, so the album is long, and the cards also show the RED and BLU versions through the team buttons. Painting by parts works on bodies too, and it's often the easiest way to recolor one element of the outfit.

A body can't be replaced with your own model. Class models have a complex skeleton, facial flexes, bodygroups and LODs, and swapping the geometry alone would almost always break something, so **Replace model** isn't offered here.

**Tools → Export original texture** asks which of the body's textures you want before saving them.

### Hands

**Hands** are the first-person arms of the class, the ones that hold every weapon. The Engineer has two: the regular **Hands** and the MvM **Robot Hand (MvM)**.

**Team colors.** The RED and BLU buttons appear only for hands that really differ between teams, usually by the sleeve. The Scout, Spy and Heavy have neutral hands, so the switch appears for them only with [clothes](#clothes-on-hands) that differ between teams.

### Clothes on hands

In the game a character's jackets, gloves and bracers are visible only from the outside: in first person the hands are always stock. The app can put such a cosmetic on the hands themselves, so you see your own sleeves while playing.

1. Open the hands of a class and press **Clothes** under the view.
2. Pick an item. The list has only what covers the hands of this class. The first time it takes a few seconds to collect.
3. If the item has styles, choose one. If it can be painted, the game's 29 paints appear under the list.
4. Check the **First person** scene: the hands hold a stock weapon, and the slot is changed in the animation row.
5. Build the mod as usual.

You can wear several items at once, for example a jacket and gloves. The eye in a row hides the item without taking it off: it won't go into the mod. <kbd>Ctrl</kbd>+<kbd>Z</kbd> undoes both the item and the paint.

A worn item gets a card next to the cards of the hands, labeled with the item's name, and an item with several materials gets several cards. They work like any other card: your own picture, [material maps](materials.md), VMT and [Split into parts](model-parts.md). Your picture replaces the item's texture completely, so the paint is not visible under it. Taking the item off drops its edits too, and <kbd>Ctrl</kbd>+<kbd>Z</kbd> brings everything back.

There is a shorter way from the hats page: an item that covers the hands has the **On hands in first person** button.

Good to know:

- **The clothes are always on.** The mod replaces the hands model, so the sleeves stay when you take the cosmetic off in the game, and with every weapon.
- **Only you see them.** Other players see your character as usual.
- **Paint cans from the game don't affect them.** The color is chosen in the app.
- **On servers** the same rules apply as for any model replacement. See [where mods work](troubleshooting.md#casual-servers-and-sv_pure).
- A part of an item can't get its own material. For parts of the hands themselves it works under the clothes too.

### Bare arms

The same **Clothes** panel has two buttons above the list of items. **No sleeves** takes off the stock sleeve, **No gloves** takes off the gloves or the bandages. Under them are plain arms up to the shoulder, with skin in the tone of the class.

| Class | No sleeves | No gloves |
| --- | --- | --- |
| Scout, Heavy | no, the sleeves are short already | yes |
| Soldier, Demoman | yes | no, the hands are bare already |
| Pyro, Engineer, Medic, Sniper, Spy | yes | yes |

The buttons work separately and together, and any cosmetic from the list can be worn on top. <kbd>Ctrl</kbd>+<kbd>Z</kbd> brings everything back.

- **Skin of the arms** is a separate card: the left arm is on its left side, the right arm on its right side, hands on top and the arms themselves below. No two places share the same spot on the card.
- **Tattoos and layers.** The skin menu with three sections slides out on the right of the frame together with the panel, see below. You can draw on any skin that shows. Only the Pyro, the Medic and the Spy have to be undressed for it: the other classes have bare skin as they are. The arrow at the top folds the menu when it is in the way.
- **Clothes over tattoos.** A tattoo belongs to the arm, not to the button. Put the gloves back and it hides under them, take them off and it shows again. A hidden tattoo has a crossed out eye in the menu.
- **A picture over a whole part.** Press **Split into parts**, cut the forearm off the hand with the scissors and put your picture on the part you need. It shows up only there.
- **On the Spy** the hand with the watch and the one with the disguise kit change too. To see it, choose the **Watch** slot in the **First person** scene.
- **On the Engineer** the arms with the Gunslinger change as well: the mechanical hand stays, the sleeve goes. The slot is called **Robot hand**.

What the skin menu has:

- **Skin.** The regular one or the class's own, see the table below. **Liveliness** adds a flush, creases, pores and moles. With the class's own skin on, **Another pattern** lays the drawings out anew and **Strength** makes them paler.
- **Tattoos.** 13 ready sketches: old school and patterns around the arm. Pick a sketch and it lands where the skin shows. The selected tattoo has a box around it in the frame: drag the middle to move it, a corner to resize it, the round handle to turn it, with **Shift** in steps of 15 degrees. Click another tattoo to select it, click bare skin to move the selected one there. Every tattoo has its own size, tilt, strength and arm, and **Ink** draws it in a single color. Twelve of them fit at most.
- **Your own tattoo.** Press **Your image** or drop a file on the menu or on the arm. A plain background is removed by itself, and the picture stays in the **Own** section for all classes. The cross takes it off the list, the arms keep it.
- **Layers.** Veins, bruises, scars, hair (down to the wrist), dirt and blood. Pick a layer and press **Place at random**: it lays itself out, and **Another variant** moves only that layer. **Amount** makes the layer weaker or stronger, at zero it is gone. Layers go over any skin and mix with each other, an orange dot marks the ones already on the arm.
- **Brush.** Pick a layer, open **Draw with a brush** and drag over the arm. Next to the arm the mouse turns the camera as usual. What you draw adds up: a bruise gets darker and wider with every pass, pieces of blood join together, and the knuckles get more of it. Hold the brush in one place and it gets thicker there too. **Strength** is the limit, **Age** takes a bruise from red to yellow and blood from fresh to dried, and dirt can be earth, soot or oil. A scar and a vein are lines, one stroke is one line.
- **Eraser.** Works on the chosen layer only, including what was placed at random, so a bruise you don't like can be removed. **Ctrl+Z** takes back one stroke at a time, **Escape** puts the brush away.

All of it shows on the **Skin of the arms** card too. The round arrow in the menu brings the regular skin back. While nothing is drawn and the arms are dressed, the mod gets the game arms without this card.

| Class | Own skin | Where it comes from |
| --- | --- | --- |
| Scout | bruises, scraped knuckles, sticking plasters | grew up the youngest of eight brothers and got used to fights |
| Soldier | crooked homemade tattoos: a star, a medal, stripes | the army turned him down, so he made up his own medals |
| Pyro | healed burns | a fan idea: the game never shows the Pyro without the suit |
| Demoman | Celtic knots in blue paint | comes from Ullapool in Scotland |
| Heavy | old claw marks | grew up in the Siberian wilderness |
| Engineer | a gear with eleven teeth, a set square, oil stains | eleven PhDs and ten years in the oilfields |
| Medic | stitches with skin of another shade between them | a doctor who will operate on anyone, himself included |
| Sniper | crocodile tooth marks, a snake bite | grew up in the Australian outback |
| Spy | Morse code winding around the arm | one of his lines, written in code |

The drawings themselves were made up for the app, the game has no such arms.

### Isolating the shoulders

On several classes the sleeve and shoulder in first person use the same material as the class's body in third person. Without care, a repainted sleeve would show up on the whole character model as well.

The app prevents this by itself. As soon as you give the shoulder material an image, the build gives that material a separate name for the first-person model only (for example `vm_engineer_red` instead of `engineer_red`), and your edit stays on the hands. **Isolate shoulders** in the build options forces the same separation even when you didn't paint the shoulders; the option appears only for hands. Shoulders you didn't paint keep the game's texture.

### Spy disguise masks

**Disguise Masks** contains the masks the Spy wears when disguised, one card per class. All of them sit on the same head model, so the 3D view shows the mask of the card you're on: scroll through the album to see each one.

Masks are built at the game's own material paths, without the sv_pure workaround, so casual servers show the stock masks (see [troubleshooting](troubleshooting.md#casual-servers-and-sv_pure)).

## Special

The **Special** category has four items that aren't models: the crit text and three death effects. They have no **Replace model**, no parts and no VMT editor, and their VTF flags are locked.

### Crit

The text that pops up over a target on a critical hit. The preview plays a real scene: a Soldier takes a headshot, and your image hangs over him as a billboard.

- The image needs transparency, so the format list contains only formats with alpha: `DXT5`, `RGBA8888`, `DXT3`.
- A GIF plays as an animation.
- The game's own crit text is 256 × 256, and that's usually enough.

The game tints the crit text with a fixed color through its particle effect. To keep the colors of your image, the mod also carries a copy of the game's `crit.pcf` with that color removed. The app makes this copy from the file in your game installation.

### Death effects: Ice, Gold, Fire

These replace the textures the game puts on a dying or burning player:

| Effect | When it appears in game |
|---|---|
| **Death effect: Ice** | A player is frozen into an ice statue, for example by the Spy-cicle. |
| **Death effect: Gold** | A player is turned into a golden statue, for example by the Golden Frying Pan. |
| **Death effect: Fire** | The fire that plays over a burning player, alive or dead. |

The preview shows a Soldier playing the matching animation: a backstab for ice and gold, burning for fire. Until you add an image, the preview shows the game's texture.

For ice and gold your image covers the whole body, because that's what the game does: it replaces all of the corpse's materials with this one.

Fire works differently. The game keeps the player's own textures and adds the fire on top of them as a glowing layer, tiled five times across the model. The preview does the same: the Soldier stays in his uniform and the fire plays over it. The layer flares up in 0.3 seconds and fades out over ten, as in game, then the preview lights him again. Black areas of your image add nothing, so black means no fire there. The game's fire has 121 frames; your image replaces them with a single still frame.

The mod contains only the VTF. The game's own material for these effects relies on special shaders and proxies, and a custom VMT would break them, so the app keeps the game's VMT and lets it pick up your texture from the same path.

## Projectiles, health and ammo, taunt props

These three categories hold world models: things that fly, lie on the map or appear in a taunt.

| Category | Examples |
|---|---|
| **Projectiles** | rockets, grenades and stickybombs, arrows, flares, the Sandman's baseball, syringes |
| **Health & Ammo** | health kits and ammo packs of all sizes, including the Halloween and birthday versions |
| **Taunt Props** | props from taunts: the tank, the guitar, the beer crate, the scooter and many more |

They work like weapons: textures, team colors where the model has them, painting by parts, material maps, VMT, custom models. There's no first-person view because nobody holds them. Pickups are neutral, so they can't be made team-colored.

The taunt prop list starts from a hand-checked set, and the app adds the props it finds in the game's item schema, so new taunts appear on their own. A taunt prop gets one extra scene, **Taunt**: a class performs the taunt with your prop. When several classes can use it, the **Class** row picks who.

## Skyboxes

The **Skybox** category replaces the sky. In Source a sky is six textures, one per side of a cube: up, down and four sides. Each map names the sky it uses, so a mod can replace one particular sky or all of them.

| Item | What the mod replaces |
|---|---|
| **All maps (all stock skies)** | Every stock sky at once. Your sky appears on every map. |
| A sky by name, for example `sky_badlands_01` | Only this sky, on the maps that use it. Each card shows the sky's own horizon. |

The list of skies comes from your game installation, so skies added in updates appear on their own.

### Painting the sky

The album for a sky has seven cards:

- **360° panorama** comes first. Drop a 360-degree photo with a 2:1 aspect ratio, and the app cuts it into all six faces.
- Six face cards follow: `up`, `dn`, `lf`, `rt`, `ft`, `bk`. An image on a face card replaces just that face, on top of what the panorama gave. Without a panorama all six faces need an image.

The 3D view shows the sky as a cube around the camera, so you can look around and check the seams. If the game is missing some faces of a stock sky, the status line says how many were found.

### Building a sky

- **Formats**: only formats without alpha (`DXT1`, `BGR888`). Transparency in sky faces shows up as seams.
- **Flags**: only **Point Sample** is offered. It turns off smoothing, which keeps small stars crisp when a face is stretched across the screen. Clamping and the other settings a sky needs are set by the app.
- **Resolution**: the panorama is cut at the resolution you choose in the build settings.

> [!WARNING]
> Sky mods use the game's normal paths, and `sv_pure` blocks them on casual servers. They work in local games and on servers that allow custom content. See [troubleshooting](troubleshooting.md#casual-servers-and-sv_pure).

## See also

- [Your first skin](reskin.md): textures, team colors and building.
- [Painting by parts](model-parts.md): useful for class bodies, where one material covers many pieces of clothing.
- [Custom models](custom-models.md): for projectiles, pickups and props as well as weapons.
