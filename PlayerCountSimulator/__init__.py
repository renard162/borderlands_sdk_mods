from mods_base import BoolOption, SliderOption, build_mod, get_pc, hook
from unrealsdk import find_object, logging
from unrealsdk.hooks import Type, add_hook, remove_hook
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Player Count Simulator"
AUTOMATIC = 1
MAX_PLAYER_COUNT = 4
SESSION_HOOK_IDENTIFIER = "PlayerCountSimulator.Session"
GAME_INFO_CLASSES = (
    "WillowGame.WillowCoopGameInfo",
    "WillowGame.WillowGameInfo",
    "GearboxFramework.GearboxGameInfo",
    "Engine.GameInfo",
)

_session_hooks: list[tuple[str, Type]] = []
_overridden_game_path: str | None = None
_last_session_status: str | None = None
_last_error: str | None = None


# =====================================================
# Options
# =====================================================
@SliderOption(
    identifier="Simulated Player Count",
    display_name="Player Count",
    value=4,
    min_value=1,
    max_value=4,
    step=1,
    is_integer=True,
    description=(
        "Simulates the selected player count using the game's native multiplayer scaling. "
        "1 = Automatic; 2-4 = simulated player count. "
        "Automatic leaves the actual player count under the game's control."
    ),
).set_on_change()
def option_player_count(_opt: SliderOption, new_value: float) -> None:
    update_player_count(new_value, "option change")


option_debug = BoolOption(
    identifier="Debug Logging",
    value=False,
    description="Logs session events, player count changes and restoration to the SDK log.",
)


# =====================================================
# Logging functions
# =====================================================
def debug_log(message: str) -> None:
    if option_debug.value:
        logging.info(f"[{MOD_NAME}] {message}")


def debug_session(message: str) -> None:
    """Log changes in session availability without flooding the SDK log."""
    global _last_session_status

    if option_debug.value and message != _last_session_status:
        debug_log(message)
        _last_session_status = message


def report_error(message: str) -> None:
    """Avoid repeating the same warning across session events."""
    global _last_error

    if message != _last_error:
        logging.warning(f"[{MOD_NAME}] {message}")
        _last_error = message


# =====================================================
# Session management functions
# =====================================================
def get_session() -> tuple[UObject, int] | None:
    """Return the active host game info and actual player count, if available."""
    pc = get_pc()
    if pc is None or pc.WorldInfo is None:
        debug_session("Waiting for the local player controller and world.")
        return None

    world = pc.WorldInfo
    game = world.Game

    # Game is unavailable on remote clients. Do not modify the frontend.
    if game is None:
        debug_session("No authoritative game info available.")
        return None

    game_class = game.Class._path_name()
    if game_class != "WillowGame.WillowCoopGameInfo":
        debug_session(f"Ignoring game class: {game_class}.")
        return None

    gri = world.GRI
    if gri is None or pc.PlayerReplicationInfo is None:
        debug_session("Waiting for player replication info.")
        return None

    # Read the connected players independently of the simulated NumPlayers.
    players = [
        pri
        for pri in gri.PRIArray
        if pri is not None
        and not getattr(pri, "bOnlySpectator", False)
        and not getattr(pri, "bIsInactive", False)
    ]
    if not players:
        debug_session("Waiting for connected players.")
        return None

    debug_session(f"Active session: {game._path_name()}.")
    return game, len(players)


# =====================================================
# Player count management functions
# =====================================================
def set_player_count(game: UObject, count: int) -> None:
    """Write both counters; balance attributes read EffectiveNumPlayers."""
    count = min(count, MAX_PLAYER_COUNT)
    game.NumPlayers = count
    game.EffectiveNumPlayers = count


def update_player_count(selection: float, reason: str) -> None:
    """Apply the selected minimum player count to the current game instance."""
    global _overridden_game_path, _last_error

    requested_count = max(1, min(MAX_PLAYER_COUNT, int(selection)))

    debug_log(f"Event: {reason}; requested count: {requested_count}.")

    if requested_count == AUTOMATIC and _overridden_game_path is None:
        return

    try:
        session = get_session()
        if session is None:
            return

        game, actual_count = session
        game_path = game._path_name()
        current_count = int(game.NumPlayers)
        current_effective = int(game.EffectiveNumPlayers)

        if _overridden_game_path is not None and _overridden_game_path != game_path:
            _overridden_game_path = None

        if requested_count == AUTOMATIC:
            # Only restore a game instance on which the mod has simulated players.
            if _overridden_game_path is not None:
                if (current_count, current_effective) != (actual_count, actual_count):
                    set_player_count(game, actual_count)
                    debug_log(
                        f"Restored NumPlayers: {current_count} -> {actual_count}, "
                        f"EffectiveNumPlayers: {current_effective} -> {actual_count} "
                        f"({reason})."
                    )
                _overridden_game_path = None
        else:
            # Before the engine counts the player it would increment on top of
            # the simulated value, exceeding 4 players and making the player
            # invulnerable.
            if current_count < actual_count:
                debug_log(
                    f"Waiting for the engine to count players "
                    f"(NumPlayers: {current_count}, actual: {actual_count})."
                )
                return

            # Never simulate fewer players than are actually connected.
            target_count = max(actual_count, requested_count)

            if (current_count, current_effective) != (target_count, target_count):
                set_player_count(game, target_count)
                debug_log(
                    f"NumPlayers: {current_count} -> {target_count}, "
                    f"EffectiveNumPlayers: {current_effective} -> {target_count} "
                    f"(actual: {actual_count}, reason: {reason})."
                )

            _overridden_game_path = game_path if target_count > actual_count else None

        _last_error = None

    except Exception as exc:  # noqa: BLE001
        report_error(f"Player count update failed: {exc}")


