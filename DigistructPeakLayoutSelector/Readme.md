# Digistruct Peak Layout Selector

Selects the course used by Digistruct Peak independently of the actual OP level. The default selection is Progressive.

- **Progressive**: every character starts at the OP 0 layout course and moves to the next layout each time the Digistruct Peak mission is completed, up to the OP 8–10 layout complete course, where it stays. Each playthrough (Normal, True Vault Hunter and Ultimate Vault Hunter) has its own progress. Failed runs, by dying or leaving the game, do not count.
- **OP 0 to OP 8–10**: always uses the selected course. These runs do not advance Progressive, which keeps its progress until it is selected again.

**Progressive Rewards** changes the reward of the repeatable mission according to the course played, with Progressive or a selected course. Enabled by default. Experience is kept, and money is replaced by Eridium or Seraph Crystals.

| Course | Choose one of two weapons | Normal | True Vault Hunter | Ultimate Vault Hunter |
|---|---|---|---|---|
| OP 0 to OP 2 | Purple, gemstone (except in Normal) or E-tech | 2 to 18 Eridium | 4 to 36 Eridium | 1 to 9 Seraph Crystals |
| OP 3 and OP 4 | Two legendaries | 32 to 50 Eridium | 64 to 100 Eridium | 16 to 25 Seraph Crystals |
| OP 5 to OP 8–10 | Two pearlescents | 72 to 162 Eridium | 144 to 324 Eridium | 36 to 81 Seraph Crystals |

The first Digistruct Peak mission keeps its original reward. Disable the option to restore the original reward of the repeatable mission.

**Debug Logging** logs the layout, mission, reward and Progressive changes to the SDK log. Disabled by default.

Requires the Willow2 Mod Manager with Mods Base 1.12 or later. Install the `.sdkmod` in `sdk_mods` and restart the game. Enable the mod and select the desired course in the mod menu.

Changes made during an active Digistruct Peak mission are applied after the mission is completed or failed. To restore the original layout, disable the mod and quit and re-enter the game session.

The mod does not directly modify enemy scaling, equipment levels or OP unlock logic. Multiplayer behavior and OP unlock side effects have not been validated.

# Changelog

- 1.2.1:
    - Fixed reward progression
- 1.2.0:
    - Added the Progressive Rewards option, enabled by default, which improves the reward of the repeatable mission on higher courses
    - Gemstone weapons replace the purple ones in True and Ultimate Vault Hunter modes
- 1.1.0:
    - Added the Progressive option, now the default, which advances one course per completed run for each character and playthrough
    - The layout selected in a previous version is kept, so Progressive must be selected in the mod menu
    - Optional debug logging
- 1.0.0:
    - Initial release
    - Nine selectable course layouts (OP 0 through OP 8–10)
    - Mission status validation and deferred layout changes
    - Native SDK option persistence and in-game warnings
