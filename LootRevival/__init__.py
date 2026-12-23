import time
from copy import copy
from dataclasses import dataclass, field

from mods_base import (
    BoolOption,
    NestedOption,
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

# Loot explosion size by minimum number of Legendary waves, from biggest to smallest
LOOT_EXPLOSION_TORGUE_WAVES = 9
LOOT_EXPLOSION_TORGUE_SIZE = (
    "THE BIGGEST, LOUDEST, MOST BADASS LOOT EXPLOSION EVER!!! "
    "SO MUCH LOOT IT'S BASICALLY ONE GIANT EXPLOSIOOOOON!!!"
)
LOOT_EXPLOSION_SIZES = (
    (0, "a small loot explosion"),
    (1, "a loot explosion"),
    (2, "a hefty loot explosion"),
    (3, "a big loot explosion"),
    (6, "a huge loot explosion"),
)


# =====================================================
# Long Way to the Top constants
# =====================================================
LONG_WAY_TO_THE_TOP_MISSION_PATH = "GD_IrisEpisode06.M_IrisEp6_LongWayToTheTop"
LONG_WAY_TO_THE_TOP_LOOTSPLOSION_EVENT_NAME = "Lootsplosion"
LONG_WAY_TO_THE_TOP_LOOTSPLOSION_LEVEL = "Iris_DL1_TAS_Dynamic"


# =====================================================
# Boss loot explosions
# =====================================================
@dataclass
class BossLootExplosion:
    name: str
    balance_paths: tuple[str, ...]
    archetype_path: str | None
    legendary_waves: int
    # The explosion only happens after this mission is completed.
    required_mission_path: str | None = None
    # Replaces the E-tech waves with the Long Way to the Top lootsplosion.
    replays_torgue_vault_lootsplosion: bool = False
    description: str = field(init=False)
    option: BoolOption = field(init=False)

    def __post_init__(self) -> None:
        self.description = self.build_description()
        self.option = BoolOption(
            identifier=self.name,
            value=True,
            description=self.description,
        )

    def build_description(self) -> str:
        boss_name = self.name.removesuffix(" the Invincible")

        if self.legendary_waves >= LOOT_EXPLOSION_TORGUE_WAVES:
            return (
                f"{boss_name} drops guaranteed Legendary or Pearlescent weapons "
                f"when killed. {LOOT_EXPLOSION_TORGUE_SIZE}"
            )

        if self.replays_torgue_vault_lootsplosion:
            explosion = (
                f"{boss_name} repeats the lootsplosion from the end of Mr. Torgue's "
                "Long Way to the Top mission"
            )
        else:
            size = next(
                size
                for minimum_waves, size in LOOT_EXPLOSION_SIZES
                if self.legendary_waves >= minimum_waves
            )
            explosion = f"{boss_name} drops {size}"

        if self.legendary_waves == 0:
            reward = "" if self.replays_torgue_vault_lootsplosion else " of E-techs"
        elif self.legendary_waves == 1:
            reward = " with a guaranteed Legendary or Pearlescent weapon"
        else:
            reward = " with guaranteed Legendary or Pearlescent weapons"

        condition = (
            " when killed, after the mission is completed."
            if self.required_mission_path is not None
            else " when killed."
        )
        return explosion + reward + condition


BOSS_LOOT_EXPLOSIONS = (
    # Badassasaurus Rex
    BossLootExplosion(
        name="Badassasaurus Rex",
        balance_paths=(
            "GD_Iris_Population_TAS.Balance.Iris_PawnBalance_Truckasaurus",
            "GD_Iris_Population_TAS.Balance.Iris_PawnBalance_Truckasaurus_Runable",
        ),
        archetype_path="GD_Truckasaurus.Character.Pawn_Truckasaurus",
        legendary_waves=1,
        # The mission triggers its own lootsplosion until it is completed.
        required_mission_path=LONG_WAY_TO_THE_TOP_MISSION_PATH,
        replays_torgue_vault_lootsplosion=True,
    ),

    # Jackenstein
    BossLootExplosion(
        name="Jackenstein",
        balance_paths=("GD_Sage_Pop_PrimalBeast.Balance.PawnBalance_Sage_FinalBoss",),
        archetype_path="GD_Sage_FinalBoss.Character.Pawn_Sage_FinalBoss",
        legendary_waves=1,
    ),

    # Terramorphous the Invincible
    BossLootExplosion(
        name="Terramorphous the Invincible",
        balance_paths=(
            "GD_Population_Thresher.Balance.Unique.PawnBalance_ThresherRaid",
        ),
        archetype_path="GD_Thresher_Raid.Character.Pawn_Thresher_Raid",
        legendary_waves=2,
    ),

    # Vermivorous the Invincible
    BossLootExplosion(
        name="Vermivorous the Invincible",
        balance_paths=("GD_Population_BugMorph.Balance.PawnBalance_BugMorphRaid",),
        archetype_path="GD_BugMorphRaid.Character.Pawn_BugMoprhRaid",
        legendary_waves=10,
    ),

    # Hyperius the Invincible
    BossLootExplosion(
        name="Hyperius the Invincible",
        balance_paths=("GD_Orchid_Pop_RaidEngineer.PawnBalance_Orchid_RaidEngineer",),
        archetype_path="GD_Orchid_RaidEngineer.Character.Pawn_Orchid_RaidEngineer",
        legendary_waves=2,
    ),

    # Master Gee the Invincible
    BossLootExplosion(
        name="Master Gee the Invincible",
        balance_paths=(
            "GD_Orchid_Pop_RaidShaman.Balance.PawnBalance_Orchid_RaidShaman",
        ),
        archetype_path="GD_Orchid_RaidShaman.Character.Pawn_Orchid_RaidShaman",
        legendary_waves=2,
    ),

    # Pyro Pete the Invincible
    BossLootExplosion(
        name="Pyro Pete the Invincible",
        balance_paths=(
            "GD_Iris_Population_RaidPete.Balance.Iris_PawnBalance_RaidPete",
        ),
        archetype_path="GD_Iris_Raid_PyroPete.Character.Pawn_Iris_Raid_PyroPete",
        legendary_waves=0,
    ),

    # Voracidous the Invincible
    BossLootExplosion(
        name="Voracidous the Invincible",
        balance_paths=("GD_Sage_Raid_Beast.Population.Balance_Sage_Raid_Beast",),
        archetype_path="GD_Sage_Raid_Beast.Character.Pawn_Sage_Raid_Beast",
        legendary_waves=4,
    ),

    # Dexiduous the Invincible
    BossLootExplosion(
        name="Dexiduous the Invincible",
        balance_paths=("GD_Sage_Pop_Drifter.Balance.PawnBalance_DrifterRaid",),
        archetype_path="GD_DrifterRaid.Character.Pawn_DrifterRaid",
        legendary_waves=8,
    ),

    # The Invincible Son of Crawmerax the Invincible (only the raid version, the
    # regular Son of Crawmerax shares the same pawn archetype)
    BossLootExplosion(
        name="The Invincible Son of Crawmerax",
        balance_paths=("GD_Crawmerax_Son.Population.PawnBalance_Crawmerax_Son_Raid",),
        archetype_path=None,
        legendary_waves=2,
    ),
)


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


option_boss_loot_explosions = NestedOption(
    identifier="Boss Loot Explosions",
    children=[boss.option for boss in BOSS_LOOT_EXPLOSIONS],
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
    pawn: UObject, balance_paths: tuple[str, ...], archetype_path: str | None
) -> bool:
    balance_state = getattr(pawn, "BalanceDefinitionState", None)
    balance = getattr(balance_state, "BalanceDefinition", None)
    if balance is not None and balance._path_name() in balance_paths:
        return True

    if archetype_path is None:
        return False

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


def spawn_legendary_waves(pawn: UObject, legendary_waves: int) -> None:
    if legendary_waves > 0:
        spawn_loot_waves(pawn, LOOT_EXPLOSION_LEGENDARY_POOL_PATHS, legendary_waves)
    debug_log(f"{legendary_waves} Legendary waves around {pawn._path_name()}.")


def spawn_etech_waves(pawn: UObject) -> None:
    spawn_loot_waves(pawn, LOOT_EXPLOSION_ETECH_POOL_PATHS, LOOT_EXPLOSION_ETECH_WAVES)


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
# Long Way to the Top functions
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


# =====================================================
# Boss loot explosion functions
# =====================================================
def find_boss_loot_explosion(pawn: UObject) -> BossLootExplosion | None:
    for boss in BOSS_LOOT_EXPLOSIONS:
        if boss.option.value and is_pawn_of(
            pawn, boss.balance_paths, boss.archetype_path
        ):
            return boss
    return None


def handle_boss_death(pawn: UObject, pc: UObject) -> None:
    boss = find_boss_loot_explosion(pawn)
    if boss is None:
        return

    debug_log(f"{boss.name} died: {pawn._path_name()}.")

    if boss.required_mission_path is not None:
        mission_status = get_mission_status(pc, boss.required_mission_path)
        if mission_status != MISSION_STATUS_COMPLETE:
            debug_log(f"Ignoring {boss.name} death; mission status: {mission_status}.")
            return

    if boss.replays_torgue_vault_lootsplosion:
        trigger_long_way_to_the_top_lootsplosion(pc)
    else:
        spawn_etech_waves(pawn)

    spawn_legendary_waves(pawn, boss.legendary_waves)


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
        handle_boss_death(caller, pc)
    except Exception as exc:  # noqa: BLE001
        report_error(f"Boss death handling failed: {exc}")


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
    ],
    hooks=[on_pawn_died, on_map_loaded],
)
