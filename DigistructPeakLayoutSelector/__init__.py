from mods_base import (
    BoolOption,
    DropdownOption,
    HiddenOption,
    ObjectFlags,
    build_mod,
    get_pc,
    hook,
)
from ui_utils import TrainingBox
from unrealsdk import construct_object, find_enum, find_object, logging, make_struct
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Digistruct Peak Layout Selector"
CURRENT_GAME_LEVEL_PATH = (
    "TESTINGZONE_COMBAT.TheWorld:PersistentLevel.Main_Sequence.SeqVar_Float_0"
)
REPEATABLE_MISSION_PATH = "GD_Lobelia_TestingZone.M_TestingZoneRepeatable"
MISSION_PATHS = (
    "GD_Lobelia_TestingZone.M_TestingZone",
    REPEATABLE_MISSION_PATH,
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

PURPLE_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_05_VeryRare"
GEMSTONE_POOL_PATH = "GD_Aster_ItemPools.WeaponPools.Pool_Weapons_04_Gemstone"
ETECH_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_05_VeryRare_Alien"
# Weapon choices of each short layout: NVHM first, then TVHM and UVHM.
SHORT_POOL_PATHS = {
    "OP 0 (Short)": (
        (PURPLE_POOL_PATH, PURPLE_POOL_PATH),
        (PURPLE_POOL_PATH, GEMSTONE_POOL_PATH),
    ),
    "OP 1 (Short)": (
        (PURPLE_POOL_PATH, ETECH_POOL_PATH),
        (GEMSTONE_POOL_PATH, ETECH_POOL_PATH),
    ),
    "OP 2 (Short)": (
        (ETECH_POOL_PATH, ETECH_POOL_PATH),
        (ETECH_POOL_PATH, ETECH_POOL_PATH),
    ),
}
# This pool also drops pearlescent weapons, so it is only used as a template.
LEGENDARY_POOL_PATH = "GD_Itempools.WeaponPools.Pool_Weapons_All_06_Legendary"
# Legendary weapons only, with the weights of the pool above.
LEGENDARY_POOL_WEIGHTS = {
    "GD_Itempools.WeaponPools.Pool_Weapons_Pistols_06_Legendary": 100.0,
    "GD_Itempools.WeaponPools.Pool_Weapons_AssaultRifles_06_Legendary": 80.0,
    "GD_Itempools.WeaponPools.Pool_Weapons_SMG_06_Legendary": 80.0,
    "GD_Itempools.WeaponPools.Pool_Weapons_Shotguns_06_Legendary": 80.0,
    "GD_Itempools.WeaponPools.Pool_Weapons_SniperRifles_06_Legendary": 55.0,
    "GD_Itempools.WeaponPools.Pool_Weapons_Launchers_06_Legendary": 20.0,
}
# Every pearlescent weapon, but the pool is empty below level 62.
PEARL_POOL_PATH = (
    "GD_Lobelia_Itempools.WeaponPools.Pool_Lobelia_Pearlescent_Weapons_All"
)

# Currency and base amount of each playthrough; the last one is UVHM.
CURRENCY_REWARDS = (
    ("CURRENCY_Eridium", 2),
    ("CURRENCY_Eridium", 4),
    ("CURRENCY_SeraphCrystals", 1),
)
REWARD_VALUE_FIELDS = (
    "BaseValueConstant",
    "BaseValueAttribute",
    "InitializationDefinition",
    "BaseValueScaleConstant",
)

# The layout only changes without an active mission, so the last applied one tells
# how the current run started, even if the option is changed during the mission.
_is_progressive_run = False

# Path of the Digistruct Peak mission in progress, if any.
_mission_in_progress: str | None = None

_last_layout_status = ""
_last_reward_status = ""

_applied_layout: str | None = None

# Reward of the repeatable mission before being changed, if it is changed.
_original_reward: dict[str, object] | None = None

# True while a mission screen draws the reward icons of the repeatable mission.
_is_drawing_reward = False

# Pools created by the mod, as {source pool path: pool}.
_custom_pools: dict[str, UObject] = {}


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


@BoolOption(
    identifier="Progressive Rewards",
    value=True,
    description=(
        "The repeatable mission offers better weapons, and more Eridium or Seraph "
        "Crystals instead of money, on higher layouts. "
        "Applies to Progressive and to selected layouts. "
        "Changes apply after the active mission ends."
    ),
).set_on_change()
def option_progressive_rewards(_opt: BoolOption, new_value: bool) -> None:
    if update_layout(option_layout.value, new_value):
        show_warning(
            "The rewards cannot be changed right now. "
            "If a Digistruct Peak mission is active, complete or fail it. "
            "The change will be applied on the next save when possible."
        )


# Completed progressive runs, as {save GUID: {playthrough: layout index}}.
option_progressive_progress: HiddenOption[dict[str, dict[str, int]]] = HiddenOption(
    "progressive_progress", {}
)

option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs layout, mission, reward and Progressive changes to the SDK log.",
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


def log_reward(message: str, is_error: bool = False) -> None:
    """Log changes in the reward status without repeating them on every save."""
    global _last_reward_status

    if message == _last_reward_status:
        return
    if is_error:
        logging.warning(f"[{MOD_NAME}] {message}")
    elif option_debug.value:
        debug_log(message)
    else:
        return
    _last_reward_status = message


# =====================================================
# Mission status functions
# =====================================================
def update_layout(layout: str, has_rewards: bool | None = None) -> bool:
    """Return True if an existing layout cannot be changed, False otherwise."""
    global _applied_layout, _is_progressive_run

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
        _applied_layout = applied_layout
        debug_layout(f"Layout applied: {applied_layout}; option: {layout}.")
        # Rerolls read the mission reward, so keep it until the last one is received.
        if not is_reward_pending():
            update_rewards(applied_layout, has_rewards)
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
# Progressive rewards functions
# =====================================================
def is_reward_pending() -> bool:
    """Return True if the reward of the last repeatable run was not received yet."""
    pc = get_pc()
    playthrough = pc.MissionPlaythroughs[int(pc.GetCurrentPlaythrough())]
    return any(
        mission.bNeedsRewards
        for mission in playthrough.MissionList
        if mission.MissionDef is not None
        and mission.MissionDef._path_name() == REPEATABLE_MISSION_PATH
    )


def create_pool(entries: list[WrappedStruct]) -> UObject:
    """Create a weapon pool without a minimum level, kept loaded between maps."""
    # The game crashes if an object is created without an outer package.
    pool = construct_object(
        "ItemPoolDefinition",
        find_object("Package", "Transient"),
        template_obj=find_object("ItemPoolDefinition", LEGENDARY_POOL_PATH),
    )
    pool.ObjectFlags |= ObjectFlags.KEEP_ALIVE
    pool.MinGameStageRequirement = None
    pool.BalancedItems = entries
    return pool


def get_legendary_pool() -> UObject:
    if LEGENDARY_POOL_PATH not in _custom_pools:
        entries = [
            make_struct(
                "BalancedInventoryData",
                ItmPoolDefinition=find_object("ItemPoolDefinition", path),
                Probability=make_struct(
                    "AttributeInitializationData",
                    BaseValueConstant=weight,
                    BaseValueScaleConstant=1.0,
                ),
                bDropOnDeath=True,
            )
            for path, weight in LEGENDARY_POOL_WEIGHTS.items()
        ]
        _custom_pools[LEGENDARY_POOL_PATH] = create_pool(entries)
    return _custom_pools[LEGENDARY_POOL_PATH]


def get_pearl_pool() -> UObject:
    if PEARL_POOL_PATH not in _custom_pools:
        source = find_object("CrossDLCItemPoolDefinition", PEARL_POOL_PATH)
        # Weapons of a DLC that is not installed have no definition.
        entries = [
            entry
            for entry in source.BalancedItems
            if entry.InvBalanceDefinition is not None
        ]
        if not entries:
            raise RuntimeError("no pearlescent weapon is available")
        # The mission screen shows the icon of the first weapon: use a pistol, as in
        # the other pools. The order does not change the odds.
        entries.sort(
            key=lambda entry: ".Pistol." not in entry.InvBalanceDefinition._path_name()
        )
        _custom_pools[PEARL_POOL_PATH] = create_pool(entries)
    return _custom_pools[PEARL_POOL_PATH]


def get_reward_pools(layout: str) -> list[UObject]:
    """Return one pool per reward choice; the game rolls each entry separately."""
    if layout in SHORT_POOL_PATHS:
        is_normal_mode = int(get_pc().GetCurrentPlaythrough()) == 0
        paths = SHORT_POOL_PATHS[layout][0 if is_normal_mode else 1]
        return [find_object("ItemPoolDefinition", path) for path in paths]
    pool = get_legendary_pool() if "(Partial)" in layout else get_pearl_pool()
    return [pool, pool]


def set_reward_value(value: WrappedStruct, fields: tuple[object, ...]) -> None:
    for name, field in zip(REWARD_VALUE_FIELDS, fields, strict=True):
        setattr(value, name, field)


def get_reward_value(value: WrappedStruct) -> tuple[object, ...]:
    return tuple(getattr(value, name) for name in REWARD_VALUE_FIELDS)


def apply_rewards(layout: str) -> None:
    """Replace the weapons and the money of the reward, keeping the experience."""
    global _original_reward

    # Get everything that may be missing before changing the reward.
    pools = get_reward_pools(layout)
    playthrough = int(get_pc().GetCurrentPlaythrough())
    currency_name, amount = CURRENCY_REWARDS[
        min(playthrough, len(CURRENCY_REWARDS) - 1)
    ]
    currency = getattr(find_enum("ECurrencyType"), currency_name)
    amount *= (list(LAYOUT_VALUES).index(layout) + 1) ** 2

    reward = find_object("MissionDefinition", REPEATABLE_MISSION_PATH).Reward
    if _original_reward is None:
        _original_reward = {
            "pools": list(reward.RewardItemPools),
            "items": list(reward.RewardItems),
            "currency": reward.CurrencyRewardType,
            "amount": get_reward_value(reward.OtherCurrencyReward),
            "money": get_reward_value(reward.CreditRewardMultiplier),
        }

    reward.RewardItemPools = pools
    reward.RewardItems = []
    reward.CurrencyRewardType = currency
    set_reward_value(reward.OtherCurrencyReward, (float(amount), None, None, 1.0))
    set_reward_value(reward.CreditRewardMultiplier, (0.0, None, None, 1.0))
    log_reward(f"Rewards applied: {layout}; {amount} {currency_name}.")


def restore_rewards() -> None:
    global _original_reward

    if _original_reward is None:
        return
    reward = find_object("MissionDefinition", REPEATABLE_MISSION_PATH).Reward
    reward.RewardItemPools = _original_reward["pools"]
    reward.RewardItems = _original_reward["items"]
    reward.CurrencyRewardType = _original_reward["currency"]
    set_reward_value(reward.OtherCurrencyReward, _original_reward["amount"])
    set_reward_value(reward.CreditRewardMultiplier, _original_reward["money"])
    _original_reward = None
    log_reward("Original rewards restored.")


def update_rewards(layout: str, has_rewards: bool | None = None) -> None:
    """Apply the rewards of a layout, or the original ones if disabled or failed."""
    if has_rewards is None:
        has_rewards = option_progressive_rewards.value
    error = None
    try:
        if has_rewards:
            apply_rewards(layout)
            return
    except Exception as exc:  # noqa: BLE001
        error = exc
    try:
        restore_rewards()
    except Exception as exc:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] Reward restoration failed: {exc}")
    if error is not None:
        log_reward(f"Original rewards kept, update failed: {error}", is_error=True)


