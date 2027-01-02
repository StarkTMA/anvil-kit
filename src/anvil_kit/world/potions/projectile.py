"""The one projectile entity shared by every thrown potion."""

import shutil
from pathlib import Path

import click
from anvil.api.actors.components import (
    BandwidthValues,
    EntityBodyRotationBlocked,
    EntityCollisionBox,
    EntityConditionalBandwidthOptimization,
    EntityPhysics,
    EntityProjectile,
    EntityPushableByBlock,
    EntityPushableByEntity,
)
from anvil.api.actors.entity import Entity

BASE_MODEL = Path(__file__).parent / "models" / "potion_model.bbmodel"


def create_projectile() -> Entity:
    """Make the projectile, which the first thrown potion queues. Also copies the base
    `potion_model.bbmodel` into the project if it has none, never overwriting an existing one."""
    model = Path("assets") / "bbmodels" / BASE_MODEL.name
    if not model.exists():
        model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(BASE_MODEL, model)
        click.secho(
            f"\r[INFO]: {model} not found. Copied the base potion model there to finish.",
            fg="yellow",
        )

    entity = Entity("potion_projectile")
    server = entity.server.description
    server.config(is_spawnable=False)
    server.add_int_property("amplifier", (0, 255))
    server.add_int_property("duration", (1, 2**31 - 1), default=1)
    server.add_float_property("radius", (0, 256), default=4)
    server.add_int_property("lifetime", (1, 2**31 - 1), default=600)
    server.add_int_property("texture", (0, 2**31 - 1), client_sync=True)
    entity.client.description.animation("potion_model", "face_camera", True)
    entity.client.description.add_geometry("potion_model")

    entity.server.components.add(
        EntityCollisionBox(height=0.25, width=0.25),
        EntityPhysics(),
        EntityPushableByBlock(),
        EntityPushableByEntity(),
        EntityProjectile(
            angle_offset=-20,
            gravity=0.05,
            hit_sound="glass",
            power=0.5,
        ).set_on_hit(douse_fire=True),
        EntityConditionalBandwidthOptimization(
            default_values=BandwidthValues(
                max_optimized_distance=80,
                max_dropped_ticks=10,
                use_motion_prediction_hints=True,
            )
        ),
        EntityBodyRotationBlocked(),
    )
    return entity
