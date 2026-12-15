# Digistruct Peak Layout Selector

Selects the logical course used by Digistruct Peak independently of the actual OP level. The default selection is the OP 8–10 complete course.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. Install the `.sdkmod` in `sdk_mods` and restart the game. Enable the mod and select the desired course in the mod menu.

Changes made during an active Digistruct Peak mission are saved by the SDK and applied on the next eligible save after the mission is completed or failed. To restore the original layout, disable the mod and quit and re-enter the game session.

The mod does not directly modify enemy scaling, equipment levels, mission rewards or OP unlock logic. Multiplayer behavior and OP unlock side effects have not been validated.

# Changelog

- 1.0.0:
    - Initial release
    - Nine selectable course layouts (OP 0 through OP 8–10)
    - Mission status validation and deferred layout changes
    - Native SDK option persistence and in-game warnings
