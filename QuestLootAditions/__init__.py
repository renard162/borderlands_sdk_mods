import time

from mods_base import BoolOption, build_mod, get_pc, hook
from unrealsdk import find_all, logging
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


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _last_error

    _recent_pawn_deaths.clear()
    _last_error = None


def on_disable() -> None:
    global _last_error

    _recent_pawn_deaths.clear()
    _last_error = None


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[option_badassasaurus_lootsplosion, option_debug],
    hooks=[on_pawn_died],
)
