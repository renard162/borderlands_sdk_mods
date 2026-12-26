# Target Dummy Selector

Adds Armor and Shield target dummies to Marcus' shooting range, in Sanctuary. All three dummies are available at once, one in each lane.

After the Rock, Paper, Genocide missions, the game leaves a permanent dummy for weapon testing, but it is always the flesh one. This mod adds the armored loader and the shielded target from those same missions, so you can also test your weapons against armor and shields.

In Borderlands: The Pre-Sequel, all three types of target dummy are available to use. The idea of this mod is to bring that to Borderlands 2.

Requires the Willow2 Mod Manager. Install the `.sdkmod` in `sdk_mods`, restart the game and enable the mod in the mod menu.

## Usage

The mod only works after **Rock, Paper, Genocide: Slag Weapons!**, the last mission of the chain, is completed and turned in. Until then the missions are not changed, and the new dummies appear as soon as the mission is turned in.

Flesh uses the rail of the middle lane, as in the original game, and Armor and Shield stand still in the side lanes, each with a copy of the platform.

- **Flesh**: the original permanent dummy, which is not changed.
- **Armor**: the loader from the Corrosive Weapons mission.
- **Shield**: the shielded target from the Shock Weapons mission.

Disabling the mod moves the Armor and Shield dummies back and removes them, leaving only the original dummy.

## Options

- **Debug Logging**: logs the dummy changes to the SDK log. Disabled by default.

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
    - Optional debug logging
