# PSReal 5.03 field investigation

## Vansunalit Egg Mine

The 5.02 field capture and the companion's saved observations put the solo traveler Ales Julalanie on the Suran → Vansunalit Egg Mine expedition. The agreement was still active for 33 gold. The last exterior observation was (69274, −53956, 1069), about 805 horizontal units from the approach (69712, −53280, 874). The placed scenery includes several large rocks, including a double-scale `terrain_rock_ma_55.nif` near (69609, −53987, 966). The records give an endpoint and several symptoms. They do not contain a trace of every footstep.

The old planner skipped local routing inside 3,250 units. It sampled alternate terrain vertices, ignored placed rock shapes and allowed broad turns. “You are stuck. We are trying to get to the mine. Follow me.” went through the hiring dialogue. A later read-only snapshot showed the host had advanced to camp with the same last physical position.

### What changed

- The companion searches the 128-unit LAND grid in both directions, preferring connected path links, bridges, stairs, painted roads and low gradients. It estimates clearance from placed rock meshes and checks candidate shortcuts before removing intermediate points. The mine cell has no authored path nodes. A strict path-only setting would leave its entrance disconnected. The game still handles local collisions.
- Joined parties accept pace, guidance and ride instructions from either member. The player can lead around an obstacle, then hand back control. Travel uses the game's running behavior. NPCs can step aside briefly without changing jobs. A prior camp estimate can be reconciled when a fresh observation shows an unpaid party still outside the entrance. The companion pauses unpaid trips in progress while disconnected.
- The same controls work with the game's player-targeted Escort and Follow packages, including indefinite hires. The hook steers the active package after its normal checks. A detour never reports scripted arrival. A new package receives a new identifier, and orders time out when the companion is absent. Other scripted movements, fights and pursuits retain their own controls.
- A shortcut uses an actual nearby provider, the selected destination and a viable walk from the far landing. A resident boards only after confirmation, and the game checks proximity, sightline, the provider's stop and landing space. The player buys their own ticket. The standard Follow package uses the game's existing follower travel and fare. Suran → Vansunalit had no useful direct service at departure or at the rocks. Examples that did qualify were Tel Mora → Vos for Sinarralit Egg Mine and Vivec → Suran for Inanius Egg Mine.

## Sadrith Mora

The read-only hardware pull at `reports/hardware/frame-targets/20261217-234413Z` matches the installed 5.02 executable. Its 1,280 timing windows include all 782 windows from `20261217-230222Z-sadrith-mora`. Count them once. Match each midpoint to the nearest position within ten seconds and within 1,800 units of either (145900, 36000) or (151700, 38200). Include active samples with mechanics above 1.5 ms, physics above 0.1 ms and nonzero focus work. The following averages are weighted by the frames in each window. World submission is a subset of rendering.

| Physical PS3 on 5.02 | Central ridge | East side |
| --- | ---: | ---: |
| Active windows | 27 | 20 |
| Frames | 2,305 | 2,412 |
| FPS | 16.97 | 24.03 |
| Frame time | 58.93 ms | 41.62 ms |
| Rendering | 33.85 ms | 23.81 ms |
| World submission | 16.14 ms | 9.34 ms |
| Mechanics | 4.06 ms | 3.09 ms |
| Physics | 0.86 ms | 0.77 ms |
| Flip wait | 0.99 ms | 1.31 ms |

The center contains more residents and more objects behind ridges. Representative central actor passes visited eight to nine actors and took about 4 ms. Eastern passes visited one and took under 1 ms. Rendering was the largest measured difference. Other work, including updates and cell streaming, can still cause slow frames.

The main stereo view now skips drawing a bounded actor or small static object only when a complete transverse slice of loaded terrain screens the whole bound with a margin for both eyes. Missing data leaves the object visible. A cached rejection requires the same camera position, bound and terrain revision. The optimization leaves simulation, draw distance, quests, other cameras and object counts unchanged.

### RPCS3 comparison

The same fixed-view and turning fixture used a 5,165-unit viewing distance and 70-degree field of view. Lower frame time is better. The first candidate reduced submission work but increased total frame time, so the revised implementation caches visibility results and checks actors before traversing their skeletons.

| View | 5.02 | First trial | Revised, screen off | Revised, screen on |
| --- | ---: | ---: | ---: | ---: |
| Central, still | 135.8 ms | 142.3 ms | 134.8 ms | 113.3 ms |
| Central, turning | 109.6 ms | 122.1 ms | 109.3 ms | 95.5 ms |
| North, turning | 106.8 ms | 113.8 ms | 112.3 ms | 89.1 ms |
| East, turning | 105.4 ms | 113.1 ms | 117.8 ms | 81.2 ms |

Across the first 256 frames, switching screening on reduced average draw calls from 1,462 to 927 and mean CPU world submission from 73.4 to 50.5 ms. These windows include scene loading. The emulator runs varied with host conditions, particularly in the east. The pair used the same revision B executable with and without `terrain-screen-off`. Revision C uses the identical renderer object and adds player-targeted quest travel. A new hardware capture is needed to quantify the on-console improvement.

## Verification

- All 184 Python tests passed. The 18 direction and routing tests also passed using the compiled modules embedded in the Windows executable. Six overland route replays, 58 boat routes, 32 strider routes and 25 guild connections passed with the local game files. These transport checks exercise the host protocol. No complete paid boat or strider journey was played through in the emulator.
- In an isolated RPCS3 replay, the fixture placed Ales at the saved exterior position, moved the observer to keep her in range and made the departure clock due at the approach. Ales walked around the rocks and used the mine door. The faster replay exercised run, walk and run again. Inside, Ales moved roughly 150 units sideways and held the new spot for about 13 seconds before her search resumed. A separate test on the same run exercised the game's Escort and Follow behaviors on a second NPC.
- The custom route launcher uses its normal Balmora save check even for these fixtures. Its generic save gate reports false. The relevant checks were the position, motion, package, timing and restoration logs. No full new-game save/load cycle was claimed. The in-memory migration preserved the active agreement, and a replay of the latest recorded fix accepted the original rescue request. No changes were made to the live player database, console or save.
- The Windows archive contains the new modules. The PS3 build reproduced the selected original objects before applying the changes. Across the 870 installed paths, only `PARAM.SFO` and `USRDIR/EBOOT.BIN` differ from 5.02.

The field analysis, build recipes, trial scripts, package verification and run logs are in the workspace's `claude/v503` folder. The release directory contains the PS3 update, the Windows companion and installation notes with SHA-256 checksums.

### Local verification commands

Run these in the repository root. The replay checks read the archived test runs. The field script reads the two PS3 captures.

```powershell
python -B -m unittest discover -s tools/playstation_real/tests
python -B ../claude/v503/field.py
python -B ../claude/v503/compare.py 174742 175916 182319 181305
python -B ../claude/v503/check_mine.py
python -B ../claude/v503/check_frozen.py
python -B ../claude/v503/verify.py
```

The final replay is `20261217-183253`. It checked the initial position against the original PS3 observation, the run–walk–run sequence, the door order, an interior sighting, 149 units of lateral movement and 13.1 seconds of clearance. It also checked 12 reports from the separate scripted escort and 31 from the follower. A setup run that placed the NPC at camp before the test started was excluded.

