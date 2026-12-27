import re
from dataclasses import dataclass

import pytest
from anvil.api.blocks.components import BlockCustomComponent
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
from anvil_kit.world.potions.projectile import add_render_controller
from anvil_kit.world.potions.scaffold import (
    GENERATED_HEADER,
    OUTPUT_DIRECTORY,
    SCRIPTS,
    potion_name,
    write_typescript,
)
from anvil_kit.world.potions.variants import PotionEffect, Thrown


def _potion(key: str, effect_id: int, **values) -> Potion:
    potion = Potion(key=key, title=key.title(), color="#FF8000", **values)
    potion.effect_id = effect_id
    return potion


def _read(tmp_path, name: str) -> str:
    return (tmp_path / OUTPUT_DIRECTORY / name).read_text(encoding="utf-8")


def test_index_lists_each_potion_as_potion_meta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stasis = _potion("stasis", 0)
    stasis.drinkable()
    stasis.splash()
    stasis.lingering()
    magnet = _potion("magnet", 7)
    magnet.drinkable()
    write_typescript([stasis, magnet])

    index = _read(tmp_path, "index.ts")
    assert "NAMESPACE" not in index
    assert (
        'export const stasisPotion: PotionMeta = {\n\tid: "stasis",\n\tcolor: "#ff8000",\n};'
        in index
    )
    assert (
        'export const magnetPotion: PotionMeta = {\n\tid: "magnet",\n\tcolor: "#ff8000",\n};'
        in index
    )
    assert "\t0: stasisPotion,\n\t7: magnetPotion,\n" in index
    assert 'export type PotionKey = "stasis" | "magnet";' in index
    assert "\tstasis: stasisPotion,\n\tmagnet: magnetPotion,\n" in index
    assert "export type PotionEffectBehavior =" in index
    assert "amplifier: 0" not in index
    assert "duration: 0" not in index
    assert "effectId" not in index
    assert "splashRange" not in index
    assert "{{" not in index


