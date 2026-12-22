# Weapon charms

[Documentation](../README.md) · [Русская версия](../ru/charms.md)

A charm is built into the weapon model and swings by itself: the game works out its movement every frame. You can hang a ready-made shape, a model of your own or an item from the game, such as a hat or a medal.

Charms go on weapons that are held in the hands. Only you see them.

## Hanging a charm

1. Open a weapon and press **Charms** below the frame.
2. Choose what to hang. The **Shapes** tab has a cube, a crystal and a star, the **Game items** tab has hats, medals, weapons and props with a search box, and the **Mine** tab holds your own OBJ, GLB and SMD files.
3. Click the spot on the model where the charm should hang.
4. Adjust the look and build the mod as usual.

Below the tabs there is a **Recent** row. A charm picked there brings its whole look: hanger, size, colors and paint. This is the easiest way to put the same charm on several weapons.

## Look

| Setting | What it does |
|---|---|
| **Hanger** | A chain, a cord, a ring or nothing. Without a hanger the charm is held right at the point. |
| **Length** and **Size** | The length of the hanger and the size of the charm itself. |
| **Hanger color**, **Charm color** | Charm color is offered for shapes and for models without a texture. |
| **Paint** | An in-game paint. It appears for hats that can be painted in the game. |
| **Textures** | Your own picture instead of the original one. You can also drop it right on the charm in the frame. |

Many hats look different on each team, and the charm keeps that: red for RED, blue for BLU. With such a charm on the weapon, the **RED** and **BLU** buttons appear above the frame even when the weapon itself is the same for both teams.

## Position

The arrows, rings and boxes in the frame move, turn and scale the charm below its hanger. Switch between them with <kbd>G</kbd>, <kbd>R</kbd> and <kbd>S</kbd> or with the buttons on the left. The button with a pin moves the charm to another spot on the weapon.

In the list, the eye hides a charm, and a hidden charm does not go into the mod. The next button makes a copy, and **×** removes the charm. <kbd>Ctrl</kbd>+<kbd>Z</kbd> undoes any change.

## How it swings

**Swing** has three presets: **Calm**, **Normal** and **Lively**. **Fine tuning** holds the same properties one by one: weight, liveliness and settling.

You can watch the movement before building:

- **Shake** jerks the weapon once.
- **Run** shows the charm on a running player, with turns and a jump. This is where the game swings it the most, so check it here.
- **First person** plays the weapon's own animations with the charm on it.

## Limits

- A model can have at most 128 bones and 32 materials. Every link of a hanger takes a bone, so long chains use them up quickly. The numbers are at the bottom of **Fine tuning**.
- A complex model gets simplified. The **Detail** slider sets how many triangles to keep.
- Below 20 frames per second the game stops working out the swing.
- For an item with several styles, the base one is used.
