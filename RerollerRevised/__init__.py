from dataclasses import dataclass, field

from mods_base import (
    BoolOption,
    EInputEvent,
    Game,
    NestedOption,
    SliderOption,
    build_mod,
    hook,
)
from unrealsdk import find_all, logging, make_struct
from unrealsdk.hooks import Block, Type, prevent_hooking_direct_calls
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Reroller Revised"
IS_TPS = Game.get_current() is Game.TPS
CURRENCY_ERIDIUM = 1
# The game names this currency CURRENCY_Reserved_B.
CURRENCY_TORGUE_TOKENS = 4
# The Pre-Sequel reuses the Eridium slot for Moonstones.
CURRENCY_MOONSTONES = CURRENCY_ERIDIUM
GAMEPAD_REROLL_KEY = "XboxTypeS_Y"
# In The Pre-Sequel, Y already sells all non-favorite items in vending machines.
GAMEPAD_VENDING_REROLL_KEY = "XboxTypeS_Back" if IS_TPS else GAMEPAD_REROLL_KEY
LATENT_REWARD_MOVIE_CLASS = "LatentRewardGFxMovie"
VENDING_MACHINE_MOVIE_CLASS = "VendingMachineExGFxMovie"
# The black market uses its own class and has no random stock to reroll.
VENDING_MACHINE_CLASS = "WillowVendingMachine"
MIN_COST = 1
CHEAT_MODE_MIN_COST = 0


# =====================================================
# Options
# =====================================================
@dataclass
class Reroller:
    """Options and currency of one reroll feature."""

    name: str
    target: str
    currency: int
    currency_name: str
    currency_symbol: str
    default_cost: int
    gamepad_key: str
    option_enable: BoolOption = field(init=False)
    option_cost: SliderOption = field(init=False)
    option_menu: NestedOption = field(init=False)

    def __post_init__(self) -> None:
        if IS_TPS:
            self.currency = CURRENCY_MOONSTONES
            self.currency_name = "Moonstones"
            self.currency_symbol = "M"

        self.option_enable = BoolOption(
            identifier="Enable",
            value=True,
            description=f"Allows rerolling {self.target}.",
        )
        self.option_cost = SliderOption(
            identifier="Cost",
            display_name=f"Cost ({self.currency_name})",
            value=self.default_cost,
            min_value=MIN_COST,
            max_value=50,
            step=1,
            is_integer=True,
            description=f"The amount of {self.currency_name} spent on each reroll.",
        )
        self.option_menu = NestedOption(
            identifier=self.name,
            children=[self.option_enable, self.option_cost],
            description=f"Reroll {self.target} at the cost of {self.currency_name}.",
        )

    def is_enabled(self) -> bool:
        return self.option_enable.value

    def set_min_cost(self, min_cost: int) -> None:
        self.option_cost.min_value = min_cost
        # Keep the slider within its limits after leaving the cheat mode.
        self.option_cost.value = max(self.option_cost.value, min_cost)

    def get_cost(self) -> int:
        # The saved value may be out of range, such as in an edited settings file.
        return int(max(self.option_cost.min_value, self.option_cost.value))

    def get_balance(self, pc: UObject) -> int:
        return pc.PlayerReplicationInfo.GetCurrencyOnHand(self.currency)

    def can_afford(self, pc: UObject) -> bool:
        return self.get_balance(pc) >= self.get_cost()

    def charge(self, pc: UObject) -> None:
        pc.PlayerReplicationInfo.AddCurrencyOnHand(self.currency, -self.get_cost())

    def get_tooltip(self, pc: UObject) -> str:
        if pc.PlayerInput.bUsingGamepad:
            key = f"({self.gamepad_key.removeprefix('XboxTypeS_')})"
        else:
            key = f"[{get_keyboard_reroll_key(pc)}]"
        cost = f"{self.get_cost()}{self.currency_symbol}"
        balance = f"{self.get_balance(pc)}{self.currency_symbol}"
        return f"{key} Reroll ({cost} / {balance})"


reward_reroller = Reroller(
    name="Reward reroller",
    target="mission rewards",
    currency=CURRENCY_ERIDIUM,
    currency_name="Eridium",
    currency_symbol="E",
    default_cost=4,
    gamepad_key=GAMEPAD_REROLL_KEY,
)

