"""`Potion`: an item that carries one effect. Each kind of potion is a subclass."""

from typing import Annotated, Self

from anvil.api.actors.components import EntityProjectile, EntityTypeFamily
from anvil.api.actors.entity import Entity
from anvil.api.items.components import (
    ItemCustomComponent,
    ItemDisplayName,
    ItemFood,
    ItemIcon,
    ItemMaxStackSize,
    ItemProjectile,
    ItemStackedByData,
    ItemThrowable,
    ItemUseAnimation,
    ItemUseModifiers,
)
from anvil.api.items.crafting import PotionMixingRecipe
from anvil.api.items.items import Item
from anvil.api.logic.molang import Query
from anvil.api.vanilla import MinecraftItemTypes
from anvil.lib.jsonmodel import InRange, json_field
from anvil.lib.jsonmodel.enums import ItemCategory

from .projectile import create_projectile

_NUMERALS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")


class PotionEffect(ItemCustomComponent):
    """The effect an item applies, the same shape as `EffectObject` in TypeScript."""

    identifier = "potion_effect"

    id: str = json_field()
    amplifier: Annotated[int, InRange(0, 255)] = json_field()
    duration: int = json_field()
    """In ticks."""


class Potion(Item):
    """An item named `<type>_<effect>_<amplifier>_<duration>`. Subclass it for a new kind of
    potion, and add that kind's components after `super().__init__()`."""

    type: str
    """Starts the item's name."""
    display: str
    """Starts the name shown in game: "Flask" makes "Flask of Burn"."""
    texture = "{effect}_{type}_potion"
    """The item's texture in `potion_model.bbmodel`."""

    _projectile: Entity | None = None

    def __init__(self, effect: str, amplifier: int, duration: float) -> None:
        """
        Args:
            effect: The `customEffects` effect it applies.
            amplifier: Counts from 0 like the game: 0 is "I", 1 is "II".
            duration: In seconds.
        """
        super().__init__(f"{self.type}_{effect}_{amplifier}_{round(duration)}")
        if Potion._projectile is None:
            Potion._projectile = create_projectile()

        self.effect = PotionEffect(
            id=effect, amplifier=amplifier, duration=max(1, round(duration * 20))
        )
        self.texture = self.texture.format(effect=effect, type=self.type)
        self._recipes = 0

        title = effect.replace("_", " ").title()
        numeral = _NUMERALS[amplifier] if amplifier < 10 else amplifier + 1
        minutes, seconds = divmod(int(duration), 60)
        time = f" ({minutes:02d}:{seconds:02d})" if duration > 0 else ""
        self.server.description.set_menu_category(
            ItemCategory.Equipment, is_hidden_in_commands=True
        )
        self.server.components.add(
            ItemDisplayName(
                value=f"{self.display} of {title}\\n§9{title} {numeral}{time}"
            ),
            ItemIcon(blockbench="potion_model", color=self.texture),
            ItemMaxStackSize(value=1),
            ItemStackedByData(value=False),
        )

    def brew(self, reagent: Item | str, source: Item | str | None = None) -> Self:
        """Brew this potion from `source` with `reagent`. Leave `source` out to brew from an
        awkward potion."""
        self._recipes += 1
        recipe = PotionMixingRecipe(f"brew_{self.name}_{self._recipes}")
        recipe.unlock_items([reagent])
        recipe.recipe(source or MinecraftItemTypes.Potion("awkward"), reagent, self)
        recipe.queue()
        return self


class Drinkable(Potion):
    """Applies to whoever drinks it, and leaves a glass bottle."""

    type = "base"
    display = "Potion"

    def __init__(self, effect: str, amplifier: int, duration: float) -> None:
        super().__init__(effect, amplifier, duration)
        self.server.components.add(
            self.effect,
            ItemUseModifiers(use_duration=1.5),
            ItemFood(
                can_always_eat=True,
                nutrition=0,
                saturation_modifier=0,
                using_converts_to=MinecraftItemTypes.GlassBottle(),
            ),
            ItemUseAnimation(value="drink"),
        )


class Thrown(Potion):
    """Thrown as the projectile every thrown potion shares. What it does where it lands is the
    `potions.onLand(type, ...)` function in TypeScript."""

    radius: float = 4
    """In blocks, passed to `onLand`."""
    lifetime: float = 30
    """In seconds, passed to `onLand` in ticks."""
    flight: EntityProjectile | None = None
    """How it flies, if not like a vanilla splash potion."""

    _textures: list[str] = []

    def __init__(
        self,
        effect: str,
        amplifier: int,
        duration: float,
        radius: float | None = None,
    ) -> None:
        super().__init__(effect, amplifier, duration)
        projectile = Potion._projectile
        projectile.queue()

        if self.texture not in Thrown._textures:
            client = projectile.client.description
            client.add_texture(blockbench="potion_model", color=self.texture)
            controller = client.render_controller(
                self.texture, Query.Property("texture") == len(Thrown._textures)
            )
            controller.set_geometry("potion_model")
            controller.add_texture(self.texture)
            Thrown._textures.append(self.texture)

        group = projectile.server.component_group(self.name)
        group.add(EntityTypeFamily(family=[effect, self.type]))
        if self.flight is not None:
            group.add(self.flight)

        event = projectile.server.event(self.name)
        event.add_component_groups([self.name])
        event.add_property("amplifier", amplifier)
        event.add_property("duration", self.effect.duration)
        event.add_property("radius", self.radius if radius is None else radius)
        event.add_property("lifetime", round(self.lifetime * 20))
        event.add_property("texture", Thrown._textures.index(self.texture))

        self.server.components.add(
            ItemThrowable(),
            ItemProjectile(
                projectile_entity=f"{projectile}<{event.name}>",
                minimum_critical_power=1,
            ),
        )


class Splash(Thrown):
    """Applies to every entity within `radius` of where it lands."""

    type = "splash"
    display = "Splash Potion"


class Lingering(Thrown):
    """Leaves a cloud that applies to entities walking into it."""

    type = "lingering"
    display = "Lingering Potion"
    radius = 3
