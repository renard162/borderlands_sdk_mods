from mods_base import (
    BoolOption,
    DropdownOption,
    HiddenOption,
    build_mod,
    get_pc,
    hook,
)
from ui_utils import TrainingBox
from unrealsdk import find_object, logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Digistruct Peak Layout Selector"
CURRENT_GAME_LEVEL_PATH = (
    "TESTINGZONE_COMBAT.TheWorld:PersistentLevel.Main_Sequence.SeqVar_Float_0"
)
MISSION_PATHS = (
    "GD_Lobelia_TestingZone.M_TestingZone",
    "GD_Lobelia_TestingZone.M_TestingZoneRepeatable",
)
MISSION_STATUS_COMPLETE = 4
INACTIVE_MISSION_STATUSES = frozenset({0, 4, 5})
MISSION_STATUS_NAMES = (
    "Not Started",
    "Active",
    "Required Objectives Complete",
    "Ready To Turn In",
    "Complete",
    "Failed",
)

PROGRESSIVE_LAYOUT = "Progressive"

LAYOUT_VALUES = {
    "OP 0 (Short)": 72.0,
    "OP 1 (Short)": 73.0,
    "OP 2 (Short)": 74.0,
    "OP 3 (Partial)": 75.0,
    "OP 4 (Partial)": 76.0,
    "OP 5 (Complete)": 77.0,
    "OP 6 (Complete)": 78.0,
    "OP 7 (Complete)": 79.0,
    "OP 8-10 (Complete)": 80.0,
}

# The layout only changes without an active mission, so the last applied one tells
# how the current run started, even if the option is changed during the mission.
_is_progressive_run = False

# Path of the Digistruct Peak mission in progress, if any.
_mission_in_progress: str | None = None

_last_layout_status = ""


# =====================================================
# Options
# =====================================================
@DropdownOption(
    identifier="Peak Layout",
    value=PROGRESSIVE_LAYOUT,
    choices=[PROGRESSIVE_LAYOUT, *LAYOUT_VALUES],
    description=(
        "Progressive starts at OP 0 and advances one layout per completed run. "
        "Runs on a selected layout do not count. "
        "Changes apply after the active mission ends."
    ),
).set_on_change()
def option_layout(_opt: DropdownOption, new_value: str) -> None:
    if update_layout(new_value):
        show_warning(
            "The selected layout cannot be applied right now. "
            "If a Digistruct Peak mission is active, complete or fail it. "
            "The layout will be applied on the next save when possible."
        )


# Completed progressive runs, as {save GUID: {playthrough: layout index}}.
option_progressive_progress: HiddenOption[dict[str, dict[str, int]]] = HiddenOption(
    "progressive_progress", {}
)

option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs layout, mission and Progressive changes to the SDK log.",
)


# =====================================================
# Logging functions
# =====================================================
def debug_log(message: str) -> None:
    if option_debug.value:
        logging.info(f"[{MOD_NAME}] {message}")


def debug_layout(message: str) -> None:
    """Log changes in the layout status without repeating them on every save."""
    global _last_layout_status

    if option_debug.value and message != _last_layout_status:
        debug_log(message)
        _last_layout_status = message


# =====================================================
# Mission status functions
# =====================================================
def update_layout(layout: str) -> bool:
    """Return True if an existing layout cannot be changed, False otherwise."""
    global _is_progressive_run

    try:
        obj = find_object("SeqVar_Float", CURRENT_GAME_LEVEL_PATH)
    except ValueError:
        # The Kismet object is not loaded outside Digistruct Peak.
        debug_layout("Digistruct Peak is not loaded, nothing to apply.")
        return False
    except Exception as exc:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] Object lookup failed: {exc}")
        return True

    if obj is None:
        return False

    try:
        tracker = get_pc().WorldInfo.GRI.MissionTracker
        statuses = {}
        for mission in tracker.MissionList:
            definition = mission.MissionDef
            if definition is None:
                continue
            path = definition._path_name()
            if path in MISSION_PATHS:
                statuses[path] = int(mission.Status)

        if not all(path in statuses for path in MISSION_PATHS):
            debug_layout(f"Layout not applied, mission not found: {statuses}.")
            return True
        if not all(
            statuses[path] in INACTIVE_MISSION_STATUSES for path in MISSION_PATHS
        ):
            debug_layout(f"Layout not applied, mission in progress: {statuses}.")
            return True

        is_progressive = layout == PROGRESSIVE_LAYOUT
        applied_layout = get_progressive_layout() if is_progressive else layout
        apply_layout(obj, applied_layout)
        _is_progressive_run = is_progressive
        debug_layout(f"Layout applied: {applied_layout}; option: {layout}.")
    except Exception as exc:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] Layout update failed: {exc}")
        return True

    return False


