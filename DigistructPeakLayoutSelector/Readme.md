# Digistruct Peak Layout Selector

Selects the course used by Digistruct Peak independently of the actual OP level. The default selection is Progressive.

- **Progressive**: every character starts at the OP 0 layout course and moves to the next layout each time the Digistruct Peak mission is completed, up to the OP 8–10 layout complete course, where it stays. Each playthrough (Normal, True Vault Hunter and Ultimate Vault Hunter) has its own progress. Failed runs, by dying or leaving the game, do not count.
- **OP 0 to OP 8–10**: always uses the selected course. These runs do not advance Progressive, which keeps its progress until it is selected again.

**Debug Logging** logs the layout, mission and Progressive changes to the SDK log. Disabled by default.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. Install the `.sdkmod` in `sdk_mods` and restart the game. Enable the mod and select the desired course in the mod menu.

Changes made during an active Digistruct Peak mission are applied after the mission is completed or failed. To restore the original layout, disable the mod and quit and re-enter the game session.

The mod does not directly modify enemy scaling, equipment levels, mission rewards or OP unlock logic. Multiplayer behavior and OP unlock side effects have not been validated.

# Changelog

- 1.1.0:
    - Added the Progressive option, now the default, which advances one course per completed run for each character and playthrough
    - The layout selected in a previous version is kept, so Progressive must be selected in the mod menu
    - Optional debug logging
- 1.0.0:
    - Initial release
    - Nine selectable course layouts (OP 0 through OP 8–10)
    - Mission status validation and deferred layout changes
    - Native SDK option persistence and in-game warnings
