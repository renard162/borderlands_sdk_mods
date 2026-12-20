import time

from mods_base import BoolOption, build_mod, get_pc, hook
from unrealsdk import find_all, find_object, logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Shared constants and global variables
# =====================================================
MOD_NAME = "Quest Loot Aditions"
NM_CLIENT = 3
MISSION_STATUS_COMPLETE = 4
PAWN_DEATH_DEBOUNCE_SECONDS = 10.0

_recent_pawn_deaths: dict[int, float] = {}
_last_error: str | None = None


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
option_badassasaurus_lootsplosion = BoolOption(
    identifier="Badassasaurus Lootsplosion",
    value=True,
    description=(
        "Triggers the lootsplosion from the end of Mr. Torgue's Long Way to the Top "
        "mission every time the Badassasaurus Rex dies, after the mission is completed."
    ),
)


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


option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs boss deaths, mission checks and triggered events to the SDK log.",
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
# Badassasaurus (Long Way to the Top) functions
# =====================================================
def is_badassasaurus_pawn(pawn: UObject) -> bool:
    balance_state = getattr(pawn, "BalanceDefinitionState", None)
    balance = getattr(balance_state, "BalanceDefinition", None)
    if balance is not None and balance._path_name() in BADASSASAURUS_BALANCE_PATHS:
        return True

    archetype = pawn.ObjectArchetype
    return (
        archetype is not None and archetype._path_name() == BADASSASAURUS_ARCHETYPE_PATH
    )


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
    if not option_badassasaurus_lootsplosion.value or not is_badassasaurus_pawn(pawn):
        return

    debug_log(f"Badassasaurus died: {pawn._path_name()}.")

    # The mission triggers its own lootsplosion until it is completed.
    mission_status = get_mission_status(pc, LONG_WAY_TO_THE_TOP_MISSION_PATH)
    if mission_status != MISSION_STATUS_COMPLETE:
        debug_log(f"Ignoring Badassasaurus death; mission status: {mission_status}.")
        return

    trigger_long_way_to_the_top_lootsplosion(pc)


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


@hook("WillowGame.WillowGameInfo:InitGame", Type.POST)
def on_map_loaded(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Runs after the map packages are loaded and before vending machines are spawned.
    set_better_loot_of_the_day(option_better_loot_of_the_day.value)


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _last_error

    _recent_pawn_deaths.clear()
    _last_error = None
    set_better_loot_of_the_day(option_better_loot_of_the_day.value)


def on_disable() -> None:
    global _last_error

    set_better_loot_of_the_day(False)
    _recent_pawn_deaths.clear()
    _last_error = None


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[
        option_badassasaurus_lootsplosion,
        option_better_loot_of_the_day,
        option_debug,
    ],
    hooks=[on_pawn_died, on_map_loaded],
)
