# Target Dummy Selector

Choose which target dummy stays in Marcus' shooting range, in Sanctuary: Flesh, Armor or Shield.

After the Rock, Paper, Genocide missions, the game leaves a permanent dummy for weapon testing, but it is always the flesh one. This mod replaces it with the armored loader or the shielded target from those same missions, so you can also test your weapons against armor and shields.

In Borderlands: The Pre-Sequel, all three types of target dummy are available to use. The idea of this mod is to bring that variety to Borderlands 2, with one selectable dummy at a time.

Requires the Willow2 Mod Manager. Install the `.sdkmod` in `sdk_mods`, restart the game and select the dummy in the mod menu.

## Usage

The mod only works after **Rock, Paper, Genocide: Slag Weapons!**, the last mission of the chain, is completed and turned in. Until then the missions are not changed, and the selected dummy appears as soon as the mission is turned in.

When you select another dummy, the current one moves back to the start of the rail before being replaced, which takes a few seconds. The new dummy then moves forward to the usual position.

## Options

- **Target Dummy**: the dummy used in the shooting range. The default is Flesh.
    - **Flesh**: the original permanent dummy.
    - **Armor**: the loader from the Corrosive Weapons mission.
    - **Shield**: the shielded target from the Shock Weapons mission.
- **Debug Logging**: logs the dummy changes to the SDK log. Disabled by default.

Disabling the mod brings the original dummy back.

## Notes

- The Armor and Shield dummies have the same health multiplier as the original permanent dummy.
- The shield has 1000 times its normal capacity. A higher value would stop the game from showing damage numbers. If a very strong build depletes it, the damage goes to flesh until the shield recharges.
- The Armor dummy is two levels above the other dummies and has its own fire resistance, as in the original mission. Keep this in mind when comparing damage numbers.
- The dummy in the infested Sanctuary, from Commander Lilith & the Fight for Sanctuary, is not changed.
- Co-op has not been tested. Changes are applied by the host only.

# Changelog

- 1.0.0:
    - Initial release
    - Flesh, Armor and Shield options for the permanent target dummy
    - Optional debug logging
