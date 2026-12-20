import time
from copy import copy
from dataclasses import dataclass

from mods_base import (
    BoolOption,
    NestedOption,
    SliderOption,
    build_mod,
    get_pc,
    hook,
)
from unrealsdk import construct_object, find_all, find_object, logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import (
    IGNORE_STRUCT,
    BoundFunction,
    UObject,
    WeakPointer,
    WrappedStruct,
)

# =====================================================
# Shared constants and global variables
# =====================================================
MOD_NAME = "Loot Revival"
NM_CLIENT = 3
MISSION_STATUS_COMPLETE = 4
PAWN_DEATH_DEBOUNCE_SECONDS = 10.0

RARE_WEAPON_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_04_Rare"
ETECH_WEAPON_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_05_VeryRare_Alien"
LEGENDARY_WEAPON_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_06_Legendary"

_recent_pawn_deaths: dict[int, float] = {}
_last_error: str | None = None


# =====================================================
# Loot explosion constants
# =====================================================
# Waves of one Rare weapon plus one E-tech or Legendary weapon, as in the UCP Plus
# Torgue vault. The E-tech waves match the ticks of the four Lootsploder spawners.
LOOT_EXPLOSION_ETECH_POOL_PATHS = (RARE_WEAPON_POOL_PATH, ETECH_WEAPON_POOL_PATH)
LOOT_EXPLOSION_LEGENDARY_POOL_PATHS = (
    RARE_WEAPON_POOL_PATH,
    LEGENDARY_WEAPON_POOL_PATH,
)
LOOT_EXPLOSION_ETECH_WAVES = 20
LOOT_EXPLOSION_SCATTER_RADIUS = 64.0
LOOT_EXPLOSION_SPAWN_VELOCITY = (600.0, 0.0, 300.0)


# =====================================================
# Badassasaurus (Long Way to the Top) constants
# =====================================================
BADASSASAURUS_BALANCE_PATHS = (
    "GD_Iris_Population_TAS.Balance.Iris_PawnBalance_Truckasaurus",
    "GD_Iris_Population_TAS.Balance.Iris_PawnBalance_Truckasaurus_Runable",
)
BADASSASAURUS_ARCHETYPE_PATH = "GD_Truckasaurus.Character.Pawn_Truckasaurus"
LONG_WAY_TO_THE_TOP_MISSION_PATH = "GD_IrisEpisode06.M_IrisEp6_LongWayToTheTop"
LONG_WAY_TO_THE_TOP_LOOTSPLOSION_EVENT_NAME = "Lootsplosion"
LONG_WAY_TO_THE_TOP_LOOTSPLOSION_LEVEL = "Iris_DL1_TAS_Dynamic"


# =====================================================
# Raid boss constants
# =====================================================
HYPERIUS_BALANCE_PATH = "GD_Orchid_Pop_RaidEngineer.PawnBalance_Orchid_RaidEngineer"
HYPERIUS_ARCHETYPE_PATH = "GD_Orchid_RaidEngineer.Character.Pawn_Orchid_RaidEngineer"
HYPERIUS_LEGENDARY_WAVES = 2

MASTER_GEE_BALANCE_PATH = (
    "GD_Orchid_Pop_RaidShaman.Balance.PawnBalance_Orchid_RaidShaman"
)
MASTER_GEE_ARCHETYPE_PATH = "GD_Orchid_RaidShaman.Character.Pawn_Orchid_RaidShaman"
MASTER_GEE_LEGENDARY_WAVES = 2

VERMIVOROUS_BALANCE_PATH = "GD_Population_BugMorph.Balance.PawnBalance_BugMorphRaid"
VERMIVOROUS_ARCHETYPE_PATH = "GD_BugMorphRaid.Character.Pawn_BugMoprhRaid"
VERMIVOROUS_LEGENDARY_WAVES = 5

DEXIDUOUS_BALANCE_PATH = "GD_Sage_Pop_Drifter.Balance.PawnBalance_DrifterRaid"
DEXIDUOUS_ARCHETYPE_PATH = "GD_DrifterRaid.Character.Pawn_DrifterRaid"
DEXIDUOUS_LEGENDARY_WAVES = 5


