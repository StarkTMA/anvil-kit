from dataclasses import dataclass

import pytest
from anvil.api.blocks.components import BlockCustomComponent
from anvil.api.textures import ItemTexturesObject
from anvil.lib.blockbench import _Blockbench
from anvil.lib.jsonmodel import json_field

from anvil_kit.world.potions import (
    Drinkable,
    Lingering,
    Potion,
    PotionEffectParameters,
    PotionVariant,
    Splash,
)
from anvil_kit.world.potions import potion as potion_module
from anvil_kit.world.potions.assets import copy_base_model
from anvil_kit.world.potions.projectile import add_render_controller, create_projectile
from anvil_kit.world.potions.variants import PotionEffect, Thrown


def _potion(key: str, effect_id: int, **values) -> Potion:
    potion = Potion(key=key, title=key.title(), color="#FF8000", **values)
    potion.effect_id = effect_id
    return potion


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"key": "Night Vision"}, "key must be lowercase"),
        ({"color": "orange"}, "color must be a hex colour"),
    ],
)
def test_potion_explains_mistakes(values, message):
    with pytest.raises(ValueError, match=message):
        Potion(**({"key": "stasis", "title": "Stasis", "color": "#FF8000"} | values))


def test_potion_optional_title_and_color():
    potion = Potion(key="night_vision")
    assert potion.title == "Night Vision"
    assert potion.color is None
    with pytest.raises(ValueError, match="color must be a hex colour"):
        Potion(key="night_vision", color="blue")


def test_ranges_must_be_above_zero():
    stasis = _potion("stasis", 0)
    with pytest.raises(ValueError, match=r"splash\(range=...\) must be above 0"):
        stasis.splash(range=0)
    with pytest.raises(ValueError, match=r"lingering\(lifetime=...\) must be above 0"):
        stasis.lingering(lifetime=-1)
    assert stasis.variants == []


def test_arguments_are_keyword_only():
    with pytest.raises(TypeError):
        Potion("stasis", "Stasis", "#FF8000")
    with pytest.raises(TypeError):
        _potion("stasis", 0).drinkable(1)


def test_variants_come_from_the_potion():
    stasis = _potion("stasis", 0)
    drinkable = stasis.drinkable(duration=240)
    strong = stasis.drinkable(amplifier=1, duration=120)
    assert stasis.variants == [drinkable, strong]
    assert drinkable is not strong
    assert strong.numeral == "II"


def test_custom_variant_via_add_and_public_helpers():
    @dataclass(kw_only=True, eq=False)
    class Trap(PotionVariant):
        potion_type = "trap"
        potion_display = "Trap"

    lev = _potion("levitation", 0)
    trap = lev.add(Trap(duration=5))
    assert lev.variants == [trap]
    assert trap.item_name(lev) == "trap_levitation_0_5"
    assert trap.display_name(lev) == "Trap of Levitation\\n§9Levitation I (00:05)"
    assert trap.texture_name(lev) == "levitation_trap_potion"
    assert trap.projectile_slot(lev) is None

    heal = _potion("healing", 1)
    instant = Drinkable(amplifier=1, duration=0)
    assert instant.item_name(heal) == "base_healing_1_0"
    assert instant.display_name(heal) == "Potion of Healing\\n§9Healing II"
    assert instant.effect(heal) == {"id": "healing", "amplifier": 1, "duration": 1}


def test_brewing_needs_the_potions_own_variants():
    stasis, magnet = _potion("stasis", 0), _potion("magnet", 1)
    splash = stasis.splash()
    with pytest.raises(ValueError, match="brewing result isn't one of its variants"):
        magnet.brew(result=splash, reagent="minecraft:redstone")
    with pytest.raises(ValueError, match="brewing source isn't one of its variants"):
        stasis.brew(
            result=splash, reagent="minecraft:redstone", source=magnet.drinkable()
        )