# =====================================================
# Hooks
# =====================================================
@hook("WillowGame.WillowPlayerController:PostBeginPlay", Type.POST)
def on_controller_initialized(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_player_count(option_player_count.value, "controller initialized")


@hook("WillowGame.WillowHUD:CreateWeaponScopeMovie", Type.POST)
def on_map_ready(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Reapply when the gameplay HUD is initialized, after the world is loaded.
    update_player_count(option_player_count.value, "gameplay HUD initialized")


@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST)
def on_save_game(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_player_count(option_player_count.value, "game saved")


@hook("Engine.GameReplicationInfo:AddPRI", Type.POST)
@hook("Engine.GameReplicationInfo:RemovePRI", Type.POST)
def on_player_roster_changed(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # The actual player roster has been updated independently of NumPlayers.
    update_player_count(option_player_count.value, "player roster changed")


def on_player_joined(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_player_count(option_player_count.value, "player joined")


def on_player_left(
    _caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    update_player_count(option_player_count.value, "player left")


def on_before_player_counted(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # PreLogin and Login reject players when NumPlayers is at capacity.
    # PostLogin and seamless travel increment NumPlayers and copy it to
    # EffectiveNumPlayers; above 4 players enemy damage scaling drops to 0 and
    # the player becomes invulnerable.
    try:
        current_count = int(caller.NumPlayers)
        if current_count >= MAX_PLAYER_COUNT:
            caller.NumPlayers = MAX_PLAYER_COUNT - 1
            debug_log(
                f"NumPlayers capped before a player login or count: "
                f"{current_count} -> {MAX_PLAYER_COUNT - 1}."
            )
    except Exception as exc:  # noqa: BLE001
        report_error(f"Player count cap failed: {exc}")


# =====================================================
# Session hook registration functions
# =====================================================
def resolve_game_info_hook(event: str) -> str:
    """Select the most specific available implementation of a session event."""
    for class_path in GAME_INFO_CLASSES:
        for separator in (":", "."):
            try:
                function = find_object("Function", f"{class_path}{separator}{event}")
                if function is not None:
                    return f"{class_path}:{event}"
            except (ValueError, RuntimeError, TypeError, AttributeError):
                continue

    # Register the base event if reflection cannot resolve it at startup.
    return f"Engine.GameInfo:{event}"


def register_session_hooks() -> None:
    """Register login/logout once when the mod is enabled."""
    for event, hook_type, callback in (
        ("PreLogin", Type.PRE, on_before_player_counted),
        ("PreLogin", Type.POST, on_player_joined),
        ("Login", Type.PRE, on_before_player_counted),
        ("Login", Type.POST, on_player_joined),
        ("PostLogin", Type.PRE, on_before_player_counted),
        ("HandleSeamlessTravelPlayer", Type.PRE, on_before_player_counted),
        ("PostLogin", Type.POST, on_player_joined),
        ("Logout", Type.POST, on_player_left),
    ):
        try:
            path = resolve_game_info_hook(event)
            if add_hook(path, hook_type, SESSION_HOOK_IDENTIFIER, callback) is False:
                logging.warning(f"[{MOD_NAME}] Could not register {path}.")
                continue
            _session_hooks.append((path, hook_type))
            debug_log(f"Registered session hook: {path} ({hook_type.name}).")
        except Exception as exc:  # noqa: BLE001
            logging.warning(f"[{MOD_NAME}] Could not register {event}: {exc}")


def unregister_session_hooks() -> None:
    """Remove all manually registered session hooks when disabling the mod."""
    for path, hook_type in _session_hooks:
        remove_hook(path, hook_type, SESSION_HOOK_IDENTIFIER)
    _session_hooks.clear()


# =====================================================
# Mod lifecycle functions
# =====================================================
def on_enable() -> None:
    global _last_error, _last_session_status

    unregister_session_hooks()
    _last_error = None
    _last_session_status = None
    register_session_hooks()
    update_player_count(option_player_count.value, "mod enabled")


def on_disable() -> None:
    global _overridden_game_path, _last_error, _last_session_status

    unregister_session_hooks()
    update_player_count(AUTOMATIC, "mod disabled")
    if _overridden_game_path is not None:
        logging.warning(
            f"[{MOD_NAME}] Could not restore the player count immediately. "
            "Quit and re-enter the game session to restore the actual player count."
        )

    _overridden_game_path = None
    _last_error = None
    _last_session_status = None


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    on_enable=on_enable,
    on_disable=on_disable,
    options=[option_player_count, option_debug],
    hooks=[
        on_controller_initialized,
        on_map_ready,
        on_save_game,
        on_player_roster_changed,
    ],
)