@dataclass(frozen=True)
class RaidBossLootExplosion:
    option: BoolOption
    balance_path: str
    archetype_path: str
    legendary_waves: int


# =====================================================
# Better Loot Explosion constants and global variables
# =====================================================
LOOTSPLODER_BEHAVIORS_PATH = (
    "GD_Iris_Lootsploder.Character.AIDef_Iris_Lootsploder"
    ":AIBehaviorProviderDefinition_0"
)

# Item pools from UCP Plus "Make the Torgue Vault spawn E-techs"
LOOTSPLODER_SPAWN_POOLS = {
    "Behavior_SpawnItems_75": LOOT_EXPLOSION_ETECH_POOL_PATHS,
    "Behavior_SpawnItems_76": LOOT_EXPLOSION_ETECH_POOL_PATHS,
    "Behavior_SpawnItems_77": LOOT_EXPLOSION_ETECH_POOL_PATHS,
    "Behavior_SpawnItems_78": LOOT_EXPLOSION_ETECH_POOL_PATHS,
    "Behavior_SpawnItems_79": LOOT_EXPLOSION_LEGENDARY_POOL_PATHS,
}

_lootsploder_behaviors_ref: WeakPointer = WeakPointer()
_lootsploder_original_pools: dict[str, list[WrappedStruct]] = {}


# =====================================================
# Loot of the Day constants and global variables
# =====================================================
# Rarity weights from UCP Plus "Better IOTD"
LOOT_OF_THE_DAY_WEIGHTS = {
    "GD_ItemPools_Shop.Misc.Att_IOTD_Weighting_03_Uncommon": 0.0,
    "GD_ItemPools_Shop.Misc.Att_IOTD_Weighting_04_Rare": 0.62,
    "GD_ItemPools_Shop.Misc.Att_IOTD_Weighting_05_VeryRare": 0.35,
    "GD_ItemPools_Shop.Misc.Att_IOTD_Weighting_06_Legendary": 0.03,
}

_loot_of_the_day_original_weights: dict[str, float] = {}


# =====================================================
# Options
# =====================================================
@BoolOption(
    identifier="Better Loot of the Day",
    value=True,
    description=(
        "Makes the vending machine Loot of the Day always Rare or better, "
        "with a higher chance of Very Rare and Legendary items."
    ),
).set_on_change()
def option_better_loot_of_the_day(_opt: BoolOption, new_value: bool) -> None:
    set_better_loot_of_the_day(new_value)


option_badassasaurus_loot_explosion = BoolOption(
    identifier="Badassasaurus Rex",
    value=True,
    description=(
        "Triggers the lootsplosion from the end of Mr. Torgue's Long Way to the Top "
        "mission every time the Badassasaurus Rex dies, after the mission is completed."
    ),
)

option_hyperius_loot_explosion = BoolOption(
    identifier="Hyperius the Invincible",
    value=True,
    description=(
        f"Hyperius drops a loot explosion with {HYPERIUS_LEGENDARY_WAVES} "
        "Legendary waves when killed."
    ),
)

option_master_gee_loot_explosion = BoolOption(
    identifier="Master Gee the Invincible",
    value=True,
    description=(
        f"Master Gee drops a loot explosion with {MASTER_GEE_LEGENDARY_WAVES} "
        "Legendary waves when killed."
    ),
)

option_vermivorous_loot_explosion = BoolOption(
    identifier="Vermivorous the Invincible",
    value=True,
    description=(
        f"Vermivorous drops a loot explosion with {VERMIVOROUS_LEGENDARY_WAVES} "
        "Legendary waves when killed."
    ),
)

option_dexiduous_loot_explosion = BoolOption(
    identifier="Dexiduous the Invincible",
    value=True,
    description=(
        f"Dexiduous drops a loot explosion with {DEXIDUOUS_LEGENDARY_WAVES} "
        "Legendary waves when killed."
    ),
)