# =====================================================
# Layout management functions
# =====================================================
def apply_layout(obj: UObject, layout: str) -> None:
    """Set the logical course selector without changing the actual OP level."""
    obj.FloatValue = LAYOUT_VALUES[layout]


# =====================================================
# Progressive layout functions
# =====================================================
def get_save_file() -> str:
    save_manager = get_pc().GetWillowGlobals().GetWillowSaveGameManager()
    return save_manager.LastLoadedFilePath


def get_progress_key() -> tuple[str, str]:
    """Return the save GUID and the playthrough of the current character."""
    pc = get_pc()
    # A new character may reuse the file name of a deleted one, but never its GUID.
    guid = pc.GetCachedSaveGame().SaveGuid
    parts = (guid.A, guid.B, guid.C, guid.D)
    if not any(parts):
        raise RuntimeError("the current character has no save GUID")
    # The settings are stored as JSON, which only supports string keys.
    save_guid = "".join(f"{part & 0xFFFFFFFF:08X}" for part in parts)
    return save_guid, str(int(pc.GetCurrentPlaythrough()))


def get_progressive_index(save_guid: str, playthrough: str) -> int:
    index = option_progressive_progress.value.get(save_guid, {}).get(playthrough, 0)
    return min(index, len(LAYOUT_VALUES) - 1)


def get_progressive_layout() -> str:
    return list(LAYOUT_VALUES)[get_progressive_index(*get_progress_key())]


def advance_progressive_layout() -> None:
    """Unlock the next layout for the current character and playthrough."""
    save_guid, playthrough = get_progress_key()
    index = get_progressive_index(save_guid, playthrough)
    if index >= len(LAYOUT_VALUES) - 1:
        debug_log(f"Already at the last layout; save: {get_save_file()}.")
        return

    progress = dict(option_progressive_progress.value)
    progress[save_guid] = {**progress.get(save_guid, {}), playthrough: index + 1}
    option_progressive_progress.value = progress
    option_progressive_progress.save()
    debug_log(
        f"Progressive advanced to {get_progressive_layout()}; "
        f"save: {get_save_file()}; playthrough: {playthrough}."
    )


# =====================================================
# Interface functions
# =====================================================
def show_warning(message: str) -> None:
    """Display a native dialog; fall back to the SDK log if no UI is available."""
    try:
        TrainingBox(title=MOD_NAME, message=message).show()
    except Exception:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] {message}")


# =====================================================
# Hooks
# =====================================================
@hook("WillowGame.WillowPlayerController:PostBeginPlay", Type.POST)
@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST)
def on_session_or_save(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_layout(option_layout.value)


@hook("WillowGame.WillowPlayerController:UpdateMissionStatus", Type.POST)
def on_mission_status_changed(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    global _is_progressive_run, _mission_in_progress

    if params.Mission is None or caller != get_pc():
        return
    mission = params.Mission._path_name()
    if mission not in MISSION_PATHS:
        return

    status = int(params.NewMissionStatus)
    debug_log(f"Mission status: {mission}; {MISSION_STATUS_NAMES[status]}.")
    if status not in INACTIVE_MISSION_STATUSES:
        _mission_in_progress = mission
        return

    # The first mission stays complete forever, so only a mission in progress that
    # becomes complete is a finished run, not a status restored from the save.
    is_finished = status == MISSION_STATUS_COMPLETE and mission == _mission_in_progress
    if mission == _mission_in_progress:
        _mission_in_progress = None
    if not is_finished or not _is_progressive_run:
        debug_log(
            f"Run not counted; finished: {is_finished}; "
            f"started as Progressive: {_is_progressive_run}."
        )
        return

    # Count each run only once.
    _is_progressive_run = False
    try:
        advance_progressive_layout()
    except Exception as exc:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] Progressive layout update failed: {exc}")

    # The mission may be accepted again before the next save.
    update_layout(option_layout.value)


def on_enable() -> None:
    update_layout(option_layout.value)


def on_disable() -> None:
    show_warning(
        "Digistruct Peak Layout Selector has been disabled. "
        "The original layout will be restored when you quit and re-enter the game session."
    )


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[option_layout, option_progressive_progress, option_debug],
    hooks=[on_session_or_save, on_mission_status_changed],
)