def test_runtime_is_split_into_modules_when_all_variants_used(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stasis = _potion("stasis", 0)
    stasis.drinkable()
    stasis.splash()
    stasis.lingering()
    write_typescript([stasis])

    written = sorted(path.name for path in (tmp_path / OUTPUT_DIRECTORY).iterdir())
    assert written == sorted(["index.ts", *(f"{name}.ts" for name in SCRIPTS)])

    index = _read(tmp_path, "index.ts")
    for name in ("drinkable", "lingering", "splash"):
        assert f'from "./{name}";' in index
    assert "registerDrinkable(init);" in index
    assert "subscribeSplash(POTIONS)" in index
    assert "subscribeLingering(POTIONS)" in index
    assert 'export { splash } from "./splash";' in index

    drinkable = _read(tmp_path, "drinkable.ts")
    assert "`${getNamespace()}:potion_effect`" in drinkable
    assert "const drinkableComponent: ItemCustomComponent = { onConsume };" in drinkable
    assert "export function registerThrownHandler(" in _read(tmp_path, "potion.ts")
    splash = _read(tmp_path, "splash.ts")
    assert "registerThrownHandler(SPLASH, potions, onSplashHit)" in splash
    assert ":splash_range`" in splash
    assert "excludeTypes: EXCLUDED_TYPES" in splash
    assert (
        "export function splash(\n\tdimension: Dimension,\n\tlocation: Vector3,"
        in splash
    )
    lingering = _read(tmp_path, "lingering.ts")
    assert "registerThrownHandler(LINGERING, potions, addCloud)" in lingering
    assert ":lingering_radius`" in lingering
    assert ":lingering_lifetime`" in lingering
    assert "excludeTypes: EXCLUDED_TYPES" in lingering
    assert "system.clearRun(tickHandle)" in lingering
    for name in ("index", *SCRIPTS):
        content = _read(tmp_path, f"{name}.ts")
        assert 'from "@starktma/minecraft-utils/custom-effects"' in content
        assert "@starktma/minecraft-utils/minecraft" not in content
        assert "effectManager" not in content
        if name != "potion":
            assert "customEffects." in content
    for name in SCRIPTS:
        assert "NAMESPACE" not in _read(tmp_path, f"{name}.ts")


def test_selective_emission_and_stale_cleanup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = tmp_path / OUTPUT_DIRECTORY
    output.mkdir(parents=True)
    # Seed a stale generated file and a user-owned file
    (output / "splash.ts").write_text(GENERATED_HEADER + "// old\n", encoding="utf-8")
    (output / "custom.ts").write_text("// user owned\n", encoding="utf-8")

    only_drinkable = _potion("heal", 0)
    only_drinkable.drinkable()
    write_typescript([only_drinkable])

    written = sorted(path.name for path in output.iterdir())
    assert written == ["custom.ts", "drinkable.ts", "index.ts", "potion.ts"]
    index = _read(tmp_path, "index.ts")
    assert "worldLoad" not in index
    assert 'from "./splash"' not in index
    assert 'from "./lingering"' not in index
    assert "export { splash }" not in index

    # Lingering only: drinkable.ts removed, splash.ts absent, lingering.ts added
    only_lingering = _potion("mist", 0)
    only_lingering.lingering()
    write_typescript([only_lingering])

    written = sorted(path.name for path in output.iterdir())
    assert written == ["custom.ts", "index.ts", "lingering.ts", "potion.ts"]
    index = _read(tmp_path, "index.ts")
    assert "registerDrinkable" not in index
    assert "subscribeSplash" not in index
    assert "subscribeLingering(POTIONS)" in index


def test_every_import_points_at_a_written_module(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stasis = _potion("stasis", 0)
    stasis.drinkable()
    stasis.splash()
    stasis.lingering()
    write_typescript([stasis])

    for path in (tmp_path / OUTPUT_DIRECTORY).iterdir():
        for module in re.findall(r'from "\./(\w+)";', path.read_text(encoding="utf-8")):
            assert (
                path.parent / f"{module}.ts"
            ).is_file(), f"{path.name} imports ./{module}"


def test_rewriting_the_same_index_leaves_the_file_alone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stasis = _potion("stasis", 0)
    stasis.drinkable()
    write_typescript([stasis])
    index = tmp_path / OUTPUT_DIRECTORY / "index.ts"
    first = index.stat().st_mtime_ns
    write_typescript([stasis])
    assert index.stat().st_mtime_ns == first


def test_potion_objects_are_named_after_the_effect():
    assert potion_name(_potion("stasis", 0)) == "stasisPotion"
    assert potion_name(_potion("night_vision", 1)) == "nightVisionPotion"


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
    assert trap.display_name(lev) == "Trap of Levitation\\n§9Levitation I (00:05)"
    assert trap.texture_name(lev) == "levitation_trap_potion"
    assert trap.projectile_slot(lev) is None
    assert trap.script_module() is None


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


def test_queue_all_writes_once_and_registers_catalog(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    writes = []
    catalog_calls = []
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
        potion_module,
        "write_typescript",
        lambda potions: writes.append([p.key for p in potions]),
    )
    monkeypatch.setattr(
        potion_module,
        "add_creative_group",
        lambda name, items, icon=None: catalog_calls.append((name, items, icon)),
    )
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

    items = Potion.queue_all([stasis, recall], catalog_group="Potions Plus")

    assert writes == [["stasis", "recall"]]
    assert len(items) == 7
    assert catalog_calls == [("Potions Plus", items, None)]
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

    # Lingering only (type=2): slot 2 must be lingering texture even with no splash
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

    # Lingering added before Splash: slot 1 must still be splash, slot 2 lingering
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


def test_thrown_variants_set_their_projectile_type():
    events = {}

    class FakeEvent:
        def __init__(self, name):
            self.properties = events.setdefault(name, {})

        def add_property(self, name, value):
            self.properties[name] = value

    class FakeProjectile:
        class server:
            event = FakeEvent

    stasis = _potion("stasis", 3)
    Splash(amplifier=1, range=2.5).setup_projectile(stasis, 1, FakeProjectile)
    Lingering(duration=20, radius=4, lifetime=10).setup_projectile(
        stasis, 2, FakeProjectile
    )

    assert events["stasis_splash_1"] == {
        "duration": 2700,
        "amplifier": 1,
        "type": 1,
        "effect_id": 3,
        "splash_range": 2.5,
    }
    assert events["stasis_lingering_2"] == {
        "duration": 400,
        "amplifier": 0,
        "type": 2,
        "effect_id": 3,
        "lingering_radius": 4,
        "lingering_lifetime": 200,
    }
