from dataclasses import dataclass

from mods_base import BoolOption, DropdownOption, build_mod, get_pc, hook
from unrealsdk import find_class, find_object, logging, make_struct
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Target Dummy Selector"
NM_CLIENT = 3
MISSION_STATUS_COMPLETE = 4

# The game only enables the permanent dummy after the last mission of the chain.
MISSION_PATH = "GD_Z1_RockPaperGenocide.M_RockPaperGenocide_Amp"

# Permanent dummy spawner, before and after Sanctuary takes off.
DEN_PATHS = (
    "Sanctuary_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_28",
    "SanctuaryAir_Dynamic.TheWorld:PersistentLevel.PopulationOpportunityDen_28",
)

# Matinee that moves the dummy forward on every spawn, in the same level as the den.
MATINEE_NAME = "Main_Sequence.TargetDummy.SeqAct_Interp_0"
MATINEE_REVERSE_INPUT = 1
RETURN_TIMEOUT_SECONDS = 15.0

SHIELD_MULTIPLIER_PATH = (
    "GD_Balance_HealthAndDamage.AIParameters.Attribute_EnemyShieldMaxValueMultiplier"
)
# With the health multiplier, the shield is so large that the damage is lost to the
# 32-bit float precision, and the game shows no damage numbers.
SHIELD_MULTIPLIER = 1000.0


@dataclass(frozen=True)
class DummyType:
    population_path: str
    balance_path: str
    class_path: str
    behavior_path: str
    has_shield: bool = False


FLESH = "Flesh"
FLESH_DUMMY = DummyType(
    population_path="GD_Population_Psycho.Population.PopDef_TargetDummy_Target",
    balance_path="GD_Population_Psycho.Balance.PawnBalance_TargetDummy_Target",
    class_path="GD_TargetDummy.Character.CharClass_TargetDummy_Target",
    behavior_path=(
        "GD_TargetDummy.Character.CharClass_TargetDummy_Target"
        ":BehaviorProviderDefinition_5"
    ),
)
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
}
DUMMIES = {FLESH: FLESH_DUMMY, **MISSION_DUMMIES}

# All dummies at once: Flesh on the rail and the others standing in the side lanes.
ALL = "All"
# Distance from the lane of the rail to the center of each side lane.
SIDE_LANE_OFFSETS = {"Armor": -336.0, "Shield": 368.0}
# Distance that the rail moves its dummy towards the player.
RAIL_LENGTH = 664.0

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
_pending_selection: str | None = None
_return_elapsed = 0.0
_side_actors: dict[str, WeakPointer] = {}


# =====================================================
# Options
# =====================================================
@DropdownOption(
    identifier="Target Dummy",
    value=ALL,
    choices=[*DUMMIES, ALL],
    description=(
        "Selects the permanent target dummy of Marcus' shooting range. "
        "All places one dummy in each lane. "
        "Only works after completing Rock, Paper, Genocide: Slag Weapons!"
    ),
).set_on_change()
def option_dummy(_opt: DropdownOption, new_value: str) -> None:
    update_dummy(new_value, "option change")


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
    behavior_path = FLESH_DUMMY.behavior_path if enabled else dummy.behavior_path
    behavior = find_object("BehaviorProviderDefinition", behavior_path)

    # The health multiplier is the only attribute here. Mission dummies have none.
    attributes = []
    if enabled:
        flesh_balance = find_object("AIPawnBalanceDefinition", FLESH_DUMMY.balance_path)
        attributes = flesh_balance.PlayThroughs[0].AttributeStartingValues

    ai_class.BehaviorProviderDefinition = behavior
    balance.PlayThroughs[0].AttributeStartingValues = attributes

    if enabled and dummy.has_shield:
        shield_multiplier = find_object("AttributeDefinition", SHIELD_MULTIPLIER_PATH)
        values = balance.PlayThroughs[0].AttributeStartingValues
        values.append(attributes[0])
        values[-1].Attribute = shield_multiplier
        values[-1].BaseValue.BaseValueConstant = SHIELD_MULTIPLIER
        values[-1].BaseValue.BaseValueScaleConstant = 1.0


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


def get_rail_dummy(selection: str) -> DummyType:
    return DUMMIES[FLESH if selection == ALL else selection]


def is_dummy_active(den: UObject, actor: UObject | None, dummy: DummyType) -> bool:
    population = den.PopulationDef
    if population is None or population._path_name() != dummy.population_path:
        return False
    if actor is None:
        return True

    # The game may restore a dummy saved in a previous visit to the map.
    balance = actor.BalanceDefinitionState.BalanceDefinition
    return balance is None or balance._path_name() == dummy.balance_path


def replace_dummy(pc: UObject, den: UObject, selection: str) -> None:
    dummy = get_rail_dummy(selection)
    master = pc.GetWillowGlobals().GetPopulationMaster()
    population = find_object("WillowPopulationDefinition", dummy.population_path)
    master.DestroySpawnedActors(Opportunity=den, bDontSaveActors=True)
    remove_side_dummies()

    restore_mission_dummies()
    if selection in MISSION_DUMMIES:
        set_permanent_behavior(dummy, True)
    den.PopulationDef = population

    # The den spawns a single actor in total, so the count must be cleared.
    den.SpawnData.NumTotalActors = 0
    debug_log(f"Dummy replaced: {selection}; den enabled: {den.IsEnabled}.")

    if selection == ALL:
        spawn_side_dummies(pc, den)


