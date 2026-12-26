# Target Dummy Selector

Adds Armor and Shield target dummies to Marcus' shooting range, in Sanctuary. Use all three at once, one in each lane, or choose a single one.

After the Rock, Paper, Genocide missions, the game leaves a permanent dummy for weapon testing, but it is always the flesh one. This mod adds the armored loader and the shielded target from those same missions, so you can also test your weapons against armor and shields.

In Borderlands: The Pre-Sequel, all three types of target dummy are available to use. The idea of this mod is to bring that to Borderlands 2.

Requires the Willow2 Mod Manager. Install the `.sdkmod` in `sdk_mods`, restart the game and, if you want a single dummy, select it in the mod menu.

## Usage

The mod only works after **Rock, Paper, Genocide: Slag Weapons!**, the last mission of the chain, is completed and turned in. Until then the missions are not changed, and the selected dummies appear as soon as the mission is turned in.

With all three dummies, Flesh uses the rail of the middle lane, as in the original game, and Armor and Shield stand still in the side lanes, each with a copy of the platform.

When you select another dummy for the rail, the current one moves back to the start of the rail before being replaced, which takes a few seconds. The new dummy then moves forward to the usual position.

## Options

- **Target Dummy**: the dummies used in the shooting range. The default is All.
    - **All**: the three dummies below at once, one in each lane.
    - **Flesh**: the original permanent dummy.
    - **Armor**: the loader from the Corrosive Weapons mission.
    - **Shield**: the shielded target from the Shock Weapons mission.
- **Debug Logging**: logs the dummy changes to the SDK log. Disabled by default.

Disabling the mod removes the added dummies and brings the original one back.

## Notes

- The Armor and Shield dummies have the same health multiplier as the original permanent dummy.
- The shield has 1000 times its normal capacity. A higher value would stop the game from showing damage numbers. If a very strong build depletes it, the damage goes to flesh until the shield recharges.
- The Armor dummy is two levels above the other dummies and has its own fire resistance, as in the original mission. Keep this in mind when comparing damage numbers.
- The dummy in the infested Sanctuary, from Commander Lilith & the Fight for Sanctuary, is not changed.
- Co-op has not been tested. Changes are applied by the host only.

# Changelog

- 1.0.0:
    - Initial release
    - All three target dummies at once, one in each lane
    - Options to use a single Flesh, Armor or Shield dummy
    - Optional debug logging
