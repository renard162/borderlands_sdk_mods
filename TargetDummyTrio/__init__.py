from dataclasses import dataclass

from mods_base import BoolOption, build_mod, get_pc, hook
from unrealsdk import (
    construct_object,
    find_all,
    find_class,
    find_object,
    logging,
    make_struct,
)
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Target Dummy Trio"
NM_CLIENT = 3
MISSION_STATUS_COMPLETE = 4

# The game only enables the permanent dummy after the last mission of the chain.
MISSION_PATH = "GD_Z1_RockPaperGenocide.M_RockPaperGenocide_Amp"

# Permanent dummy spawner, before and after Sanctuary takes off.
DEN_PATHS = (
    "Sanctuary_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_28",
    "SanctuaryAir_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_28",
)

SHIELD_MULTIPLIER_PATH = (
    "GD_Balance_HealthAndDamage.AIParameters.Attribute_EnemyShieldMaxValueMultiplier"
)
# With the health multiplier, the shield is so large that the damage is lost to the
# 32-bit float precision, and the game shows no damage numbers.
SHIELD_MULTIPLIER = 1000.0

EXPERIENCE_MULTIPLIER_PATH = (
    "GD_Balance_Experience.Attributes.Attribute_ExperienceMultiplier"
)


@dataclass(frozen=True)
class DummyType:
    population_path: str
    balance_path: str
    class_path: str
    behavior_path: str
    has_shield: bool = False
    # Original multiplier of the fire damage, for dummies that have one.
    fire_multiplier: float | None = None
    # Replaces the health of the permanent dummy, for a dummy that can be killed.
    health_multiplier: float | None = None


# The original permanent dummy, which is not changed. The others copy its behavior.
FLESH_BALANCE_PATH = "GD_Population_Psycho.Balance.PawnBalance_TargetDummy_Target"
FLESH_CLASS_PATH = "GD_TargetDummy.Character.CharClass_TargetDummy_Target"
FLESH_BEHAVIOR_PATH = f"{FLESH_CLASS_PATH}:BehaviorProviderDefinition_5"
# Dummies used by the missions, which need changes to work as a permanent target.
MISSION_DUMMIES = {
    "Armor": DummyType(
        population_path="GD_Population_Loader.Population.Unique.PopDef_TargetDummyBot",
        balance_path="GD_Population_Loader.Balance.Unique.PawnBalance_TargetDummyBot",
        class_path="GD_TargetDummyBot.Character.CharClass_TargetDummyBot",
        behavior_path=(
            "GD_TargetDummyBot.Character.CharClass_TargetDummyBot"
            ":BehaviorProviderDefinition_84"
        ),
        fire_multiplier=0.25,
    ),
    "Shield": DummyType(
        population_path="GD_Population_Psycho.Population.PopDef_TargetDummy_Shield",
        balance_path="GD_Population_Psycho.Balance.PawnBalance_TargetDummy_Shield",
        class_path="GD_TargetDummy_Shield.Character.CharClass_TargetDummy_Shield",
        behavior_path=(
            "GD_TargetDummy_Shield.Character.CharClass_TargetDummy_Shield"
            ":BehaviorProviderDefinition_5"
        ),
        has_shield=True,
    ),
    "Kill": DummyType(
        population_path="GD_Population_Psycho.Population.PopDef_TargetDummy",
        balance_path="GD_Population_Psycho.Balance.PawnBalance_TargetDummy",
        class_path="GD_TargetDummy.Character.CharClass_TargetDummy",
        behavior_path=(
            "GD_TargetDummy.Character.CharClass_TargetDummy:BehaviorProviderDefinition_5"
        ),
        health_multiplier=0.1,
    ),
}
# Dummy that dies and is replaced, and the key of its body in the side actors.
KILL_DUMMY = "Kill"
KILL_DUMMY_BODY = "Kill body"
# Event sent to the map when the dummy dies. In the mission, it plays a line of Marcus
# and resets the rail. No map has an event with the replacement name.
KILL_EVENT_PATH = (
    "GD_TargetDummy.Death.BodyDeath_TargetDummy"
    ":BehaviorProviderDefinition_6.Behavior_RemoteEvent_61"
)
KILL_EVENT_NAME = "RocksPaper_TargetKilled_Reset"
KILL_EVENT_REPLACEMENT = "TargetDummyTrio_KillDummyDied"
# Distance from the lane of the rail to the center of each side lane.
SIDE_LANE_OFFSETS = {"Armor": -336.0, "Shield": 368.0, KILL_DUMMY: 712.0}
# Distance that the rail moves its dummy towards the player.
RAIL_LENGTH = 664.0
# Time for the game to remove the side dummies.
REMOVAL_TIMEOUT_SECONDS = 1.0

