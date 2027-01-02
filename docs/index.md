# Kit

`anvil_kit` holds ready-made content built on top of the [API](https://anvil.starktma.net/api/): call one function and get a complete, working feature such as a full wood set.

!!! warning "Stability"
The kit is opinionated and may change between minor versions: names, parameters and the content it generates can all change. Pin your kit version if you depend on a kit's exact output.

    The [API](https://anvil.starktma.net/api/) (`anvil.api`) is the stable layer. If you need full control or long-term stability, build on the API directly and use the kit as a reference.

## Optional dependencies

Some kits need packages that a plain `pip install mcanvil-kit` doesn't include. Install them through the matching extra:

| Kit                    | Extra           | Install                         |
| ---------------------- | --------------- | ------------------------------- |
| `anvil_kit.world.ldtk` | `ldtk` (Amulet) | `pip install mcanvil-kit[ldtk]` |

Importing a kit without its extra raises an `ImportError` naming the command to run.

## Available kits

### Blocks

- **`anvil_kit.blocks.wood_set`**: a complete wood set (planks, logs, wood, slabs, stairs, fences, gates, doors, trapdoors, buttons, pressure plates, signs (standing and wall in one block), hanging signs, boats and chest boats) with recipes, vanilla wood tags, fuel values, creative inventory placement and the TypeScript components they need.

```python
from anvil_kit.blocks.wood_set import WoodBlock, create_wood_set

create_wood_set("rotten", tree=my_tree)                      # everything; saplings grow `my_tree`
create_wood_set("rotten", WoodBlock.SAPLING)                 # everything but saplings: no tree needed
create_wood_set("rotten", WoodBlock.DOOR, tree=my_tree)      # everything but doors
create_wood_set("rotten", own_creative_group=True, tree=my_tree)  # in its own creative group
create_wood_set("rotten", map_color="#5C4A32", tree=my_tree)  # the color of every block on maps

WoodSet("rotten").sound_group(BlockSoundGroup.Mud)             # a vanilla sound group, for all parts
WoodSet("rotten").options(WoodBlock.DOOR, open_sound="rotten.door_open")  # a sound a script plays

wood = create_wood_set("rotten", tree=my_tree)
block, item = wood["planks"]                                # each part is a (block, item) pair
```

A set with saplings needs `tree`, the feature they grow into (a `Feature`, its identifier, or a function that builds it from the finished set: `tree=lambda wood: make_tree(wood["log"].block, wood["leaves"].block)`); the kit makes no trees. Build and queue it yourself: it can use the set's blocks by their identifiers (`<namespace>:<name>_log`, `<namespace>:<name>_leaves` with its `natural` state on).

### World

- **`anvil_kit.world.potions`**: drinkable, splash, lingering and custom potions, and their brewing recipes. See [Potions](#potions).
- **`anvil_kit.world.ldtk`**: builds a Minecraft world from an [LDtk](https://ldtk.io) map. Needs the `ldtk` extra.

### Actors

- **`anvil_kit.actors.materials`**: an entity outline material.

## The `WoodSet` class

`create_wood_set` covers the simple case. For anything more, build the set with the class:

```python
palm = (
    WoodSet("palm", exclude=WoodBlock.CHEST_BOAT)
    .tree(lambda wood: make_palm(wood["log"].block, wood["leaves"].block))
    .leaf_drop(coconut, 0.02)  # drops when the leaves are broken (no shears) or decay
    .build()
)
palm["planks"].block
```

- `tree` is a feature, its identifier, or a function receiving the set once its blocks exist. Once built, `palm.tree_feature` is the resolved feature.
- `leaf_drop(item, chance, count=1)` takes an `Item` or an identifier like `minecraft:apple`.

## Potions

A potion is an `Item` made from the name of its effect, an amplifier (0 is "I") and a duration in seconds. `Drinkable`, `Splash` and `Lingering` are the kinds the kit has:

```python
from anvil.api.vanilla import MinecraftItemTypes
from anvil_kit.world.potions import Drinkable, Lingering, Splash

drinkable = Drinkable("stasis", 0, 240).brew(MinecraftItemTypes.Redstone()).queue()
splash = Splash("stasis", 0, 240).brew(MinecraftItemTypes.Gunpowder(), drinkable).queue()
Lingering("stasis", 0, 60).brew(MinecraftItemTypes.DragonBreath(), splash).queue()
```

- The item is named `<type>_<effect>_<amplifier>_<duration>`, such as `splash_stasis_0_240`, and uses the texture `<effect>_<type>_potion`.
- `brew(reagent, source=None)` adds one brewing recipe. Leave `source` out to brew from an awkward potion, and call it again for another recipe.
- Thrown potions take a `radius` in blocks: `Splash("stasis", 0, 240, radius=7)`.

For a new kind of potion, subclass `Potion`, set `type` and `display`, and add its components after `super().__init__()`. For a new kind of thrown potion, subclass `Thrown`:

```python
class Trap(Thrown):
    type = "trap"
    display = "Trap Potion"
    radius = 2
    lifetime = 60
    flight = EntityProjectile(gravity=0.1, power=0.3)  # optional
```

Every thrown potion shares one projectile entity. `radius` and `lifetime` are passed to the type's function in TypeScript, see below.

Items and the thrown projectile use `assets/bbmodels/potion_model.bbmodel` (with a `face_camera` animation). If the project doesn't have one yet, the kit copies its base model there on first build without overwriting an existing file.

### In game

`anvil_kit.world.potions` does not generate any TypeScript. Pass your effects to `@starktma/minecraft-utils/potions` in any order. Each effect's `id` must match the effect name of its potions. A thrown potion carries that name and its `type` as entity families, and uses the effect's `color`. Call `onLand` for each thrown type of your own; `splash` and `lingering` are built in:

```ts
import { system } from "@minecraft/server";
import { setNamespace } from "@starktma/minecraft-utils";
import { potions } from "@starktma/minecraft-utils/potions";
import { registerEffects } from "./effects";

setNamespace(NAMESPACE);

system.beforeEvents.startup.subscribe((startup) => {
	const effects = registerEffects();
	potions.register(startup, effects);
});

potions.onLand("trap", ({ dimension, location, effect, radius, lifetime }) => {
	// runs where a trap potion lands
});
```