# =====================================================
# Interface functions
# =====================================================
def show_pearl_icon(icon: UObject, rarity: int) -> None:
    """Draw a reward icon in cyan if the color of its rarity is transparent."""
    game_globals = get_pc().GetWillowGlobals().GetGlobalsDefinition()
    if game_globals.GetRarityColorForLevel(rarity).A > 0:
        return
    cyan = make_struct("LinearColor", R=0.0, G=1.0, B=1.0, A=1.0)
    icon.SetColorTransform(make_struct("ASColorTransform", Multiply=cyan))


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
        # A reward that was never received may have delayed the one of this run.
        if (
            _mission_in_progress is None
            and mission == REPEATABLE_MISSION_PATH
            and _applied_layout is not None
        ):
            update_rewards(_applied_layout)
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


@hook("WillowGame.WillowPlayerController:MissionRewardsReceived", Type.POST)
def on_mission_rewards_received(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    if params.Mission is None or caller != get_pc():
        return
    if params.Mission._path_name() == REPEATABLE_MISSION_PATH:
        update_layout(option_layout.value)


@hook("WillowGame.QuestAcceptGFxMovie:SetRewardCard")
@hook("WillowGame.StatusMenuExGFxMovie:SetRewardCard")
def on_reward_card_start(
    _caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    global _is_drawing_reward

    mission = params.MissionDef
    _is_drawing_reward = (
        mission is not None and mission._path_name() == REPEATABLE_MISSION_PATH
    )


@hook("WillowGame.QuestAcceptGFxMovie:SetInnerReward", Type.POST)
@hook("WillowGame.StatusMenuExGFxMovie:SetInnerReward", Type.POST)
def on_reward_icon_drawn(
    _caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    if not _is_drawing_reward or params.InnerRewardClip is None:
        return
    try:
        show_pearl_icon(params.InnerRewardClip, int(params.Presentation.Rarity))
    except Exception as exc:  # noqa: BLE001
        log_reward(f"Reward icon not changed: {exc}", is_error=True)


def on_enable() -> None:
    update_layout(option_layout.value)


def on_disable() -> None:
    try:
        restore_rewards()
    except Exception as exc:  # noqa: BLE001
        logging.warning(f"[{MOD_NAME}] Reward restoration failed: {exc}")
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
    options=[
        option_layout,
        option_progressive_rewards,
        option_progressive_progress,
        option_debug,
    ],
    hooks=[
        on_session_or_save,
        on_mission_status_changed,
        on_mission_rewards_received,
        on_reward_card_start,
        on_reward_icon_drawn,
    ],
)