# Pieces of the platform that carries the dummy, in the same level as the den.
PLATFORM_BASE_NAME = "InterpActor_4"
PLATFORM_PROP_NAMES = ("InterpActor_52", "InterpActor_53", "InterpActor_54")
PLATFORM_HOLDER_NAME = "WillowInteractiveObject_1108"
PLATFORM_HOLDER_MESH_PATH = (
    "GD_Z1_RockPaperGenocideData.IO_RockPaperGenocide_TargetHolder"
    ":StaticMeshComponent_8089"
)
# Distance from the dummy to the base of the platform, behind it.
PLATFORM_DISTANCE = 52.0

_is_enabled = False
_last_error: str | None = None
_is_removing = False
_removal_elapsed = 0.0
_last_game_time: float | None = None
_side_actors: dict[str, WeakPointer] = {}
_mortal_behavior = WeakPointer()


# =====================================================
# Options
# =====================================================
option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs target dummy changes to the SDK log.",
)


# =====================================================
# Logging functions
# =====================================================
def debug_log(message: str) -> None:
    if option_debug.value:
        logging.info(f"[{MOD_NAME}] {message}")


def report_error(message: str) -> None:
    """Avoid repeating the same warning on every save."""
    global _last_error

    if message != _last_error:
        logging.warning(f"[{MOD_NAME}] {message}")
        _last_error = message


# =====================================================
# Session functions
# =====================================================
def get_host_pc() -> UObject | None:
    pc = get_pc(possibly_loading=True)
    if pc is None or pc.WorldInfo is None:
        return None

    net_mode = pc.WorldInfo.NetMode
    if getattr(net_mode, "name", None) == "NM_Client" or net_mode == NM_CLIENT:
        return None

    return pc


def is_mission_complete(pc: UObject) -> bool:
    if pc.WorldInfo.GRI is None or pc.WorldInfo.GRI.MissionTracker is None:
        return False

    for mission in pc.WorldInfo.GRI.MissionTracker.MissionList:
        definition = mission.MissionDef
        if definition is not None and definition._path_name() == MISSION_PATH:
            return int(mission.Status) == MISSION_STATUS_COMPLETE
    return False