def update_dummy(
    selection: str, reason: str, *, mission_completed: bool = False
) -> None:
    global _pending_selection

    if not _is_enabled:
        return

    if _pending_selection is not None:
        # The dummy is already returning, so only change what replaces it.
        _pending_selection = selection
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

        master = pc.GetWillowGlobals().GetPopulationMaster()
        actor = master.GetActorSpawnedFromOpportunity(Opportunity=den, ActorIndex=0)
        if selection != ALL and _side_actors:
            remove_side_dummies()
            restore_mission_dummies()

        if is_dummy_active(den, actor, get_rail_dummy(selection)):
            if selection == ALL:
                spawn_side_dummies(pc, den)
            return

        matinee = find_matinee(den)
        if actor is None or is_at_start(matinee):
            replace_dummy(pc, den, selection)
        else:
            start_return(matinee, selection)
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

    master = pc.GetWillowGlobals().GetPopulationMaster()
    point = den.SpawnPoints[0]
    for name, offset in SIDE_LANE_OFFSETS.items():
        if get_side_actor(name) is not None:
            continue

        dummy = DUMMIES[name]
        set_permanent_behavior(dummy, True)
        population = find_object("WillowPopulationDefinition", dummy.population_path)
        actor = master.SpawnActor(
            TheFactory=population.ActorArchetypeList[0].SpawnFactory,
            SpawnLocationContextObject=den,
            SpawnLocation=make_struct(
                "Vector",
                X=point.Location.X + offset,
                Y=point.Location.Y - RAIL_LENGTH,
                Z=point.Location.Z,
            ),
            SpawnRotation=point.Rotation,
            GameStage=den.GetGameStage(),
            Rarity=den.GetRarity(),
        )
        if actor is None:
            report_error(f"The {name} dummy could not be spawned.")
            continue

        _side_actors[name] = WeakPointer(actor)
        debug_log(f"Side dummy spawned: {name}; location: {actor.Location}.")

    spawn_side_platforms(den)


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


def remove_side_dummies() -> None:
    for name in list(_side_actors):
        actor = get_side_actor(name)
        if actor is not None:
            actor.Destroy()
            debug_log(f"Side actor removed: {name}.")
    _side_actors.clear()


# =====================================================
# Dummy return functions
# =====================================================
def find_matinee(den: UObject) -> UObject:
    level_path = den._path_name().rpartition(".")[0]
    return find_object("SeqAct_Interp", f"{level_path}.{MATINEE_NAME}")


def is_at_start(matinee: UObject) -> bool:
    return not matinee.bIsPlaying and matinee.Position <= 0


def start_return(matinee: UObject, selection: str) -> None:
    """Move the dummy back. It is replaced when the animation finishes."""
    global _pending_selection, _return_elapsed

    # The movement is relative to the current position, so spawning a new dummy
    # without returning first would move it further forward every time.
    matinee.ForceActivateInput(MATINEE_REVERSE_INPUT)
    _pending_selection = selection
    _return_elapsed = 0.0
    on_return_tick.enable()
    debug_log(f"Returning the dummy before replacing it: {selection}.")


def stop_return() -> None:
    global _pending_selection

    on_return_tick.disable()
    _pending_selection = None
    if not _is_enabled:
        # The mod was disabled during the animation.
        restore_mission_dummies()


def update_return(delta_time: float) -> None:
    global _return_elapsed

    selection = _pending_selection
    pc = get_host_pc()
    den = None if pc is None else find_den(pc)
    if selection is None or pc is None or den is None:
        # The map was left during the animation.
        stop_return()
        return

    if is_at_start(find_matinee(den)):
        stop_return()
        replace_dummy(pc, den, selection)
        return

    _return_elapsed += delta_time
    if _return_elapsed > RETURN_TIMEOUT_SECONDS:
        stop_return()
        report_error("The dummy did not return, so it was not replaced.")


# =====================================================
# Hooks
# =====================================================
# Only enabled while the dummy is returning, so it is not passed to build_mod.
@hook("WillowGame.WillowPlayerController:PlayerTick", Type.POST)
def on_return_tick(
    _caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    try:
        update_return(params.DeltaTime)
    except Exception as exc:  # noqa: BLE001
        stop_return()
        report_error(f"Dummy return failed: {exc}")


@hook("WillowGame.WillowGameInfo:InitGame", Type.POST)
def on_map_loaded(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # The next character may still have the missions to do.
    stop_return()
    _side_actors.clear()
    try:
        restore_mission_dummies()
    except Exception as exc:  # noqa: BLE001
        report_error(f"Definition restoration failed: {exc}")


@hook("GearboxFramework.PopulationOpportunity:OnToggle", Type.PRE)
@hook("GearboxFramework.PopulationOpportunity:OnToggle", Type.POST)
def on_den_toggled(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Runs before the den is enabled, so the first dummy is already the selected one,
    # and after it, as the side dummies are only spawned with the den enabled.
    if caller._path_name() in DEN_PATHS:
        update_dummy(option_dummy.value, "den toggled")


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
        update_dummy(option_dummy.value, "mission completed", mission_completed=True)


@hook("WillowGame.WillowHUD:CreateWeaponScopeMovie", Type.POST)
def on_map_ready(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_dummy(option_dummy.value, "gameplay HUD initialized")


@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST)
def on_save_game(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_dummy(option_dummy.value, "game saved")


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _is_enabled, _last_error

    _is_enabled = True
    _last_error = None
    update_dummy(option_dummy.value, "mod enabled")


def on_disable() -> None:
    global _is_enabled, _last_error

    update_dummy(FLESH, "mod disabled")
    _is_enabled = False
    _last_error = None
    if _pending_selection is not None:
        # The definitions are restored when the dummy finishes returning.
        return

    try:
        restore_mission_dummies()
    except Exception as exc:  # noqa: BLE001
        report_error(f"Definition restoration failed: {exc}")


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[option_dummy, option_debug],
    hooks=[
        on_map_loaded,
        on_den_toggled,
        on_mission_status_changed,
        on_map_ready,
        on_save_game,
    ],
)
