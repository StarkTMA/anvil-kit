import pytest
from anvil.api.actors.components import EntityProjectile
from anvil.api.textures import ItemTexturesObject
from anvil.lib.blockbench import _Blockbench
from anvil.lib.blockbench.textures import _TexturesManager

from anvil_kit.world.potions import Drinkable, Lingering, Potion, Splash, Thrown
from anvil_kit.world.potions import potion as potion_module


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_Blockbench, "_loaded_blockbench_models", {})
    monkeypatch.setattr(
        ItemTexturesObject, "add_icon", lambda self, *args, **kwargs: None
    )
    monkeypatch.setattr(_TexturesManager, "queue_texture", lambda self, *args: None)
    monkeypatch.setattr(Potion, "_projectile", None)
    monkeypatch.setattr(Thrown, "_textures", [])
    return tmp_path


def _components(potion: Potion) -> dict:
    return potion.server._document.__json__()["minecraft:item"]["components"]


def _projectile() -> dict:
    return Potion._projectile.server._document.__json__()["minecraft:entity"]


def test_potion_is_named_after_its_effect_amplifier_and_duration():
    potion = Drinkable("night_vision", 1, 90)
    components = _components(potion)
    assert potion.identifier == "test:base_night_vision_1_90"
    assert potion.texture == "night_vision_base_potion"
    assert components["test:potion_effect"] == {
        "id": "night_vision",
        "amplifier": 1,
        "duration": 1800,
    }


@pytest.mark.parametrize(
    ("amplifier", "duration", "name"),
    [
        (0, 240, "Potion of Burn\\n§9Burn I (04:00)"),
        (1, 5, "Potion of Burn\\n§9Burn II (00:05)"),
        (0, 0, "Potion of Burn\\n§9Burn I"),
        (10, 60, "Potion of Burn\\n§9Burn 11 (01:00)"),
    ],
)
def test_display_name(monkeypatch, amplifier, duration, name):
    names = []
    original = potion_module.ItemDisplayName
    monkeypatch.setattr(
        potion_module,
        "ItemDisplayName",
        lambda value: names.append(value) or original(value=value),
    )
    Drinkable("burn", amplifier, duration)
    assert names == [name]


def test_base_model_is_copied_but_never_overwritten(project):
    model = project / "assets" / "bbmodels" / "potion_model.bbmodel"
    Drinkable("burn", 0, 240)
    assert model.is_file()

    content = model.read_bytes() + b"\n"
    model.write_bytes(content)
    Potion._projectile = None
    _Blockbench._loaded_blockbench_models.clear()
    Drinkable("burn", 1, 240)
    assert model.read_bytes() == content


def test_brew_adds_one_recipe_per_call(monkeypatch):
    recipes = []

    class FakeRecipe:
        def __init__(self, name):
            self.name = name

        def unlock_items(self, items):
            pass

        def recipe(self, source, reagent, result):
            recipes.append((self.name, str(source), reagent, str(result)))

        def queue(self):
            pass

    monkeypatch.setattr(potion_module, "PotionMixingRecipe", FakeRecipe)
    drinkable = Drinkable("recall", 0, 12).brew("minecraft:copper_ingot")
    splash = Splash("recall", 0, 12)
    assert splash.brew("minecraft:gunpowder", drinkable) is splash
    splash.brew("minecraft:redstone", "minecraft:splash_potion")

    assert recipes[0][0] == "brew_base_recall_0_12_1"
    assert "awkward" in recipes[0][1].lower()
    assert recipes[1:] == [
        (
            "brew_splash_recall_0_12_1",
            "test:base_recall_0_12",
            "minecraft:gunpowder",
            "test:splash_recall_0_12",
        ),
        (
            "brew_splash_recall_0_12_2",
            "minecraft:splash_potion",
            "minecraft:redstone",
            "test:splash_recall_0_12",
        ),
    ]


def test_thrown_potions_share_one_projectile():
    splash = Splash("burn", 1, 240, radius=7)
    Lingering("burn", 0, 60)

    entity = _projectile()
    events, groups = entity["events"], entity["component_groups"]
    assert (
        _components(splash)["minecraft:projectile"]["projectile_entity"]
        == "test:potion_projectile<test:splash_burn_1_240>"
    )
    assert groups["test:splash_burn_1_240"] == {
        "minecraft:type_family": {"family": ["burn", "splash"]}
    }
    assert events["test:splash_burn_1_240"] == {
        "add": {"component_groups": ["test:splash_burn_1_240"]},
        "set_property": {
            "test:amplifier": 1,
            "test:duration": 4800,
            "test:radius": 7,
            "test:lifetime": 600,
            "test:texture": 0,
        },
    }
    assert events["test:lingering_burn_0_60"]["set_property"] == {
        "test:amplifier": 0,
        "test:duration": 1200,
        "test:radius": 3,
        "test:lifetime": 600,
        "test:texture": 1,
    }


def test_custom_thrown_type_sets_its_own_values_and_flight():
    class Trap(Thrown):
        type = "trap"
        display = "Trap Potion"
        texture = "{effect}_splash_potion"
        radius = 2
        lifetime = 60
        flight = EntityProjectile(gravity=0.1)

    Splash("burn", 0, 240)
    Trap("burn", 0, 240)

    entity = _projectile()
    assert entity["component_groups"]["test:trap_burn_0_240"] == {
        "minecraft:type_family": {"family": ["burn", "trap"]},
        "minecraft:projectile": {"gravity": 0.1},
    }
    properties = entity["events"]["test:trap_burn_0_240"]["set_property"]
    assert properties["test:radius"] == 2
    assert properties["test:lifetime"] == 1200
    assert properties["test:texture"] == 0
    assert Thrown._textures == ["burn_splash_potion"]