option_boss_loot_explosions = NestedOption(
    identifier="Boss Loot Explosions",
    children=[
        option_badassasaurus_loot_explosion,
        option_hyperius_loot_explosion,
        option_master_gee_loot_explosion,
        option_vermivorous_loot_explosion,
        option_dexiduous_loot_explosion,
    ],
    description=(
        "Bosses that drop a loot explosion of Rare weapons and E-techs, "
        "plus waves of guaranteed Legendary or Pearlescent weapons."
    ),
)

option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs boss deaths, mission checks and triggered events to the SDK log.",
)

option_debug_legendary_waves = SliderOption(
    identifier="Debug Legendary Waves",
    value=1,
    min_value=1,
    max_value=50,
    description=(
        "With Debug Logging on, adds this many Legendary waves "
        "to the Badassasaurus lootsplosion."
    ),
)

RAID_BOSS_LOOT_EXPLOSIONS = (
    RaidBossLootExplosion(
        option_hyperius_loot_explosion,
        HYPERIUS_BALANCE_PATH,
        HYPERIUS_ARCHETYPE_PATH,
        HYPERIUS_LEGENDARY_WAVES,
    ),
    RaidBossLootExplosion(
        option_master_gee_loot_explosion,
        MASTER_GEE_BALANCE_PATH,
        MASTER_GEE_ARCHETYPE_PATH,
        MASTER_GEE_LEGENDARY_WAVES,
    ),
    RaidBossLootExplosion(
        option_vermivorous_loot_explosion,
        VERMIVOROUS_BALANCE_PATH,
        VERMIVOROUS_ARCHETYPE_PATH,
        VERMIVOROUS_LEGENDARY_WAVES,
    ),
    RaidBossLootExplosion(
        option_dexiduous_loot_explosion,
        DEXIDUOUS_BALANCE_PATH,
        DEXIDUOUS_ARCHETYPE_PATH,
        DEXIDUOUS_LEGENDARY_WAVES,
    ),
)


# =====================================================
# Logging functions
# =====================================================
def debug_log(message: str) -> None:
    if option_debug.value:
        logging.info(f"[{MOD_NAME}] {message}")


def report_error(message: str) -> None:
    """Avoid repeating the same warning across boss deaths."""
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


def is_duplicate_pawn_death(pawn: UObject) -> bool:
    """Died is dispatched through both WillowAIPawn and WillowPawn for the same death."""
    now = time.monotonic()
    address = pawn._get_address()

    for expired_address in [
        recorded_address
        for recorded_address, death_time in _recent_pawn_deaths.items()
        if now - death_time >= PAWN_DEATH_DEBOUNCE_SECONDS
    ]:
        del _recent_pawn_deaths[expired_address]

    if address in _recent_pawn_deaths:
        return True

    _recent_pawn_deaths[address] = now
    return False


def is_pawn_of(
    pawn: UObject, balance_paths: tuple[str, ...], archetype_path: str
) -> bool:
    balance_state = getattr(pawn, "BalanceDefinitionState", None)
    balance = getattr(balance_state, "BalanceDefinition", None)
    if balance is not None and balance._path_name() in balance_paths:
        return True

    archetype = pawn.ObjectArchetype
    return archetype is not None and archetype._path_name() == archetype_path


# =====================================================
# Mission status functions
# =====================================================
def get_mission_status(pc: UObject, mission_path: str) -> int | None:
    for mission in pc.WorldInfo.GRI.MissionTracker.MissionList:
        definition = mission.MissionDef
        if definition is not None and definition._path_name() == mission_path:
            return int(mission.Status)
    return None


# =====================================================
# Loot of the Day functions
# =====================================================
def set_better_loot_of_the_day(enabled: bool) -> None:
    attributes = {}
    for attribute_path in LOOT_OF_THE_DAY_WEIGHTS:
        try:
            attributes[attribute_path] = find_object(
                "AttributeDefinition", attribute_path
            )
        except ValueError:
            # The shop item pools are only loaded with a map, not at game startup.
            debug_log("Loot of the Day weights not loaded yet, waiting for a map load.")
            return

    for attribute_path, attribute in attributes.items():
        resolver = attribute.ValueResolverChain[0]
        _loot_of_the_day_original_weights.setdefault(
            attribute_path, float(resolver.ConstantValue)
        )
        resolver.ConstantValue = (
            LOOT_OF_THE_DAY_WEIGHTS[attribute_path]
            if enabled
            else _loot_of_the_day_original_weights[attribute_path]
        )

    debug_log(f"Better Loot of the Day: {enabled}.")