# =====================================================
# Dummy definition functions
# =====================================================
def set_permanent_behavior(dummy: DummyType, enabled: bool) -> None:
    """Give a mission dummy the health and behavior of the permanent one."""
    ai_class = find_object("AIClassDefinition", dummy.class_path)
    balance = find_object("AIPawnBalanceDefinition", dummy.balance_path)

    # The mission behaviors kill the dummy or move it when it is damaged.
    behavior_path = FLESH_BEHAVIOR_PATH if enabled else dummy.behavior_path
    behavior = find_object("BehaviorProviderDefinition", behavior_path)
    if enabled and dummy.health_multiplier is not None:
        behavior = get_mortal_behavior(behavior)

    # The health multiplier is the only attribute here. Mission dummies have none.
    attributes = []
    if enabled:
        flesh_balance = find_object("AIPawnBalanceDefinition", FLESH_BALANCE_PATH)
        attributes = flesh_balance.PlayThroughs[0].AttributeStartingValues

    ai_class.BehaviorProviderDefinition = behavior
    balance.PlayThroughs[0].AttributeStartingValues = attributes

    if dummy.fire_multiplier is not None:
        set_fire_multiplier(ai_class, None if enabled else dummy.fire_multiplier)

    if enabled and dummy.has_shield:
        shield_multiplier = find_object("AttributeDefinition", SHIELD_MULTIPLIER_PATH)
        values = balance.PlayThroughs[0].AttributeStartingValues
        values.append(attributes[0])
        values[-1].Attribute = shield_multiplier
        values[-1].BaseValue.BaseValueConstant = SHIELD_MULTIPLIER
        values[-1].BaseValue.BaseValueScaleConstant = 1.0

    if dummy.health_multiplier is not None:
        kill_event = find_object("Behavior_RemoteEvent", KILL_EVENT_PATH)
        kill_event.EventName = KILL_EVENT_REPLACEMENT if enabled else KILL_EVENT_NAME

    if enabled and dummy.health_multiplier is not None:
        values = balance.PlayThroughs[0].AttributeStartingValues
        values[0].BaseValue.BaseValueConstant = dummy.health_multiplier
        values[0].BaseValue.BaseValueScaleConstant = 1.0
        # A dummy that is always replaced would be an endless source of experience.
        values.append(attributes[0])
        values[-1].Attribute = find_object(
            "AttributeDefinition", EXPERIENCE_MULTIPLIER_PATH
        )
        values[-1].BaseValue.BaseValueConstant = 0.0
        values[-1].BaseValue.BaseValueScaleConstant = 1.0


def get_mortal_behavior(source: UObject) -> UObject:
    """Copy the permanent behavior without the healing, for a dummy that can die."""
    global _mortal_behavior

    behavior = _mortal_behavior()
    # Ignore a copy from a previous map that is still in memory.
    if behavior is not None and behavior.Outer == source.Outer:
        return behavior

    behavior = construct_object(source.Class, source.Outer, template_obj=source)
    for sequence in behavior.BehaviorSequences:
        for event in sequence.EventData2:
            # The filtered damage event restores all the health on every hit. The other
            # one, without a filter, only plays the pain dialog.
            user_data = event.UserData
            if (
                user_data.EventName == "OnTakeDamage"
                and user_data.FilterObject is not None
            ):
                event.OutputLinks.ArrayIndexAndLength = 0
                debug_log("Healing removed from the behavior of the Kill dummy.")

    _mortal_behavior = WeakPointer(behavior)
    return behavior


def set_fire_multiplier(ai_class: UObject, value: float | None) -> None:
    """Set the fire damage multiplier, or use the neutral one if there is no value."""
    flesh_class = find_object("AIClassDefinition", FLESH_CLASS_PATH)
    neutral = flesh_class.BaseIncendiaryDamageModifiers
    modifiers = ai_class.BaseIncendiaryDamageModifiers
    modifiers.ResistanceToImpact.BaseValueConstant = (
        neutral.ResistanceToImpact.BaseValueConstant if value is None else value
    )
    modifiers.ResistanceToStatusEffect.BaseValueConstant = (
        neutral.ResistanceToStatusEffect.BaseValueConstant if value is None else value
    )


def restore_mission_dummies() -> None:
    """Restore the original definitions, so the missions are not affected."""
    for dummy in MISSION_DUMMIES.values():
        try:
            set_permanent_behavior(dummy, False)
        except ValueError:
            # The definitions are only loaded with Sanctuary.
            continue


# =====================================================
# Dummy spawn functions
# =====================================================
def find_den(pc: UObject) -> UObject | None:
    for den_path in DEN_PATHS:
        try:
            den = find_object("PopulationOpportunityDen", den_path)
        except ValueError:
            continue
        # Ignore a den from a previous map that is still in memory.
        if den.WorldInfo == pc.WorldInfo:
            return den
    return None


def update_dummies(reason: str, *, mission_completed: bool = False) -> None:
    """Request the side dummies, which are spawned when the game is not paused."""
    if not _is_enabled:
        return

    try:
        pc = get_host_pc()
        if pc is None:
            return

        den = find_den(pc)
        if den is None:
            return

        if not mission_completed and not is_mission_complete(pc):
            debug_log(f"Mission not complete, nothing changed ({reason}).")
            return

        start_updates()
    except Exception as exc:  # noqa: BLE001
        report_error(f"Dummy update failed ({reason}): {exc}")