def test_queue_needs_variants_and_a_new_key(monkeypatch):
    monkeypatch.setattr(Potion, "_queued", [_potion("stasis", 0)])
    with pytest.raises(ValueError, match="has no variants"):
        _potion("magnet", 0).queue()
    duplicate = _potion("stasis", 0)
    duplicate.drinkable()
    with pytest.raises(ValueError, match="key 'stasis' is already queued"):
        duplicate.queue()


def test_queue_registers_effect_ids_and_recipes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    recipes = []

    class FakeRecipe:
        def __init__(self, name):
            self.name = name

        def unlock_items(self, items):
            pass

        def recipe(self, source, reagent, result):
            recipes.append((self.name, source, reagent, result))

        def queue(self):
            pass

    monkeypatch.setattr(Potion, "_queued", [])
    monkeypatch.setattr(Potion, "_projectile", "projectile")
    monkeypatch.setattr(potion_module, "copy_base_model", lambda: None)
    monkeypatch.setattr(potion_module, "PotionMixingRecipe", FakeRecipe)
    monkeypatch.setattr(potion_module, "add_render_controller", lambda *args: None)
    monkeypatch.setattr(
        Drinkable,
        "create_item",
        lambda self, potion, index, *rest: f"{potion.key}_{index}",
    )
    monkeypatch.setattr(
        Splash,
        "create_item",
        lambda self, potion, index, *rest: f"{potion.key}_{index}",
    )
    monkeypatch.setattr(
        Lingering,
        "create_item",
        lambda self, potion, index, *rest: f"{potion.key}_{index}",
    )
    monkeypatch.setattr(Thrown, "setup_projectile", lambda *args: None)

    stasis = Potion(key="stasis", title="Stasis", color="#FFC710")
    stasis.drinkable()

    recall = Potion(key="recall", title="Recall", color="#C710FF")
    tier1 = recall.standard(reagent="minecraft:copper_ingot", duration=12)
    recall.upgrade(source=tier1, reagent="minecraft:redstone", amplifier=1, duration=24)

    items = [*stasis.queue(), *recall.queue()]

    assert len(items) == 7
    assert (stasis.effect_id, recall.effect_id) == (0, 1)
    assert len(recipes) == 8
    assert recipes[0][2:] == ("minecraft:copper_ingot", "recall_0")
    assert recipes[1] == (
        "brew_recall_1",
        "recall_0",
        "minecraft:gunpowder",
        "recall_1",
    )
    assert recipes[2] == (
        "brew_recall_2",
        "recall_1",
        "minecraft:dragon_breath",
        "recall_2",
    )
    assert recipes[3] == ("brew_recall_3", "recall_0", "minecraft:redstone", "recall_3")
    assert recipes[4] == ("brew_recall_4", "recall_1", "minecraft:redstone", "recall_4")
    assert recipes[5] == ("brew_recall_5", "recall_2", "minecraft:redstone", "recall_5")
    assert recipes[6] == (
        "brew_recall_6",
        "recall_3",
        "minecraft:gunpowder",
        "recall_4",
    )
    assert recipes[7] == (
        "brew_recall_7",
        "recall_4",
        "minecraft:dragon_breath",
        "recall_5",
    )


def test_drinkable_only_potion_skips_projectile_and_copies_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    created_projectile = []
    monkeypatch.setattr(Potion, "_queued", [])
    monkeypatch.setattr(Potion, "_projectile", None)
    monkeypatch.setattr(
        potion_module,
        "create_projectile",
        lambda: created_projectile.append(True) or "proj",
    )
    monkeypatch.setattr(
        Drinkable,
        "create_item",
        lambda self, potion, index, proj: f"{potion.key}_{index}_{proj}",
    )

    p = Potion(key="calm", title="Calm", color="#00FFAA")
    p.drinkable()
    assert p.queue() == ["calm_0_None"]
    assert created_projectile == []
    assert (tmp_path / "assets" / "bbmodels" / "potion_model.bbmodel").is_file()