# =====================================================
# Loot explosion functions
# =====================================================
def spawn_loot_waves(pawn: UObject, pool_paths: tuple[str, ...], waves: int) -> None:
    pools = [find_object("ItemPoolDefinition", pool_path) for pool_path in pool_paths]

    spawner = construct_object("Behavior_SpawnLootAroundPoint", pawn)
    spawner.ItemPools = pools * waves
    spawner.CircularScatterRadius = LOOT_EXPLOSION_SCATTER_RADIUS
    velocity = spawner.SpawnVelocity
    velocity.X, velocity.Y, velocity.Z = LOOT_EXPLOSION_SPAWN_VELOCITY

    spawner.ApplyBehaviorToContext(pawn, IGNORE_STRUCT, None, None, None, IGNORE_STRUCT)


def spawn_loot_explosion(pawn: UObject, legendary_waves: int) -> None:
    spawn_loot_waves(pawn, LOOT_EXPLOSION_ETECH_POOL_PATHS, LOOT_EXPLOSION_ETECH_WAVES)
    spawn_loot_waves(pawn, LOOT_EXPLOSION_LEGENDARY_POOL_PATHS, legendary_waves)
    debug_log(
        f"Loot explosion with {legendary_waves} Legendary waves "
        f"around {pawn._path_name()}."
    )


# =====================================================
# Better Loot Explosion functions
# =====================================================
def find_lootsploder_behaviors() -> UObject | None:
    global _lootsploder_behaviors_ref

    try:
        behaviors = find_object(
            "AIBehaviorProviderDefinition", LOOTSPLODER_BEHAVIORS_PATH
        )
    except ValueError:
        return None

    # A reloaded definition starts with the vanilla pools again.
    if _lootsploder_behaviors_ref() is not behaviors:
        _lootsploder_behaviors_ref = WeakPointer(behaviors)
        _lootsploder_original_pools.clear()

    return behaviors


def set_lootsploder_spawn_pools(behavior: UObject, pool_paths: tuple[str, ...]) -> None:
    item_pool_list = behavior.ItemPoolList
    item_pool_list.clear()
    for pool_path in pool_paths:
        item_pool_list.emplace_struct(
            ItemPool=find_object("ItemPoolDefinition", pool_path)
        )
        probability = item_pool_list[-1].PoolProbability
        probability.BaseValueConstant = 1.0
        probability.BaseValueScaleConstant = 1.0


def set_better_loot_explosion(enabled: bool) -> None:
    behaviors = find_lootsploder_behaviors()
    if behaviors is None:
        debug_log("Lootsploder not loaded yet, waiting for a map load.")
        return

    for behavior_name, pool_paths in LOOTSPLODER_SPAWN_POOLS.items():
        behavior = find_object(
            "Behavior_SpawnItems", f"{LOOTSPLODER_BEHAVIORS_PATH}.{behavior_name}"
        )
        if behavior_name not in _lootsploder_original_pools:
            _lootsploder_original_pools[behavior_name] = [
                copy(item_pool) for item_pool in behavior.ItemPoolList
            ]

        if enabled:
            set_lootsploder_spawn_pools(behavior, pool_paths)
        else:
            behavior.ItemPoolList = _lootsploder_original_pools[behavior_name]

    debug_log(f"Better Loot Explosion: {enabled}.")


# =====================================================
# Badassasaurus (Long Way to the Top) functions
# =====================================================
def find_long_way_to_the_top_lootsplosion_event() -> UObject | None:
    for event in find_all("SeqEvent_Console"):
        if (
            str(event.ConsoleEventName) == LONG_WAY_TO_THE_TOP_LOOTSPLOSION_EVENT_NAME
            and event._path_name().startswith(LONG_WAY_TO_THE_TOP_LOOTSPLOSION_LEVEL)
        ):
            return event
    return None


