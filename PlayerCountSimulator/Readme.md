# Player Count Simulator

Simulates a two-, three- or four-player session by modifying the game's native player count, without creating additional players or directly changing enemy stats. The default selection is four players.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. Install the `.sdkmod` in `sdk_mods` and restart the game. Enable the mod and select the desired player count in the mod menu.

The selected count is saved by the SDK and applied automatically during gameplay. Automatic mode or disabling the mod restores the actual player count when the session is available. If restoration fails, quit and re-enter the game session.

The simulation runs on the host and never intentionally sets the count below the number of connected players. Persistence across map transitions, death and save events, enemy spawn scaling and real multiplayer behavior still require in-game validation.

# Changelog

- 1.0.2:
    - Fixed enemy scaling not matching the simulated player count
    - Ammo pickups are collected at full ammo with two or more simulated players, as in native co-op
- 1.0.1:
    - Fixed the player becoming invulnerable after Save and Quit with 4 simulated players
- 1.0.0:
    - Initial release
    - Automatic, two-, three- and four-player difficulty selection
    - Native SDK option persistence
    - Automatic reapplication of the simulated player count
    - Actual player count restoration
    - Optional debug logging