# =====================================================
# Side lane functions
# =====================================================
def get_side_actor(name: str) -> UObject | None:
    reference = _side_actors.get(name)
    actor = None if reference is None else reference()
    return None if actor is None or actor.bDeleteMe else actor


def spawn_side_dummies(pc: UObject, den: UObject) -> None:
    """Spawn the missing side dummies. They do not move, as there is a single rail."""
    if not den.IsEnabled or pc.Pawn is None:
        # The map is still loading. Another hook runs when it is ready.
        return

    body = get_side_actor(KILL_DUMMY_BODY)
    if body is None:
        remove_duplicates(pc)
    else:
        # The search for duplicates is slow, so it is not done on every kill.
        expire_actor(body)
        del _side_actors[KILL_DUMMY_BODY]

    point = den.SpawnPoints[0]
    for name, offset in SIDE_LANE_OFFSETS.items():
        if get_side_actor(name) is not None:
            continue

        dummy = MISSION_DUMMIES[name]
        set_permanent_behavior(dummy, True)
        location = make_struct(
            "Vector",
            X=point.Location.X + offset,
            Y=point.Location.Y - RAIL_LENGTH,
            Z=point.Location.Z,
        )
        actor = spawn_dummy(pc, den, dummy, location, point.Rotation)
        if actor is None:
            report_error(f"The {name} dummy could not be spawned.")
            continue

        _side_actors[name] = WeakPointer(actor)
        disable_actor_saving(pc, actor)
        debug_log(f"Side dummy spawned: {name}; level: {actor.GetExpLevel()}.")

    spawn_side_platforms(den)


def spawn_dummy(
    pc: UObject,
    den: UObject,
    dummy: DummyType,
    location: WrappedStruct,
    rotation: WrappedStruct,
) -> UObject | None:
    master = pc.GetWillowGlobals().GetPopulationMaster()
    population = find_object("WillowPopulationDefinition", dummy.population_path)
    balance = find_object("AIPawnBalanceDefinition", dummy.balance_path)
    flesh_balance = find_object("AIPawnBalanceDefinition", FLESH_BALANCE_PATH)

    # The Armor dummy is two levels above the area, so use the level of the original
    # dummy. It is only read during the spawn, so the change is undone right after it.
    original_level = balance.DefaultExpLevel.BaseValueAttribute
    balance.DefaultExpLevel.BaseValueAttribute = (
        flesh_balance.DefaultExpLevel.BaseValueAttribute
    )
    try:
        return master.SpawnActor(
            TheFactory=population.ActorArchetypeList[0].SpawnFactory,
            SpawnLocationContextObject=den,
            SpawnLocation=location,
            SpawnRotation=rotation,
            GameStage=den.GetGameStage(),
            Rarity=den.GetRarity(),
        )
    finally:
        balance.DefaultExpLevel.BaseValueAttribute = original_level


def disable_actor_saving(pc: UObject, actor: UObject) -> None:
    """Prevent the game from bringing the dummy back when the map is loaded again."""
    master = pc.GetWillowGlobals().GetPopulationMaster()
    for tracker in master.OpportunityList:
        for spawned in tracker.SpawnedActors:
            if spawned.SpawnedActor == actor:
                debug_log(f"Actor saving disabled; previous value: {spawned.bCanSave}.")
                spawned.bCanSave = False


def remove_duplicates(pc: UObject) -> None:
    """Remove side dummies that were not spawned by the mod in this visit to the map."""
    balance_paths = [dummy.balance_path for dummy in MISSION_DUMMIES.values()]
    side_actors = [get_side_actor(name) for name in SIDE_LANE_OFFSETS]
    for pawn in find_all("WillowAIPawn", exact=False):
        if pawn.WorldInfo != pc.WorldInfo or pawn.bDeleteMe or pawn in side_actors:
            continue

        balance = pawn.BalanceDefinitionState.BalanceDefinition
        if balance is not None and balance._path_name() in balance_paths:
            expire_actor(pawn)
            debug_log(f"Duplicated dummy removed: {balance.Name}.")


