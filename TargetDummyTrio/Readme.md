# Target Dummy Trio

Makes Marcus' shooting range, in Sanctuary, follow the standard of Borderlands: The Pre-Sequel: Flesh, Armor and Shield target dummies are always available, one in each lane, after the Rock, Paper, Genocide missions are completed.

In the original game, those missions leave a permanent dummy for weapon testing, but it is always the flesh one. This mod adds the armored loader and the shielded target from those same missions, so you can also test your weapons against armor and shields.

The remaining lane has a fourth dummy, which dies easily and is replaced right away, to test kill skills.

Requires the Willow2 Mod Manager. Install the `.sdkmod` in `sdk_mods`, restart the game and enable the mod in the mod menu.

## Usage

The mod only works after **Rock, Paper, Genocide: Slag Weapons!**, the last mission of the chain, is completed and turned in. Until then the missions are not changed, and the new dummies appear as soon as the mission is turned in. From then on, all dummies are always available, with nothing to select.

Flesh uses the rail of its lane, as in the original game, and the others stand still in the other lanes, each with a copy of the platform.

- **Flesh**: the original permanent dummy, which is not changed.
- **Armor**: the loader from the Corrosive Weapons mission.
- **Shield**: the shielded target from the Shock Weapons mission.
- **Kill**: the first flesh target of the missions, in the lane next to Shield. It has very little health, and another one takes its place as soon as it dies. It gives no experience.

Disabling the mod removes the Armor, Shield and Kill dummies as soon as the menu is closed, leaving only the original dummy.

## Options

- **Debug Logging**: logs the dummy changes to the SDK log. Disabled by default.

## Notes

- All dummies have the same level. In the original mission, the Armor dummy is two levels above the others.
- The Armor dummy is pure armor. In the original mission, it also has an extra fire resistance, like many of the game's loaders, which this mod removes from the permanent dummy.
- The body of the Kill dummy is removed right after the kill. Skills whose effects come from the body of the enemy were not validated, nor whether the dummy drops ammo.
- The dummy in the infested Sanctuary, from Commander Lilith & the Fight for Sanctuary, is not changed.

# Changelog

- 1.1.2:
    - Fixed the platforms of the target dummies remaining in the next map after leaving Sanctuary
- 1.1.1:
    - Fixed Marcus playing a line from the Slag Weapons mission when the Kill dummy dies
- 1.1.0:
    - Added the Kill dummy, in the remaining lane: a flesh target that dies easily and is replaced right away, to test kill skills
    - The Kill dummy gives no experience
- 1.0.1:
    - Fixed duplicated Armor and Shield dummies, with very little health, when returning to Sanctuary
- 1.0.0:
    - Initial release
    - Flesh, Armor and Shield target dummies always available, one in each lane
    - Optional debug logging
