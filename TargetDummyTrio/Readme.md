# Target Dummy Trio

Makes Marcus' shooting range, in Sanctuary, follow the standard of Borderlands: The Pre-Sequel: Flesh, Armor and Shield target dummies are always available, one in each lane, after the Rock, Paper, Genocide missions are completed.

In the original game, those missions leave a permanent dummy for weapon testing, but it is always the flesh one. This mod adds the armored loader and the shielded target from those same missions, so you can also test your weapons against armor and shields.

Requires the Willow2 Mod Manager. Install the `.sdkmod` in `sdk_mods`, restart the game and enable the mod in the mod menu.

## Usage

The mod only works after **Rock, Paper, Genocide: Slag Weapons!**, the last mission of the chain, is completed and turned in. Until then the missions are not changed, and the new dummies appear as soon as the mission is turned in. From then on, the three dummies are always available, with nothing to select.

Flesh uses the rail of the middle lane, as in the original game, and Armor and Shield stand still in the side lanes, each with a copy of the platform.

- **Flesh**: the original permanent dummy, which is not changed.
- **Armor**: the loader from the Corrosive Weapons mission.
- **Shield**: the shielded target from the Shock Weapons mission.

Disabling the mod removes the Armor and Shield dummies as soon as the menu is closed, leaving only the original dummy.

## Options

- **Debug Logging**: logs the dummy changes to the SDK log. Disabled by default.

## Notes

- The Armor and Shield dummies have the same health multiplier as the original permanent dummy.
- The shield has 1000 times its normal capacity. A higher value would stop the game from showing damage numbers. If a very strong build depletes it, the damage goes to flesh until the shield recharges.
- All three dummies have the same level. In the original mission, the Armor dummy is two levels above the others.
- The Armor dummy has its own fire resistance, as in the original mission. Keep this in mind when comparing damage numbers.
- The dummy in the infested Sanctuary, from Commander Lilith & the Fight for Sanctuary, is not changed.
- Co-op has not been tested. Changes are applied by the host only.

# Changelog

- 1.0.0:
    - Initial release
    - Flesh, Armor and Shield target dummies always available, one in each lane
    - Optional debug logging