vending_reroller = Reroller(
    name="Vending reroller",
    target="the stock of vending machines",
    currency=CURRENCY_TORGUE_TOKENS,
    currency_name="Torgue Tokens",
    currency_symbol="TT",
    default_cost=1,
    gamepad_key=GAMEPAD_VENDING_REROLL_KEY,
)


def update_min_costs(_option: BoolOption, is_cheat_mode: bool) -> None:
    # The submenus read the slider limits each time they are opened.
    min_cost = CHEAT_MODE_MIN_COST if is_cheat_mode else MIN_COST
    reward_reroller.set_min_cost(min_cost)
    vending_reroller.set_min_cost(min_cost)


option_cheat_mode = BoolOption(
    identifier="Cheat Mode",
    value=False,
    description=(
        "Allows setting the reroll costs to 0."
        " Free rerolls remove the intended balance of the mod."
    ),
    on_change_anytime=update_min_costs,
)


# =====================================================
# Input functions
# =====================================================
def get_keyboard_reroll_key(pc: UObject) -> str:
    return str(pc.PlayerInput.GetKeyForAction("UseSecondary", True))


def is_reroll_key(pc: UObject, key: str, gamepad_key: str) -> bool:
    if pc.PlayerInput.bUsingGamepad and key == gamepad_key:
        return True
    return key == get_keyboard_reroll_key(pc)


# =====================================================
# Reward functions
# =====================================================
def roll_reward(pc: UObject, current_reward: WrappedStruct) -> WrappedStruct:
    """Roll every reward choice again using the game's own reward generation."""
    # Start from an empty struct: each choice is either a weapon or an item, so
    # leftovers from the previous roll must not share an index with the new ones.
    reward = make_struct(
        "PendingMissionRewardData",
        Mission=current_reward.Mission,
        bGrantAltReward=current_reward.bGrantAltReward,
    )
    _, reward = current_reward.Mission.GetItemRewardsForPlayer(pc, reward)
    return reward


def display_reward(movie: UObject, reward: WrappedStruct) -> None:
    # The movie only destroys the preview items of the last displayed reward.
    movie.RewardObject.DestroyPreviewInventory()

    if movie.Class.Name != LATENT_REWARD_MOVIE_CLASS:
        movie.DisplayRewardsPage(reward)
        return

    # This movie shows the first unclaimed reward. Replace it so that the reroll is
    # not lost if the reward is saved before being claimed.
    unclaimed_rewards = movie.WPCOwner.UnclaimedRewards
    if len(unclaimed_rewards) > 0:
        unclaimed_rewards[0] = reward
    movie.DisplayRewardsPanel(reward)


def reroll_reward(movie: UObject) -> None:
    pc = movie.WPCOwner
    if not reward_reroller.can_afford(pc):
        return

    reward = roll_reward(pc, movie.RewardObject.RewardData)
    if pc.GetNumRewardChoices(reward) == 0:
        logging.warning(f"[{MOD_NAME}] The reroll returned no rewards; not charged.")
        return

    # Charge before displaying, since the tooltip shows the remaining balance.
    reward_reroller.charge(pc)
    display_reward(movie, reward)


# =====================================================
# Vending machine functions
# =====================================================
def can_reroll_vending_machines(movie: UObject) -> bool:
    # The stock is generated by the host: Game is unavailable on remote clients.
    return (
        vending_reroller.is_enabled()
        and movie.VM is not None
        and movie.VM.Class.Name == VENDING_MACHINE_CLASS
        and movie.WPCOwner.WorldInfo.Game is not None
    )


def reset_shop_timer(pc: UObject) -> None:
    """Restart the shop countdown, as the game does when a map is loaded."""
    global_definitions = pc.GetWillowGlobals().GetGlobalsDefinition()
    seconds = global_definitions.MinutesBetweenShopResets * 60
    pc.WorldInfo.Game.SecondsUntilShopsReset = seconds
    # Copy of the countdown that is replicated to the other players.
    pc.WorldInfo.GRI.SecondsUntilShopsReset = seconds