def expire_actor(actor: UObject) -> None:
    actor.SetHidden(True)
    actor.SetCollision(False, False)
    # The game refuses Destroy for these actors, but removes the expired ones.
    actor.LifeSpan = 0.001


def spawn_side_platforms(den: UObject) -> None:
    """Copy the platform of the rail to the side lanes."""
    level_path = den._path_name().rpartition(".")[0]
    base = find_object("InterpActor", f"{level_path}.{PLATFORM_BASE_NAME}")
    pieces = []
    for name in PLATFORM_PROP_NAMES:
        prop = find_object("InterpActor", f"{level_path}.{name}")
        pieces.append((prop, prop.StaticMeshComponent))
    pieces.append(
        (
            find_object(
                "WillowInteractiveObject", f"{level_path}.{PLATFORM_HOLDER_NAME}"
            ),
            find_object("StaticMeshComponent", PLATFORM_HOLDER_MESH_PATH),
        )
    )

    # The original platform may be anywhere on the rail, so only the distances between
    # its pieces are used.
    base_y = den.SpawnPoints[0].Location.Y - RAIL_LENGTH + PLATFORM_DISTANCE
    offset_y = base_y - base.Location.Y
    for lane, offset_x in SIDE_LANE_OFFSETS.items():
        for source, mesh in pieces:
            key = f"{lane} {source.Name}"
            if get_side_actor(key) is None:
                spawn_platform_piece(den, key, source, mesh, offset_x, offset_y)


def spawn_platform_piece(
    den: UObject,
    key: str,
    source: UObject,
    mesh: UObject,
    offset_x: float,
    offset_y: float,
) -> None:
    location = source.Location
    actor = den.Spawn(
        SpawnClass=find_class("DynamicSMActor_Spawnable"),
        SpawnLocation=make_struct(
            "Vector", X=location.X + offset_x, Y=location.Y + offset_y, Z=location.Z
        ),
        SpawnRotation=source.Rotation,
        bNoCollisionFail=True,
    )
    if actor is None:
        report_error(f"The platform piece could not be spawned: {key}.")
        return

    _side_actors[key] = WeakPointer(actor)
    # The platform is only visual, so it must not block shots or the dummy.
    actor.SetCollision(False, False)
    actor.SetDrawScale(source.DrawScale)
    actor.SetDrawScale3D(source.DrawScale3D)
    actor.SetStaticMesh(
        NewMesh=mesh.StaticMesh,
        NewTranslation=mesh.Translation,
        NewRotation=mesh.Rotation,
        NewScale3D=make_struct(
            "Vector",
            X=mesh.Scale * mesh.Scale3D.X,
            Y=mesh.Scale * mesh.Scale3D.Y,
            Z=mesh.Scale * mesh.Scale3D.Z,
        ),
    )
    debug_log(f"Platform piece spawned: {key}; location: {actor.Location}.")


def update_removal(delta_time: float) -> bool:
    """Remove the side dummies. Return whether it is finished."""
    global _removal_elapsed

    actors = [get_side_actor(name) for name in _side_actors]
    actors = [actor for actor in actors if actor is not None]
    if not actors:
        debug_log("Side dummies removed.")
        return True

    if _removal_elapsed == 0:
        for actor in actors:
            expire_actor(actor)

    _removal_elapsed += delta_time
    if _removal_elapsed < REMOVAL_TIMEOUT_SECONDS:
        return False

    report_error(f"The game did not remove {len(actors)} side actors.")
    return True


# =====================================================
# Update functions
# =====================================================
def start_updates() -> None:
    global _last_game_time

    _last_game_time = None
    on_player_tick.enable()


def stop_updates() -> None:
    global _is_removing

    on_player_tick.disable()
    _is_removing = False


