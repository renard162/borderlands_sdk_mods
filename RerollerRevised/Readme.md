# Reroller Revised

Reroll mission rewards at the cost of Eridium and vending machine stock at the cost of Torgue Tokens, directly on their screens. This gives both currencies a lasting purpose and removes the need for read-only farming.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. No other libraries are needed. Install the `.sdkmod` in `sdk_mods`, disable or remove the original Reward Reroller, and restart the game.

## Usage

On the mission reward screen, press the key bound to the secondary use action, or Y on a gamepad. The key, the cost and the current balance are shown at the bottom of the screen. All reward choices are rerolled together. Missions without item rewards cannot be rerolled.

Rewards that the game would send directly to the backpack, because the mission screen is not open, are shown on the delayed reward screen instead, so they can also be rerolled.

The same key works while a vending machine is open. It restocks every vending machine in the map, including the Item of the Day, as if the shop timer had ended, and restarts the timer. It is not available in the black market, while comparing items, or for co-op players other than the host.

## Options

The **Reward reroller** and **Vending reroller** submenus have the same options, each for its own feature:

- **Enable**: allows the reroll. Enabled by default.
- **Cost (Eridium)** or **Cost (Torgue Tokens)**: the amount spent on each reroll, from 1 to 50. The default is 4 Eridium for rewards and 1 Torgue Token for vending machines.

## Validation

Rerolling different weapons and items was validated in game, using the final mission of the Clan Wars quest line. Vending machine rerolls and the timer restart were also validated in game. The option submenus, the Torgue Token cost and multiplayer behavior have not been validated yet.

## License

GPL-3.0, the same license as the original mod.

## Credits

All credit for this mod goes to ZetaDaemon, the author of the original [Reward Reroller](https://github.com/ZetaDaemon/bl-sdk-mods), of which this is a port. The original mod also thanks Flare2V and alienoliver for their work in BL2Fix.

# Changelog

- 1.1.0:
    - Added vending machine rerolls, which cost Torgue Tokens and also restart the shop timer
    - Added separate submenus to enable each reroll and set its cost, replacing the Eridium Cost option
- 1.0.0:
    - Recreated the mod following the modern PythonSDK standards
    - Fixed missions with multiple rewards losing their choices and offering the player only one possible reward