def reroll_vending_machines(movie: UObject) -> None:
    """Restock every vending machine in the map, as when the shop timer ends."""
    pc = movie.WPCOwner
    if not vending_reroller.can_afford(pc):
        movie.PlayFeedback_CannotAfford()
        return

    for machine in list(find_all(VENDING_MACHINE_CLASS)):
        # Skip the class default object and archetypes, which are not in the world.
        if machine.WorldInfo == pc.WorldInfo:
            machine.ResetInventory()
    reset_shop_timer(pc)

    vending_reroller.charge(pc)

    # Drop the references to the destroyed items before redrawing the panels.
    movie.RefreshTransientData()
    movie.Refresh()
    movie.UpdateTimeRemaining()


# =====================================================
# Hooks
# =====================================================
@hook("WillowGame.QuestAcceptGFxMovie:HandleRewardInputKey")
@hook("WillowGame.LatentRewardGFxMovie:HandleRewardInputKey")
def on_reward_input(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> tuple[type[Block], bool] | None:
    if not reward_reroller.is_enabled() or params.uevent != EInputEvent.IE_Pressed:
        return None
    if not is_reroll_key(caller.WPCOwner, params.ukey, reward_reroller.gamepad_key):
        return None

    # Missions without item rewards have nothing to reroll.
    reward_object = caller.RewardObject
    if reward_object is None or reward_object.GetNumItems() == 0:
        return None

    reroll_reward(caller)
    return Block, True


@hook("WillowGame.MissionRewardGFxObject:SetTooltips", Type.POST)
def on_set_tooltips(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    if not reward_reroller.is_enabled() or caller.GetNumItems() == 0:
        return

    pc = caller.OwningMovie.WPCOwner
    if pc.PlayerInput.bUsingGamepad:
        accept_key, inspect_key = "(A)", "(R)"
    else:
        accept_key, inspect_key = "[Enter]", "[F]"

    caller.GetObject("tooltips").SetString(
        "htmlText",
        f"{accept_key} Accept  {inspect_key} Inspect\n"
        f"{reward_reroller.get_tooltip(pc)}",
    )


@hook("WillowGame.WillowPlayerController:AcceptOrSaveUnclaimedReward")
def on_unclaimed_reward(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    # Players without the mission screen open, such as other co-op players, receive
    # single rewards directly. This native setting shows them the reward screen
    # instead, where they can reroll. Skip empty rewards, which have no screen.
    if (
        reward_reroller.is_enabled()
        and caller.GetNumRewardChoices(params.MissionReward) > 0
    ):
        caller.bShowDelayedRewardForAllMissions = True


@hook(
    "WillowGame.WillowPlayerController:AcceptOrSaveUnclaimedReward",
    Type.POST_UNCONDITIONAL,
)
def on_unclaimed_reward_handled(
    caller: UObject,
    _params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> None:
    caller.bShowDelayedRewardForAllMissions = False


@hook("WillowGame.VendingMachineExGFxMovie:MainInputKey")
def on_vending_machine_input(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    _func: BoundFunction,
) -> tuple[type[Block], bool] | None:
    if params.uevent != EInputEvent.IE_Pressed:
        return None
    if not is_reroll_key(caller.WPCOwner, params.ukey, vending_reroller.gamepad_key):
        return None
    # The game ignores input while the screen is still opening or closing.
    if caller.bCanAcceptInput == 0 or caller.TwoPanelInterface is None:
        return None
    if not can_reroll_vending_machines(caller):
        return None

    reroll_vending_machines(caller)
    return Block, True


@hook("WillowGame.TwoPanelInterfaceGFxObject:SetTooltipText")
def on_set_vending_machine_tooltips(
    caller: UObject,
    params: WrappedStruct,
    _ret: object,
    func: BoundFunction,
) -> type[Block] | None:
    # Other screens, such as the bank, share this interface.
    movie = caller.ParentMovie
    if movie is None or movie.Class.Name != VENDING_MACHINE_MOVIE_CLASS:
        return None
    if not can_reroll_vending_machines(movie):
        return None

    reroll_tooltip = vending_reroller.get_tooltip(movie.WPCOwner)
    with prevent_hooking_direct_calls():
        func(f"{params.TooltipsText}    {reroll_tooltip}")
    return Block


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    options=[
        option_cheat_mode,
        reward_reroller.option_menu,
        vending_reroller.option_menu,
    ],
    hooks=[
        on_reward_input,
        on_set_tooltips,
        on_unclaimed_reward,
        on_unclaimed_reward_handled,
        on_vending_machine_input,
        on_set_vending_machine_tooltips,
    ],
)