def update_side_dummies(pc: UObject | None) -> None:
    global _last_game_time

    den = None if pc is None else find_den(pc)
    if pc is None or den is None:
        # The map was left, so its actors no longer exist.
        _side_actors.clear()
        stop_updates()
        restore_mission_dummies()
        return

    # The mod menu pauses the game. Actors changed during a pause are not updated on
    # the screen and may keep a wrong scale, so wait for the game time to advance.
    game_time = pc.WorldInfo.TimeSeconds
    delta_time = 0.0 if _last_game_time is None else game_time - _last_game_time
    _last_game_time = game_time
    if delta_time <= 0:
        return

    if _is_removing:
        if not update_removal(delta_time):
            return
        _side_actors.clear()
        restore_mission_dummies()

    stop_updates()
    if _is_enabled:
        spawn_side_dummies(pc, den)


# =====================================================
# Hooks
# =====================================================
# Only enabled while there is something to update, even with the mod disabled, so it is
# not passed to build_mod.
@hook("WillowGame.WillowPlayerController:PlayerTick", Type.POST)
def on_player_tick(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    try:
        pc = get_host_pc()
        if pc is None or caller == pc:
            update_side_dummies(pc)
    except Exception as exc:  # noqa: BLE001
        stop_updates()
        report_error(f"Side dummy update failed: {exc}")


@hook("WillowGame.WillowGameInfo:InitGame", Type.POST)
def on_map_loaded(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # The next character may still have the missions to do.
    stop_updates()
    _side_actors.clear()
    try:
        restore_mission_dummies()
    except Exception as exc:  # noqa: BLE001
        report_error(f"Definition restoration failed: {exc}")


@hook("WillowGame.WillowGameInfo:PostCommitMapChange", Type.POST)
def on_map_changed(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Traveling keeps the same world, so the side actors are not removed with the map.
    stop_updates()
    try:
        for name in _side_actors:
            actor = get_side_actor(name)
            if actor is not None:
                expire_actor(actor)
        debug_log("Map changed, side actors removed.")
        _side_actors.clear()
        restore_mission_dummies()
    except Exception as exc:  # noqa: BLE001
        report_error(f"Map change cleanup failed: {exc}")


@hook("GearboxFramework.PopulationOpportunity:OnToggle", Type.POST)
def on_den_toggled(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # The game enables the original dummy, so the side dummies can be spawned.
    if caller._path_name() in DEN_PATHS:
        update_dummies("den toggled")


@hook("WillowGame.WillowPlayerController:UpdateMissionStatus", Type.POST)
def on_mission_status_changed(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # The game may spawn the permanent dummy before the mission is turned in.
    if (
        int(params.NewMissionStatus) == MISSION_STATUS_COMPLETE
        and params.Mission is not None
        and params.Mission._path_name() == MISSION_PATH
        and caller == get_host_pc()
    ):
        update_dummies("mission completed", mission_completed=True)


@hook("WillowGame.WillowAIPawn:Died", Type.POST)
def on_enemy_died(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # This runs for all enemies of the game, so leave as soon as possible.
    if KILL_DUMMY not in _side_actors or caller != get_side_actor(KILL_DUMMY):
        return

    # The replacement waits for the next updates, so the game can finish the kill.
    _side_actors[KILL_DUMMY_BODY] = _side_actors.pop(KILL_DUMMY)
    update_dummies("dummy killed")


@hook("WillowGame.WillowHUD:CreateWeaponScopeMovie", Type.POST)
def on_map_ready(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_dummies("gameplay HUD initialized")


@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST)
def on_save_game(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_dummies("game saved")


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _is_enabled, _last_error

    _is_enabled = True
    _last_error = None
    update_dummies("mod enabled")


def on_disable() -> None:
    global _is_enabled, _is_removing, _last_error, _removal_elapsed

    _is_enabled = False
    _last_error = None
    if not _is_removing:
        _is_removing = True
        _removal_elapsed = 0.0
    # The definitions are restored when the side dummies are removed.
    start_updates()


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[option_debug],
    hooks=[
        on_map_loaded,
        on_map_changed,
        on_den_toggled,
        on_mission_status_changed,
        on_enemy_died,
        on_map_ready,
        on_save_game,
    ],
)
