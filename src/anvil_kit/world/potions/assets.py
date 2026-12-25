"""The project files potions need besides their items: the base Blockbench model and the
optional creative group."""

import shutil
from pathlib import Path

import click
from anvil.api.items.crafting import CraftingItemCatalog
from anvil.api.items.items import Item
from anvil.lib.jsonmodel.enums import ItemCategory

MODEL = "potion_model"
BASE_MODELS = Path(__file__).parent / "models"


def copy_base_model() -> None:
    """Copies the base Blockbench potion model into the project when it isn't there.

    Nothing is ever overwritten: a model that exists is the user's. The copy is reported,
    so the user knows which model to finish with the potions' textures.
    """
    models = Path("assets") / "bbmodels"
    target = models / f"{MODEL}.bbmodel"
    if target.exists():
        return

    models.mkdir(parents=True, exist_ok=True)
    shutil.copy(BASE_MODELS / f"{MODEL}.bbmodel", target)
    click.echo(
        click.style(
            f"\r[INFO]: {MODEL}.bbmodel not found in {models}. Copied the base potion model there to finish.",
            fg="yellow",
        )
    )


def add_creative_group(
    group_name: str, items: list[Item], icon: Item | None = None
) -> None:
    """Group potion items together under Equipment in the creative inventory."""
    if not items:
        return
    CraftingItemCatalog().add_group(
        ItemCategory.Equipment,
        group_name,
        icon or items[0],
        items,
    ).queue()
