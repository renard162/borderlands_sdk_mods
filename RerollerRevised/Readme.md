# Reroller Revised

Reroll mission rewards at the cost of Eridium and vending machine stock at the cost of Torgue Tokens, directly on their screens. This gives both currencies a lasting purpose and removes the need for read-only farming.

Works in Borderlands 2 and Borderlands: The Pre-Sequel. In The Pre-Sequel, both rerolls cost Moonstones.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. No other libraries are needed. Install the `.sdkmod` in `sdk_mods`, disable or remove the original Reward Reroller, and restart the game.

## Usage

On the mission reward screen, press the reroll key, which is Q by default on the keyboard and Y on a gamepad. The keyboard key is the one bound to **Secondary Use** in the game controls, so it changes if you rebind that action. The key, the cost and the current balance are shown at the bottom of the screen. All reward choices are rerolled together. Missions without item rewards cannot be rerolled.

Rewards that the game would send directly to the backpack, because the mission screen is not open, are shown on the delayed reward screen instead, so they can also be rerolled.

The same key works while a vending machine is open, except on a gamepad in The Pre-Sequel, where it is Back because Y already sells non-favorite items. It restocks every vending machine in the map, including the Item of the Day, as if the shop timer had ended, and restarts the timer. It is not available in the black market, while comparing items, or for co-op players other than the host.

## Options

- **Cheat Mode**: allows setting the costs below to 0, for free rerolls. This removes the intended balance of the mod. Disabled by default. Disabling it raises any cost of 0 back to 1.

The **Reward reroller** and **Vending reroller** submenus have the same options, each for its own feature:

- **Enable**: allows the reroll. Enabled by default.
- **Cost (Eridium)** or **Cost (Torgue Tokens)**: the amount spent on each reroll, from 1 to 50. The default is 4 Eridium for rewards and 1 Torgue Token for vending machines. In The Pre-Sequel, both are **Cost (Moonstones)**, with the same default amounts.

## License

GPL-3.0, the same license as the original mod.

## Credits

All credit for this mod goes to ZetaDaemon, the author of the original [Reward Reroller](https://github.com/ZetaDaemon/bl-sdk-mods), of which this is a port. The original mod also thanks Flare2V and alienoliver for their work in BL2Fix.

# Changelog

- 1.2.0:
    - Added the Cheat Mode option, disabled by default, which allows setting the reroll costs to 0
- 1.1.0:
    - Added support for Borderlands: The Pre-Sequel, where both rerolls cost Moonstones
    - In The Pre-Sequel, the gamepad button to reroll vending machines is Back, since Y already sells non-favorite items
- 1.0.1:
    - Shortened Torgue Tokens to TT in the vending machine tooltip, matching the Eridium format
    - Added spacing between the cost and the current balance in the reroll tooltips
- 1.0.0:
    - Recreated the mod following the modern PythonSDK standards
    - Fixed missions with multiple rewards losing their choices and offering the player only one possible reward
    - Added vending machine rerolls, which cost Torgue Tokens and also restart the shop timer
    - Added options to control the amount of currency spent on each reward and vending machine reroll
