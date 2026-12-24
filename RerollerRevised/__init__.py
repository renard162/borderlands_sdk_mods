from mods_base import EInputEvent, SliderOption, build_mod, hook
from unrealsdk import logging, make_struct
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

# =====================================================
# Constants and global variables
# =====================================================
MOD_NAME = "Reroller Revised"
CURRENCY_ERIDIUM = 1
GAMEPAD_REROLL_KEY = "XboxTypeS_Y"
LATENT_REWARD_MOVIE_CLASS = "LatentRewardGFxMovie"


# =====================================================
# Options
# =====================================================
option_eridium_cost = SliderOption(
    identifier="Eridium Cost",
    value=4,
    min_value=1,
    max_value=25,
    step=1,
    is_integer=True,
    description="The amount of Eridium spent on each reward reroll.",
)


# =====================================================
# Input functions
# =====================================================
def get_keyboard_reroll_key(pc: UObject) -> str:
    return str(pc.PlayerInput.GetKeyForAction("UseSecondary", True))


def is_reroll_key(pc: UObject, key: str) -> bool:
    if pc.PlayerInput.bUsingGamepad and key == GAMEPAD_REROLL_KEY:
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
    cost = int(option_eridium_cost.value)
    replication_info = pc.PlayerReplicationInfo
    if replication_info.GetCurrencyOnHand(CURRENCY_ERIDIUM) < cost:
        return

    reward = roll_reward(pc, movie.RewardObject.RewardData)
    if pc.GetNumRewardChoices(reward) == 0:
        logging.warning(f"[{MOD_NAME}] The reroll returned no rewards; not charged.")
        return

    # Charge before displaying, since the tooltip shows the remaining Eridium.
    replication_info.AddCurrencyOnHand(CURRENCY_ERIDIUM, -cost)
    display_reward(movie, reward)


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
    if params.uevent != EInputEvent.IE_Pressed:
        return None
    if not is_reroll_key(caller.WPCOwner, params.ukey):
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
    if caller.GetNumItems() == 0:
        return

    pc = caller.OwningMovie.WPCOwner
    if pc.PlayerInput.bUsingGamepad:
        accept_key, inspect_key, reroll_key = "(A)", "(R)", "(Y)"
    else:
        accept_key, inspect_key = "[Enter]", "[F]"
        reroll_key = f"[{get_keyboard_reroll_key(pc)}]"

    cost = int(option_eridium_cost.value)
    eridium = pc.PlayerReplicationInfo.GetCurrencyOnHand(CURRENCY_ERIDIUM)
    caller.GetObject("tooltips").SetString(
        "htmlText",
        f"{accept_key} Accept  {inspect_key} Inspect\n"
        f"{reroll_key} Reroll ({cost}E/{eridium}E)",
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
    if caller.GetNumRewardChoices(params.MissionReward) > 0:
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


# =====================================================
# Mod register
# =====================================================
mod = build_mod(
    options=[option_eridium_cost],
    hooks=[
        on_reward_input,
        on_set_tooltips,
        on_unclaimed_reward,
        on_unclaimed_reward_handled,
    ],
)
