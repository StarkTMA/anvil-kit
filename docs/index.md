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

- **`anvil_kit.world.potions`**: potion variants (drinkable, splash, lingering), brewing recipes and the TypeScript that applies them in game. See [Potions](#potions).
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

A potion is a `Potion`. Add its variants and brewing recipes, then call `Potion.queue_all(...)` (or `queue()` per potion), which returns one item per variant. Every argument is keyword-only:

```python
from anvil.api.vanilla import MinecraftItemTypes
from anvil_kit.world.potions import Potion

stasis = Potion(
    key="stasis",                  # the customEffects effect it applies
    title="Stasis",                # "Potion of Stasis"
    color="#FFC710",
)
stasis.standard(reagent=MinecraftItemTypes.Redstone(), duration=240)

recall = Potion(key="recall", title="Recall", color="#C710FF")
tier1 = recall.standard(reagent=MinecraftItemTypes.CopperIngot(), duration=12)
recall.upgrade(source=tier1, reagent=MinecraftItemTypes.Redstone(), amplifier=1, duration=24)

items = Potion.queue_all([stasis, recall], catalog_group="Potions Plus")
```

For bespoke setups, add variants individually with `drinkable()`, `splash(range=)`, `lingering(radius=, lifetime=)`, and wire recipes with `brew(result=, reagent=, source=None)`. To extend a potion with a custom variant (like a placeable trap), subclass `PotionVariant` (mixing `PotionEffectParameters` into your custom component) and attach it with `potion.add(variant)` — no need to subclass `Potion`.

`Potion(...)` checks its values when it's created, and `queue()` raises when a potion has no variants or its key is already queued. Potions are numbered in the order they're queued; `queue_all()` writes the TypeScript once and optionally groups all items in the creative inventory.

Items and the thrown projectile use `assets/bbmodels/potion_model.bbmodel` (with a `face_camera` animation). If the project doesn't have one yet, the kit copies its base model there on first build without overwriting an existing file.

### In game

`queue()` / `queue_all()` writes `scripts/javascript/potions` with only the modules the queued potions use (unused generated modules are removed). Don't edit these files, the next build overwrites them:

| File            | What it does                                                    |
| --------------- | --------------------------------------------------------------- |
| `index.ts`      | `PotionMeta` constants, `POTIONS`, `PotionKey`, `POTION_BY_KEY`, `registerPotions()`, and re-exported helpers |
| `potion.ts`     | `PotionMeta` / `Potion` types, `getPotion()`, `spawnParticle()`, and the shared thrown projectile dispatcher |
| `drinkable.ts`  | The `<namespace>:potion_effect` item component (written when drinkables exist) |
| `splash.ts`     | Thrown splash potions landing, and exported `splash()` (written when splash potions exist) |
| `lingering.ts`  | Thrown lingering potions landing, and lazily ticked clouds (written when lingering potions exist) |

`index.ts` exports `PotionKey` (a union of all queued potion keys) and `PotionEffectBehavior = Omit<EffectConfig, "id" | "color">`. Pass a `Record<PotionKey, PotionEffectBehavior | "external">` to `registerPotions()` so TypeScript checks that every potion has an effect registered (use `"external"` for effects owned by another add-on):

```ts
import { system } from "@minecraft/server";
import { setNamespace } from "@starktma/minecraft-utils";
import { customEffects } from "@starktma/minecraft-utils/custom-effects";
import { NAMESPACE } from "./constants";
import { PotionEffectBehavior, PotionKey, registerPotions } from "./potions";

const effects: Record<PotionKey, PotionEffectBehavior> = {
	stasis: {
		onTick(entity) { /* ... */ },
	},
	recall: {
		onTick(entity, effect) { /* ... */ },
		onRemove(entity) { /* ... */ },
	},
};

setNamespace(NAMESPACE);

system.beforeEvents.startup.subscribe((startup) => {
	registerPotions(startup, effects);
	customEffects.start();
});
```