def trigger_long_way_to_the_top_lootsplosion(pc: UObject) -> None:
    """Fire the level debug event that runs the mission lootsplosion without the cinematic."""
    event = find_long_way_to_the_top_lootsplosion_event()
    if event is None:
        report_error(
            f"Could not find the {LONG_WAY_TO_THE_TOP_LOOTSPLOSION_LEVEL} lootsplosion event."
        )
        return

    # The event only accepts a player pawn as instigator.
    if pc.Pawn is None:
        report_error("Could not trigger the lootsplosion without a player pawn.")
        return

    activated = event.CheckActivate(pc, pc.Pawn)
    if isinstance(activated, tuple):
        activated = activated[0]

    debug_log(f"Lootsplosion event: {event._path_name()}; activated: {activated}.")


def handle_badassasaurus_death(pawn: UObject, pc: UObject) -> None:
    if not option_badassasaurus_loot_explosion.value or not is_pawn_of(
        pawn, BADASSASAURUS_BALANCE_PATHS, BADASSASAURUS_ARCHETYPE_PATH
    ):
        return

    debug_log(f"Badassasaurus died: {pawn._path_name()}.")

    # The mission triggers its own lootsplosion until it is completed.
    mission_status = get_mission_status(pc, LONG_WAY_TO_THE_TOP_MISSION_PATH)
    if mission_status != MISSION_STATUS_COMPLETE:
        debug_log(f"Ignoring Badassasaurus death; mission status: {mission_status}.")
        return

    trigger_long_way_to_the_top_lootsplosion(pc)

    if option_debug.value:
        legendary_waves = int(option_debug_legendary_waves.value)
        spawn_loot_waves(pawn, LOOT_EXPLOSION_LEGENDARY_POOL_PATHS, legendary_waves)
        debug_log(f"Debug Legendary waves: {legendary_waves}.")


# =====================================================
# Raid boss functions
# =====================================================
def handle_raid_boss_death(pawn: UObject) -> None:
    for raid_boss in RAID_BOSS_LOOT_EXPLOSIONS:
        if raid_boss.option.value and is_pawn_of(
            pawn, (raid_boss.balance_path,), raid_boss.archetype_path
        ):
            debug_log(f"{raid_boss.option.identifier} died: {pawn._path_name()}.")
            spawn_loot_explosion(pawn, raid_boss.legendary_waves)
            return


# =====================================================
# Hooks
# =====================================================
@hook("WillowGame.WillowAIPawn:Died", Type.POST)
@hook("WillowGame.WillowPawn:Died", Type.POST)
def on_pawn_died(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    if is_duplicate_pawn_death(caller):
        return

    pc = get_host_pc()
    if pc is None:
        return

    try:
        handle_badassasaurus_death(caller, pc)
    except Exception as exc:  # noqa: BLE001
        report_error(f"Badassasaurus death handling failed: {exc}")

    try:
        handle_raid_boss_death(caller)
    except Exception as exc:  # noqa: BLE001
        report_error(f"Raid boss death handling failed: {exc}")


@hook("WillowGame.WillowGameInfo:InitGame", Type.POST)
def on_map_loaded(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Runs after the map packages are loaded and before vending machines are spawned.
    set_better_loot_of_the_day(option_better_loot_of_the_day.value)
    set_better_loot_explosion(True)


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _last_error

    _recent_pawn_deaths.clear()
    _last_error = None
    set_better_loot_of_the_day(option_better_loot_of_the_day.value)
    set_better_loot_explosion(True)


def on_disable() -> None:
    global _last_error

    set_better_loot_of_the_day(False)
    set_better_loot_explosion(False)
    _recent_pawn_deaths.clear()
    _last_error = None


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[
        option_better_loot_of_the_day,
        option_boss_loot_explosions,
        option_debug,
        option_debug_legendary_waves,
    ],
    hooks=[on_pawn_died, on_map_loaded],
)