def test_render_controller_indexes_by_projectile_type():
    added_textures = []
    recorded_arrays = []

    class FakeRC:
        def set_geometry(self, geo):
            pass

        def texture_array(self, name, textures, query):
            recorded_arrays.append((name, textures))

    class FakeClientDesc:
        def add_texture(self, blockbench, color):
            added_textures.append(color)

        def render_controller(self, name, condition):
            return FakeRC()

    class FakeProjectile:
        class client:
            description = FakeClientDesc()

    add_render_controller(
        FakeProjectile, _potion("mist", 0), {2: "mist_lingering_potion"}
    )
    assert added_textures == ["mist_lingering_potion"]
    assert recorded_arrays == [
        (
            "potion_mist",
            [
                "mist_lingering_potion",
                "mist_lingering_potion",
                "mist_lingering_potion",
            ],
        )
    ]

    added_textures.clear()
    recorded_arrays.clear()

    add_render_controller(
        FakeProjectile,
        _potion("swap", 1),
        {2: "swap_lingering_potion", 1: "swap_splash_potion"},
    )
    assert recorded_arrays[0][1][1] == "swap_splash_potion"
    assert recorded_arrays[0][1][2] == "swap_lingering_potion"


def test_drinkables_share_one_effect_component():
    component = PotionEffect(
        **Drinkable(amplifier=1, duration=240).effect(_potion("stasis", 0))
    )
    assert component.__json__() == {
        "test:potion_effect": {"id": "stasis", "amplifier": 1, "duration": 4800}
    }


def test_effect_parameters_mix_into_other_components():
    class TrapPotionEffect(PotionEffectParameters, BlockCustomComponent):
        identifier = "trap_potion_effect"
        trap_range: float = json_field()

    effect = Drinkable(duration=20).effect(_potion("burn", 0))
    assert TrapPotionEffect(**effect, trap_range=3).__json__() == {
        "test:trap_potion_effect": {
            "id": "burn",
            "amplifier": 0,
            "duration": 400,
            "trap_range": 3,
        }
    }


@pytest.fixture
def projectile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_Blockbench, "_loaded_blockbench_models", {})
    monkeypatch.setattr(
        ItemTexturesObject, "add_icon", lambda self, *args, **kwargs: None
    )
    copy_base_model()
    return create_projectile()


def test_thrown_variants_set_projectile_properties(projectile):
    stasis = _potion("stasis", 3)
    Splash(amplifier=1, range=2.5).setup_projectile(stasis, 1, projectile)
    Lingering(duration=20, radius=4, lifetime=10).setup_projectile(
        stasis, 2, projectile
    )

    entity = projectile.server._document.__json__()["minecraft:entity"]
    events = entity["events"]
    groups = entity["component_groups"]

    assert "test:effect_stasis" not in groups
    assert events["test:stasis_splash_1"]["set_property"] == {
        "test:duration": 2700,
        "test:amplifier": 1,
        "test:type": 1,
        "test:effect_id": 3,
        "test:splash_range": 2.5,
    }
    assert events["test:stasis_lingering_2"]["set_property"] == {
        "test:duration": 400,
        "test:amplifier": 0,
        "test:type": 2,
        "test:effect_id": 3,
        "test:lingering_radius": 4,
        "test:lingering_lifetime": 200,
    }


def test_thrown_item_projectile_event_matches_entity_event(projectile):
    stasis = _potion("stasis", 0)
    splash = Splash()
    lingering = Lingering()

    splash_item = splash.create_item(stasis, 1, projectile)
    splash.setup_projectile(stasis, 1, projectile)
    lingering_item = lingering.create_item(stasis, 2, projectile)
    lingering.setup_projectile(stasis, 2, projectile)

    events = projectile.server._document.__json__()["minecraft:entity"]["events"]
    splash_entity = splash_item.server._document.__json__()["minecraft:item"][
        "components"
    ]["minecraft:projectile"]["projectile_entity"]
    lingering_entity = lingering_item.server._document.__json__()["minecraft:item"][
        "components"
    ]["minecraft:projectile"]["projectile_entity"]

    assert splash_entity == "test:potion_projectile<test:stasis_splash_1>"
    assert "test:stasis_splash_1" in events
    assert lingering_entity == "test:potion_projectile<test:stasis_lingering_2>"
    assert "test:stasis_lingering_2" in events
