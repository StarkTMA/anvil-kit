"""`Potion`: one custom potion, its variants and brewing recipes."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from anvil.api.actors.entity import Entity
from anvil.api.items.crafting import PotionMixingRecipe
from anvil.api.items.items import Item
from anvil.api.vanilla import MinecraftItemTypes

from .assets import add_creative_group, copy_base_model
from .projectile import add_render_controller, create_projectile
from .scaffold import write_typescript
from .variants import Drinkable, Lingering, PotionVariant, Splash

_KEY = re.compile(r"[a-z][a-z0-9_]*")
_HEX_COLOR = re.compile(r"#?([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


@dataclass(frozen=True)
class _Recipe:
    result: PotionVariant
    reagent: Item | str
    source: PotionVariant | None


class Potion:
    """A custom potion. Add its variants and brewing recipes, then `queue()` it
    (or pass a list to `Potion.queue_all()`):

    ```python
    stasis = Potion(key="stasis", title="Stasis", color="#FFC710")
    stasis.standard(reagent=MinecraftItemTypes.Redstone(), duration=240)
    items = Potion.queue_all([stasis], catalog_group="Potions Plus")
    ```
    """

    _queued: list["Potion"] = []
    _projectile: Entity | None = None

    def __init__(
        self,
        *,
        key: str,
        title: str,
        color: str,
    ) -> None:
        """
        Args:
            key: The effect the potion applies, registered with `effectManager` in TypeScript.
                Also names the items and textures: lowercase letters, digits and underscores.
            title: Shown in item names, like "Stasis" in "Potion of Stasis".
            color: Particle colour, like "#FF8000".
        """
        name = f"Potion {key!r}"
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise ValueError(
                f"{name}: key must be lowercase letters, digits and underscores, "
                "starting with a letter, like 'night_vision'."
            )
        if not isinstance(color, str) or not _HEX_COLOR.fullmatch(color):
            raise ValueError(
                f"{name}: color must be a hex colour like '#FF8000', got {color!r}."
            )

        self.key = key
        self.title = title
        self.color = color
        self.variants: list[PotionVariant] = []
        self.effect_id = -1
        """Set by `queue()`: tells the potion projectile which potion it carries."""
        self._recipes: list[_Recipe] = []

    def add[V: PotionVariant](self, variant: V) -> V:
        """Attach a custom `PotionVariant` to this potion and return it."""
        self.variants.append(variant)
        return variant

    def drinkable(
        self, *, amplifier: int = 0, duration: float = 180, use_duration: float = 1.5
    ) -> Drinkable:
        """Add a potion you drink. `amplifier` counts from 0 like the game (1 is "II"),
        `duration` and `use_duration` are seconds."""
        return self.add(
            Drinkable(amplifier=amplifier, duration=duration, use_duration=use_duration)
        )

    def splash(
        self, *, amplifier: int = 0, duration: float = 135, range: float = 4
    ) -> Splash:
        """Add a splash potion. `amplifier` counts from 0 like the game, `duration` is seconds,
        `range` is the radius in blocks it reaches."""
        self._check_positive("splash", range=range)
        return self.add(Splash(amplifier=amplifier, duration=duration, range=range))

    def lingering(
        self,
        *,
        amplifier: int = 0,
        duration: float = 45,
        radius: float = 3,
        lifetime: float = 30,
    ) -> Lingering:
        """Add a lingering potion. `amplifier` counts from 0 like the game, `duration` is seconds,
        `radius` is the cloud's starting radius in blocks and `lifetime` how many seconds it
        lasts if no entity shrinks it."""
        self._check_positive("lingering", radius=radius, lifetime=lifetime)
        return self.add(
            Lingering(
                amplifier=amplifier, duration=duration, radius=radius, lifetime=lifetime
            )
        )

    def standard(
        self,
        *,
        reagent: Item | str,
        duration: float = 180,
        amplifier: int = 0,
        use_duration: float = 1.5,
        splash_duration: float | None = None,
        splash_range: float = 4,
        lingering_duration: float | None = None,
        lingering_radius: float = 3,
        lingering_lifetime: float = 30,
        splash_reagent: Item | str | None = None,
        lingering_reagent: Item | str | None = None,
    ) -> tuple[Drinkable, Splash, Lingering]:
        """Add drinkable, splash and lingering variants with the standard brewing chain:
        Awkward + `reagent` -> drinkable -> (+Gunpowder) splash -> (+Dragon's Breath) lingering."""
        drinkable = self.drinkable(
            amplifier=amplifier, duration=duration, use_duration=use_duration
        )
        splash = self.splash(
            amplifier=amplifier,
            duration=duration if splash_duration is None else splash_duration,
            range=splash_range,
        )
        lingering = self.lingering(
            amplifier=amplifier,
            duration=(
                duration * 0.25 if lingering_duration is None else lingering_duration
            ),
            radius=lingering_radius,
            lifetime=lingering_lifetime,
        )

        self.brew(result=drinkable, reagent=reagent)
        self.brew(
            result=splash,
            reagent=(
                MinecraftItemTypes.Gunpowder()
                if splash_reagent is None
                else splash_reagent
            ),
            source=drinkable,
        )
        self.brew(
            result=lingering,
            reagent=(
                MinecraftItemTypes.DragonBreath()
                if lingering_reagent is None
                else lingering_reagent
            ),
            source=splash,
        )
        return (drinkable, splash, lingering)

    def upgrade(
        self,
        *,
        source: tuple[Drinkable, Splash, Lingering],
        reagent: Item | str,
        duration: float,
        amplifier: int = 1,
        use_duration: float = 1.5,
        splash_duration: float | None = None,
        splash_range: float = 4,
        lingering_duration: float | None = None,
        lingering_radius: float = 3,
        lingering_lifetime: float = 30,
        splash_reagent: Item | str | None = None,
        lingering_reagent: Item | str | None = None,
    ) -> tuple[Drinkable, Splash, Lingering]:
        """Add an upgraded `(drinkable, splash, lingering)` tier and wire the full 5-recipe
        brewing matrix from `source`."""
        src_drinkable, src_splash, src_lingering = source
        up_drinkable = self.drinkable(
            amplifier=amplifier, duration=duration, use_duration=use_duration
        )
        up_splash = self.splash(
            amplifier=amplifier,
            duration=duration if splash_duration is None else splash_duration,
            range=splash_range,
        )
        up_lingering = self.lingering(
            amplifier=amplifier,
            duration=(
                duration * 0.25 if lingering_duration is None else lingering_duration
            ),
            radius=lingering_radius,
            lifetime=lingering_lifetime,
        )

        self.brew(result=up_drinkable, reagent=reagent, source=src_drinkable)
        self.brew(result=up_splash, reagent=reagent, source=src_splash)
        self.brew(result=up_lingering, reagent=reagent, source=src_lingering)
        self.brew(
            result=up_splash,
            reagent=(
                MinecraftItemTypes.Gunpowder()
                if splash_reagent is None
                else splash_reagent
            ),
            source=up_drinkable,
        )
        self.brew(
            result=up_lingering,
            reagent=(
                MinecraftItemTypes.DragonBreath()
                if lingering_reagent is None
                else lingering_reagent
            ),
            source=up_splash,
        )
        return (up_drinkable, up_splash, up_lingering)

    def brew(
        self,
        *,
        result: PotionVariant,
        reagent: Item | str,
        source: PotionVariant | None = None,
    ) -> None:
        """Brew `source` with `reagent` into `result`, both variants of this potion. Leave
        `source` out to brew from an awkward potion."""
        for role, variant in (("result", result), ("source", source)):
            if variant is not None and not any(variant is own for own in self.variants):
                raise ValueError(
                    f"Potion '{self.key}': the brewing {role} isn't one of its variants. "
                    f"Use what Potion '{self.key}'.drinkable(), .splash(), .lingering() or .add() returned."
                )
        self._recipes.append(_Recipe(result, reagent, source))

    def queue(self, *, _write_scripts: bool = True) -> list[Item]:
        """Make the items, projectile events (if any variant is thrown) and brewing recipes,
        and rewrite the potions' TypeScript in `scripts/javascript/potions`. Returns the items
        in the order the variants were added."""
        if not self.variants:
            raise ValueError(
                f"Potion '{self.key}' has no variants. Add one with .drinkable(), .splash(), "
                ".lingering(), .standard() or .add() before queue()."
            )
        if any(other.key == self.key for other in Potion._queued):
            raise ValueError(f"A potion with key '{self.key}' is already queued.")

        copy_base_model()

        self.effect_id = len(Potion._queued)
        thrown_slots: dict[int, str] = {}
        for variant in self.variants:
            slot = variant.projectile_slot(self)
            if slot is not None:
                thrown_slots[slot[0]] = slot[1]

        projectile = Potion._get_projectile() if thrown_slots else None

        items = []
        for index, variant in enumerate(self.variants):
            items.append(variant.create_item(self, index, projectile))
            if projectile is not None:
                variant.setup_projectile(self, index, projectile)

        if projectile is not None and thrown_slots:
            add_render_controller(projectile, self, thrown_slots)

        for number, recipe in enumerate(self._recipes):
            source = (
                MinecraftItemTypes.Potion("awkward")
                if recipe.source is None
                else items[self._index(recipe.source)]
            )
            brewing = PotionMixingRecipe(f"brew_{self.key}_{number}")
            brewing.unlock_items([recipe.reagent])
            brewing.recipe(source, recipe.reagent, items[self._index(recipe.result)])
            brewing.queue()

        Potion._queued.append(self)
        if _write_scripts:
            write_typescript(Potion._queued)
        return items

    @classmethod
    def queue_all(
        cls,
        potions: Iterable["Potion"],
        *,
        catalog_group: str | None = None,
        catalog_icon: Item | None = None,
    ) -> list[Item]:
        """Queue every potion in `potions`, write the TypeScript once, and optionally put
        all generated items into one creative inventory group."""
        items: list[Item] = []
        for potion in potions:
            items.extend(potion.queue(_write_scripts=False))
        write_typescript(cls._queued)
        if catalog_group is not None and items:
            add_creative_group(catalog_group, items, icon=catalog_icon)
        return items

    @classmethod
    def reset(cls) -> None:
        """Clear queued potions and the shared projectile reference (useful in tests)."""
        cls._queued = []
        cls._projectile = None

    def _check_positive(self, variant: str, **values: float) -> None:
        for field, value in values.items():
            if value <= 0:
                raise ValueError(
                    f"Potion '{self.key}': {variant}({field}=...) must be above 0, got {value!r}."
                )

    def _index(self, variant: PotionVariant) -> int:
        return next(index for index, own in enumerate(self.variants) if own is variant)

    @classmethod
    def _get_projectile(cls) -> Entity:
        if Potion._projectile is None:
            Potion._projectile = create_projectile()
        return Potion._projectile
