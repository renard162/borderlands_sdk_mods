from mods_base import DropdownOption, build_mod, get_pc, hook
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
INACTIVE_MISSION_STATUSES = frozenset({0, 4, 5})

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


# =====================================================
# Options
# =====================================================
@DropdownOption(
    identifier="Peak Layout",
    value=list(LAYOUT_VALUES)[-1],
    choices=list(LAYOUT_VALUES),
    description=(
        "Selects the Digistruct Peak course independently of the actual OP level. "
        "Changes made during an active mission take effect on the next save "
        "after the mission is completed or failed."
    ),
).set_on_change()
def option_layout(_opt: DropdownOption, new_value: str) -> None:
    if update_layout(new_value):
        show_warning(
            "The selected layout cannot be applied right now. "
            "If a Digistruct Peak mission is active, complete or fail it. "
            "The layout will be applied on the next save when possible."
        )


# =====================================================
# Mission status functions
# =====================================================
def update_layout(layout: str) -> bool:
    """Return True if an existing layout cannot be changed, False otherwise."""
    try:
        obj = find_object("SeqVar_Float", CURRENT_GAME_LEVEL_PATH)
    except ValueError:
        # The Kismet object is not loaded outside Digistruct Peak.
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
            return True
        if not all(statuses[path] in INACTIVE_MISSION_STATUSES for path in MISSION_PATHS):
            return True

        apply_layout(obj, layout)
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
    options=[option_layout],
    hooks=[on_session_or_save],
)
