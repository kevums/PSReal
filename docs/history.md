# Historical feature and integration guide

This guide records earlier paired releases and their emulator results. For the current desktop downloads, use the [PSReal README](../README.md).


The desktop companion is called **PlayStation™ Real**. In Morrowind, its tab, topics and status messages use **PSReal**. When you speak in a dialogue window, the PS3 sends your speech and the active NPC’s game context to the local model on the paired computer. The game can display the reply, speak it, or do both. You can keep using the original topics, services, choices and quest dialogue.

The **Video → Display / 3D mode** list includes **1080P 3D FP / 24**, directly below **720P 3D FP / 30**. On the Water tab, **Water Shader** enables the RSX surface, **Refraction** bends the view through the water, and **Reflection Shader Detail** selects sky, sunlight, clouds or screen-space scenery.

## PSReal 5.03 – Trail Guide

Install **Morrowind-HD-PS3-v5.03-Trail-Guide.pkg** over 5.02. Close the previous Windows companion and launch **PlayStation Real.exe** from the 5.03 folder. Use your existing profile, pairing, matching Morrowind data folder and save. Enable **Full Access** and start the companion.

| Ask a traveler | Result |
| --- | --- |
| “You're stuck. Follow me.” | Walk a clear route around the obstruction. Stay close and pause at turns so the NPC can follow your footsteps. |
| “You take the lead.” | Return control to the traveler's usual route. |
| “Can we move faster?” or “Run.” | Run between waypoints. |
| “Slow down.” | Walk again. This also cancels an uncompleted booking. |
| “Can we take a boat?” or “Can we use a silt strider?” | Check for a nearby service. An escort with a useful connection can name the operator and destination. |
| “Step aside.” or “Let me pass.” | A nearby resident tries to clear your way after the conversation ends. This also works outside a mission. |

These directions apply to all joined PSReal expeditions and active OpenMW escort or follow orders targeting your character. For a joined party or an escort leading the way, wait until they board, book your own passage and meet them at the same stop. Keep a hired companion or other follower close at the ticket counter so the game's travel service includes them. Combat, occupied seats, custom quest scripts and the space available can limit movement.

Travelers prefer connected paths, gentle slopes and space around placed rocks. The companion also plans approaches in areas without any marked paths. When the game reconnects, the current physical position takes precedence over an older camping estimate. See the [field results and verification](https://github.com/kevums/Morrowind-HD/blob/main/docs/v503-trail-guide.md).

## PSReal 5.00 – Journeys

### Use both parts of the update

Install **Morrowind-HD-PS3-v5.00-Journeys.pkg** over Morrowind HD 4.99 on the PS3 (OMWP00010). Close the old Windows companion and launch **PlayStation Real.exe** from this folder. The title should include **Journeys (5.00)**. Select your usual profile and click **Start companion**. You can keep your pairing, saves and conversation history.

Enable **Full Access**. In **Models & voice**, check that **Morrowind Data Files folder** points to the PC copy with the same game files and loadable plugins as the PS3. Keep the companion running while you play. **Travel interest** controls how often people choose trips. Foot routes use terrain, roads, doors and walking points from the installed files. Your character can be on a fresh save.

### Following a resident

- Follow a traveler across cell boundaries. At a building, use the door they took. If the landing is occupied they can wait or take a nearby clear spot. A greeting or an active conversation delays the crossing.
- At a strider, boat or guild guide, a passenger approaches the operator and pauses to board. Enable **Show passerby text popups** and a text reply mode to see the destination when available. Use the same service to follow them. The game transfers the passenger to the landing, where they walk clear. The ride itself uses Morrowind's travel transition.
- Some people are meeting an expedition or working at the stop. Ask **“Where are you headed?”** or check the **Residents** tab. Compare the current plan with the last movement seen in game. A blocked traveler can try a detour or give up and choose another plan.
- Walking, door crossings, gestures and available seating happen in the game. Some activities use gestures and simulated goods or money. Distant residents advance in the companion. Guards, transport operators, protected quest and service NPCs, combatants and hired followers can keep their existing duties.

### Answering a passerby

Under **Options → Audio → Microphone**, select **Push to talk** or **Toggle**. Use a configured speech recognizer on the PC. When a PSReal NPC speaks directly to you, let them finish. Stay nearby with a clear line of sight. For 60 seconds you can reply with **Player speak** or **NPC speak** without opening dialogue. DualShock 3 defaults are **L1** and **L2**. Move + Navigation defaults are **Navigation L1** and **Navigation L2**. Assign a button first with two Move controllers.

With push-to-talk, hold the button, speak and release. With toggle, press to start and press again to finish. Each reply renews the window. Opening a menu ends street input. Overheard conversations between residents and vanilla greetings do not start it.

You can also open dialogue with the same NPC and speak or type. Try **“What did you just say?”**, **“How much?”** or **“Yes, count me in.”** A confirmed opening stays available for follow-up for 15 minutes unless superseded. A short acceptance refers to that specific active offer for three minutes. After that, ask about their current plans. Older offers from before this update have no delivery record.

## Local trade and encounters

Enable Full Access and ask a publican, local worker, or traveler **“Any local news?”** Follow a sighting with **“How do you know?”**. Residents can repeat what someone they met told them. Witnesses in the loaded area need a sightline to report seeing the carrier.

The companion reads the installed mines, publicans, entrances and outdoor waypoints. An inn can order small kwama eggs when its diners, stock and available gold justify a purchase. Mines hold a finite stock and replenish it when workers are on site. Competing jobs take account of which workers are available, their fatigue, and the length of the route. A supplied inn or an unstaffed mine can go through the day without a shipment. This version handles one freight order per save at a time. Treasure parties, social plans and town incidents can occur independently.

One possible trip runs from Shulk Egg Mine to Eight Plates in Balmora. A load can arrive intact, stop for weather or nightfall, or suffer a spill along the way. A spill leaves a visible basket and eggs where it happened. The carrier keeps a last reached location separate from the next destination. Ask about the courier and follow the reported road. A resident with older information can name the source. A loaded courier has to reach the destination, including the publican if they have stepped away from the counter. The inn buys what arrived, and hungry patrons can consume that stock.

You can offer to help mend a basket and accompany the load. The twelve-gold share requires being with the carrier on the route and again at the handoff. The carrier can finish the job and return home without you. Enable **Advance while the game is disconnected** and leave the companion running to continue the simulation with the PS3 off.

Traveling treasure hunters name a departure place, time and share. A party can choose a nearby dock or strider stop. Hunters you have helped can look for you at a place where they actually met you, with a better wage and a lead from an earlier find. If you miss them, they can leave word with someone at the rendezvous and set out on their own. Ask **“Did anyone leave word for me?”** and **“Who told you?”** to follow up.

Tavern regulars can arrange supper when appetite, friendship and availability line up. Ask **“Do you have an appointment?”** for the place and time. The guest who arrives first can save a neighboring chair. A friend who waits in vain can ask after the missing person at a known home or workplace. A local who hears about an overdue order can volunteer to look for the carrier and help with a damaged basket. Ordinary quarrels can heal over later peaceful meetings and affect whom a resident sits beside.

Outdoors, look for a cold fire or a sack where a treasure party stopped. Travelers with supplies can stash one provision there and return for it after the search. Foragers can take an ingredient from a nearby, unowned heather, marshmerrow or kreshweed plant. Fresh cuttings mark a successful harvest. The companion simulates unseen work while it runs. In a loaded area these harvests use the actual plant and resident inventories.


## Reflected scenery and visible travel

The Scenery and Travel build captures reflected scenery up to five times a second per eye during ordinary movement. Each eye uses the captured geometry depth to check where a reflected ray reaches the shoreline. Sky and weather supply the reflection where the ray misses or leaves the view. Small steps reuse the previous capture. Refraction samples the current scene and ripples use the game clock.

In Full Access, ordinary travelers can walk to a mapped exit while you watch. Hunters at an outdoor destination scout for nearby eligible creatures. In the companion's Residents list, select someone to see their last observed movement and timestamp above their plan. The game can confirm walking from successive positions or hunting from a live combat target. Offscreen simulation supplies intentions and history.

Residents can choose to look for a seat or take one during a meal, drink or rest. The console reserves nearby free furniture and plays the sitting mod's chair or cushion animation. The Residents list reports a seat once the game observes the pose.

The Windows companion remembers spoken pass-by lines across restarts. It stores up to 56 MiB of WAV data or 768 recordings, whichever fills first, in a separate SQLite file capped at 64 MiB. It evicts the least recently used recordings. The shared save database keeps up to 8,192 automatic history lines and 256 pending drafts across all residents and saves. The per-resident greeting limit still applies. Changing a line, voice or speech speed, or resetting a resident, prevents replay of the old recording.

**Prepare fresh greetings while offline** is on by default in Full Access. Leave the PC awake with the companion and its local model running. Between 3 and 5 a.m. PC local time, after ten minutes without a connected game, it can prepare up to twelve greetings per day for nearby residents seen in the past two weeks. If you miss the overnight window, it can prepare up to two after half an hour of inactivity. With voice enabled it records the replacement before retiring stale lines. Prepared remarks draw on the resident's trade and personality so they can work at the next encounter. Live drafts about weather, location or activity are selected against the current situation. You can edit or remove lines in Residents.

## Town watch and pursuit

Install the **Town Watch** PS3 update with its matching Windows companion. While PSReal is enabled, combat targets must be in the same interior or connected exterior space, within perception range and detectable by the attacker. An actor who loses sight stops moving toward the hidden target. Prolonged loss of contact ends that pursuit. NPCs and creatures that choose to flee can keep running after they break sight. Guards can fall back too. A retreat alone does not trigger another call for backup. Full Access travelers keep their usual schedules and conversations. A relocated resident’s ordinary dungeon aggression does not initiate a fight at the destination. Self-defense, deliberate assaults and witnessed crimes can still lead to combat.

Nearby residents and guards can see people arrive and leave. A drawn weapon or an aggressive temperament can draw attention. A recent assault can prompt a witness to call for help. A responding guard who can identify the threat can engage it. Up to two additional officers within earshot can answer. A guard relying on a report investigates the reported position and checks what is happening there. A quiet settlement without a witness or an available officer can have a different outcome.

In **Full Access → Residents → History**, each witness remembers their own observations. Ask someone **“Who came to town?”**, **“Who left?”** or **“Who are you watching?”**. These memories come from observations in the loaded game. The companion can also simulate disagreements offscreen. A minor disagreement can end in harsh words or reconciliation. Starting a fight over a dispute requires a recorded offense against the instigator and a lasting grievance.

## Theft, disputes and custody

In the **Town Watch** companion, open **Full Access → Simulation settings**. **NPC theft and disputes** enables resident incidents. **Risk-taking** affects how often residents attempt theft or escalate an argument. **Chance of seeking company** affects accomplice recruitment, and **Chance a theft is noticed** controls detection.

Residents can take an opportunity alone or arrange a theft together, during the day or at night. This release supports theft of carried gold. A partner shares the proceeds. The victim can recognize the theft, a bystander can corroborate it, and an accomplice can implicate their partner. An available guard handles each accused resident individually. They can pay a fine, serve a timed sentence at one of the game's prison destinations, or resist arrest. A complaint can expire if the participants never meet. Guards and protected service or quest residents remain on duty.

Each resident keeps their own trust, fear and grievances toward other people. Two friends can fall out, a third person can take sides or help them make peace, and a quarrel can become a fight. Nearby dialogue and answers about a named resident can reflect that history. In **Full Access → Residents**, select a person and open **History** to see their relationships and recent incidents.

The history labels each event by its source. In the player's cell, a gold transfer, arrest or fight needs confirmation from the game. Fines move actual gold to the guard, custody moves the original NPC, and a fight uses normal game combat. Offscreen, the companion uses simulated purses and records simulated outcomes. A missing game confirmation expires without an invented result. After release, a resident can resume daily life. Resetting residents clears their simulated history. Gold already transferred in a game save follows the game's inventory rules.

## Nearby conversations and greetings

Install the **Water and Greetings** v4.93 PKG and launch its matching Windows companion. In **Full Access → Simulation settings**, enable **Overhear nearby NPC conversations**. When you pass two nearby residents who can see one another, you can hear or read a short exchange. Traveling companions can discuss their destination. Friends, rivals and patrons lingering together have different exchanges. With local-model prewriting enabled, the listener can compose a reply to the actual opening line. The companion has a contextual reply ready if generation takes too long. Walking out of range ends the exchange.

The in-game **PSReal** reply mode selects **Text Only**, **Voice + Text** or **Voice Only**. The companion also lets you turn passerby popups off, choose the system or NPC voice, set speech speed from 100% to 135%, and replace vanilla greetings when a PSReal line is available. Voice Only holds the current speaker through playback. Combat, leaving the conversation or an audio failure releases them. In the Residents tab, **Planned location** shows the companion's simulation and **Last seen in game** records the latest position reported by the game.

In RPCS3, Heddvild and Dralosa Athren both spoke inside Shurdan-Raplay Egg Mine in Voice Only. A separate Text Only encounter showed both speakers by name. On an expedition using the ordinary route scheduler with shortened deadlines, the game reported both original residents at all six stops. Dralosa picked up a loose Temple Key inside the mine and the player's inventory received the agreed 35 gold once.

## Expeditions and resident inventories

The Water and Greetings update includes Expeditions. The companion reads existing Full Access worlds. Keep your Morrowind Data Files folder selected and enable **Full Access** to use the new activities.

Residents can visit other settlements and meet the people who live there. Repeated encounters can develop into friendship, love, dislike or hatred. A pleasant encounter can lead to laughter, an argument to tears, and losing someone they love to grief. Residents can eat food from their simulated packs, gather plants, trade, and accumulate or spend gold. While visible, an eligible resident can switch into other clothing or a compatible weapon they own. Eating and emotional expressions use an available animation with a short text cue. The game can use a general idle animation when a model lacks the specific gesture.

Treasure hunters can set out alone or with someone they met. An outing has a leader, a destination and a sequence of exterior stops ending at an actual cave or mine entrance. Both travelers can appear on the trail before you join them. Ask either traveler **“How did you two meet?”**, **“Where are you headed?”**, or **“Can I join you?”** An accepting party names the destination and the promised gold share. Follow the party and meet a member within sight inside the destination during the search. The companion records the earned share and the game adds it to your gold. You can say **“Leave the expedition”**. Night, severe weather or the loss of a traveler can cut an outing short.

In a loaded mine, each searching NPC can approach and take a loose key, gold or valuable miscellaneous item within reach and carrying capacity. The item moves from the ground into their actual game inventory and appears in **Seen in game** on the next complete report. Owned, scripted and persistent items are excluded. While the PS3 is disconnected, treasure hunting continues using the simulated pack. Resetting Full Access clears simulated belongings. Items already picked up in the game follow the normal save and inventory rules.

### Finding who has an item

Open **Full Access → Residents**, enter an item name or game record ID in **Carrying item**, and press **Search**. You can combine it with an NPC name or reference. Click a column heading to sort all matches, click again to reverse, and use **Previous** and **Next** to page through them. Select a resident and open **Inventory** to see quantities, worn items, and the last game report time.

| Source | What the result tells you |
|---|---|
| Seen in game | The NPC held this item when last observed by your console. A complete new report replaces their old one. |
| Starting items | The NPC's starting record lists this item. This source is shown until the console completes its first inventory report. |
| Simulated pack | The host recorded this item through an activity such as foraging, buying supplies or searching a mine. |

**Sim. gold** is the resident's spending money in the host economy. **Seen gold** is their last reported in-game gold. A dash means the console has yet to report their inventory. **Charisma** uses Morrowind's Personality attribute when observed. **Uptime** counts real time hosted during this NPC life, and **Game age** counts elapsed simulated time. Tracking begins with this update for existing residents. Both clocks start again on an individual reset.

### Expeditions verification

In a controlled RPCS3 outing, Heddvild and Dralosa Athren appeared together in a wilderness cell before the player joined their expedition. Both reached Shurdan-Raplay Egg Mine. Dralosa picked up a loose Temple Key placed in the test mine, and an inventory search by item name returned her as the holder. The game awarded the quoted 35 gold once across repeated syncs. Saving and reloading beside the mine entrance preserved the payment, both original NPCs and the key in Dralosa's inventory. The party reappeared without the player having to move. The run also exercised native clothing and weapon changes.

In unattended simulations, solo and paired hunts arose among 3,441 residents. Sadryn Volos visited Khuul from Ald-ruhn, met local resident Brurid at Thongar's Tradehouse, and set out with Brurid for Panud Egg Mine. Residents formed both loving and hostile relationships. The desktop UI test sorted 223 residents across three pages and found an observed item on the last page. The companion passed 77 automated tests. Physical PS3 testing is pending.

## Full Access for v4.93

Install **Morrowind-HD-PS3-v4.93-Full-Access.pkg** over v4.93. Launch the matching **PlayStation Real.exe** and open **Full Access**. Enable the mode, start the companion, and load a paired PS3 character. The update includes the Frame Packed Options renderer. Full Access is off on first use.

The companion hosts a separate world for each PSReal character in its local SQLite database. With the game connected, it follows the game clock and exchanges bounded observations and plans about every four seconds. With **Advance while the game is disconnected** enabled (the default), the host takes over after 90 seconds without a game update. This includes long pauses in menus. The default offline speed is four game minutes per real minute and can be changed from 1 to 30. Reconnecting preserves the elapsed simulated time even if the game opens an older save in the same character family. Closing the companion or stopping the service pauses this clock. A conversation model is optional for hosting the world. A previously paired character must connect once before its residents can advance offline.

Select the game's **Morrowind Data Files folder** in **Models & voice** for the full population. The host reads TES3 masters and plugins present in the PS3's reported content order to find residents, occupations, arrival points and transport destinations. Residents from missing files can still participate after the game observes them. Home selection uses an identified residence, an indoor starting location, or nearby lodging for an outdoor resident. The NPC Schedule mod supplies its active night hours, bad-weather home rule and exemptions while it is running. The host uses the last known weather when the PS3 is offline.

Residents choose activities according to needs, personality, occupation, company, local venues, means and risk tolerance. Joint outings update both participants. Relationships record conversations, affinity and visits. Hunting, foraging and cave trips produce goods in the simulated economy. NPCs can exchange goods, pay for supplies or drinks, steal coins, or take an available passenger route. Guards, transport providers, merchants with a fixed station, and protected quest actors keep their duties. Hires, followers, combatants and existing orders take priority on the console.

On encounter, the game uses the original NPC reference. Residents can walk to a destination, arrive from another cell, socialize, collect eligible loose ingredients within reach or engage a nearby hostile creature while hunting. Boat and strider journeys, cave loot and ordinary transactions run on the host. Gold and goods from those transactions belong to the simulation. Ask an NPC **“How was your day?”**, **“Who have you seen?”**, or **“What wares are you carrying?”**

Pass-by greetings use prepared local-model lines when available and immediately composed contextual lines otherwise. Appearance, charm, weather, trade, recent activity and past lines can affect the result. The host can use Windows system speech or the configured NPC voices. The PS3 checks distance and visibility again before presenting a line. Text remains available if voice generation or playback fails.

In **Full Access → Residents**, search by name or reference, inspect the character's life, and add, edit or remove stored greetings. **Reset NPC** starts that resident over and removes their relationships. **Reset all NPCs** asks for confirmation and resets every Full Access world on the host. Disabling the mode asks for the same confirmation. The game restores eligible managed NPCs as it receives the reset, deferring busy actors until it can safely move them. Prior PSReal conversations, bodyguard contracts and vanilla quest progress keep their existing lifecycle. Full Access respects the existing 24-real-hour memory reset on observed death. Morrowind controls physical respawning.

### Full Access verification

The packaged Windows companion ran with the game disconnected and the language model stopped. At the accelerated test speed, a resident went for a drink. Reconnecting 96 seconds later with the original save clock preserved the resident's identity, decision, location, belongings and purse. A separate accelerated test exercised eight hours of disconnected server time at the default 4× rate. All 3,441 residents made decisions over 32 game hours. The test recorded 36,787 decisions and 6,925 relationships using Morrowind, Tribunal, Bloodmoon and Patch for Purists.

In RPCS3, the signed game received Heddvild's greeting in Balmora, displayed the subtitle, and started its spoken audio. Disabling Full Access cleared the host state and switched the game out of the mode. Desktop UI checks covered search, adding and editing greetings, removing them, cancelling resets and confirming both reset scopes. The companion passed 72 automated tests. Physical PS3 verification of Full Access is still outstanding.

## Reunion build for v4.93

Install **Morrowind-HD-PS3-v4.93-Reunion.pkg** over v4.93. On Windows, run **PlayStation Real.exe** from **PSReal 4.93 - Reunion** and start the companion. Existing profiles, pairing keys and NPC histories carry over. The in-game tab is still called **PSReal**.

### Recover a missing hire

Stand on dry, open ground outside combat. In **Options → PSReal**, press **R3 twice** within eight seconds, or click **Recall hired guards** twice. Check the count beneath the button. Recalled guards resume following. The command finds existing PSReal hires by their saved reference, even when two hires have the same name or were left in different cells. Equipment, inventory and health stay with the original NPC. Marked posts remain available for later orders.

Recall also works with the companion disconnected or disabled once the pairing identity is stored. It skips dead NPCs, other players' hires, quest followers, combatants and guards away on a job. An explicit recall overrides a guard's previous wait or movement order. If the status says **Need open space**, step away from doors, walls, ledges or nearby actors and try again. Recall never resurrects an NPC.

### Acquaintances and favors

1. Enable **NPC actions**. Ask **“Who can you introduce me to?”** The NPC lists people they can see nearby in the same cell. Shared faction members are marked as guild contacts.
2. Say **“Introduce me to Masalinie Merian as Ren.”** You can also say **“Introduce me to your guild contact as Ren”** when there is one unambiguous guild contact.
3. Check the proposed recipient and name, then say **“Yes, introduce me.”** Only the named recipient learns the chosen alias. Confirm while they are still present, within five minutes, as the next turn. You can cancel with **“Don't introduce me.”**
4. Speak to that person and ask **“Who introduced me?”** Giving them a different name directly takes precedence for greetings. No personal details or promises are passed along.

Say **“I owe you a favor, a meal”**, **“What favor do I owe you?”** or **“Settle our favor.”** Each NPC remembers one outstanding player-declared promise per character. Settling it records your word and does not transfer an item or advance a quest.

### Stereo output and edge shimmer

In the **Frame Packed Options** build, choose **1080p / 24 Frame Packed 3D** in the Video display profile list, press **OK**, and restart. Confirm the picture on the TV. The game checks the HDMI timing and falls back to supported 720p packed or 2D output when necessary. The separate 720p frame-packed profile is still available. Highlight **Frame packing** in **Video → 3D** to see the negotiated result.

While 1080p frame packing is active, **Options → Video → 3D → 1080p FP world resolution** offers **Native 1080p**, **Adaptive**, **Fixed 900p**, and **Fixed 720p**. The setting applies as you return to gameplay. Native draws each eye at 1920×1080. The fixed modes draw the world at 1600×900 or 1280×720, then upscale before drawing the 1080p HUD. Adaptive moves among the same three sizes in response to frame time. **1080p FP buffering** offers **Double** and **Prefer triple**. Triple needs one additional display buffer and falls back to double if allocation or registration fails.

**1080 OU edges → Smooth** renders each eye at 1920×1080 and averages the rows into its 1920×540 half of the OU signal. Fine horizontal lines and distant oblique textures benefit most. This uses more RSX memory and GPU time, and overrides reduced world resolution in that mode. **Fast** restores the original half-height path on restart. Smooth falls back to Fast if the eye targets cannot be allocated. This setting does not repair intersecting meshes or change the underlying art.

The [Reunion test report](https://github.com/kevums/Morrowind-HD/blob/main/docs/psreal-reunion-verification.md) records the physical console timing, emulator tests, and limitations.

## Guard Orders build for v4.93

Install **Morrowind-HD-PS3-v4.93-PSReal.pkg** over Morrowind HD v4.93 Packed Dialogue. Close the older Windows companion, open **PlayStation Real.exe** from the same **PSReal 4.93 - Guard Orders** folder, select your usual profile and click **Start companion**. The window title includes **Guard Orders (4.93)**. It uses your existing models, pairing and history. On PS3, connect in **Options → PSReal** and enable **NPC actions** for guard commands. For speech, check your assigned NPC speak button under **Options → Audio → Microphone**. You can also use **PSReal - Type a message**.

The package keeps the v4.93 version number. Compared with Packed Dialogue, only **USRDIR/EBOOT.BIN** changes. Keep a separate save from before the update if you might switch back. Older builds skip a guard’s new saved orders and may leave that guard standing without a way to resume the contract.

### Recognition and follow-ups

Say **“My name is Ren”** or **“Call me Nine-Claws.”** After a completed PSReal exchange, reopening dialogue with that NPC adds a return greeting to the history. The greeting is text only. An NPC who never learned a name can recognize the meeting. Each NPC remembers the name or alias you gave them. Two guards with the same title can be different people. Player profiles, characters and the existing 24-hour NPC death reset still apply.

Try **“Do you remember me?”**, **“What did I tell you about my sister?”** or **“Where did we leave off?”** The companion can recover introductions and multiple personal details from old transcripts without rewriting them. The recap quotes both speakers from a recent exchange. Short questions such as **“Why?”** keep recent dialogue in order. A new subject can bring an older relevant exchange back into the conversation. The model can still misunderstand a question or repeat itself.

The companion and in-game edit field accept up to 1,200 characters. The PS3’s built-in keyboard can impose a shorter limit. The companion keeps the entire current message and trims older material first. It can retain complete sentences from a cut-off reply or retry once with a smaller prompt. A busy companion or dropped connection can trigger a retry with the original turn ID. If a reply still fails, reopen **Type a message** in the same dialogue to edit or resend what you said. Leaving dialogue cancels the request on the console.

### Hired bodyguards

Try **“Will you be my bodyguard for 100 gold?”** A resident can refuse or make a counteroffer. Once a contract is active, give one order at a time in dialogue. These orders cost no additional gold. Check the game’s confirmation below the NPC’s reply. Close dialogue to let the guard walk.

| Say or select | Result |
| --- | --- |
| “Carry my items”, “Give my items back”, or **Companion Share** | Opens both inventories. With a DualShock 3, press L2 for your inventory, choose an item with the D-pad and press Cross to give it. Press R2 to return to the guard’s inventory and Cross to take an item. Choose the count for a stack. |
| “Wait here” or “Hold position” | The guard stays at their current spot. |
| “Go north”, “Head southwest”, or “Walk east and wait there” | The guard walks to a nearby connected point in one of eight compass directions and stays there. Indoors, directions use map north. |
| “Mark this room as study” | Records where **you** are standing. Repeating the command updates that post. Each guard can remember eight posts in total across all areas. |
| “Go to the study” | Walks to a previously marked spot in the same game area and waits. |
| “List rooms”, “Forget post study”, or “Guard status” | Lists local posts, removes a label or reports the guard’s current duty. |
| “Follow me” | Resumes the original follower contract. |
| “You’re dismissed” | Prompts you to retrieve your belongings. Say “Yes” to end the contract and clear this guard’s posts. |

Companion Share uses the NPC’s real inventory, including their own gear and gold. A guard can equip or use items. Watch the weight bar and take your gear back before dismissal. Keep quest items yourself. Only PSReal hire contracts grant these new orders. Existing scripted companions retain their usual sharing rules.

Room names can contain up to 24 English letters, digits, spaces or hyphens and must begin with a letter. Routes stay in the same cell, the game’s term for an interior or outdoor map section. They require nearby connected path points. A guard cannot independently pass through a loading door by room name. A missing route leaves the current order intact. If the guard gets stuck walking, they can abandon the walk and resume following. Moving and standing both suspend the normal follower AI. Speak to the guard in person to change orders.

### Verification

The signed game ran in a private RPCS3 title. Heddvild kept her waiting order and post after a cold restart, went north, returned to a marked spot, and reached a marked study inside Balmora’s Guild of Mages. One potion moved to her inventory, survived a reload and returned to the player. A 1,200-character test message received a busy response and lost its first successful reply. The console made three requests with the same ID, displayed the reply and left one row in the history. The local Qwen starter model answered “Why?” about the same subject. The test supplied the microphone transcripts and hire consent. RPCS3 needed a restart after an idle Windows thread creation failure. Physical PS3 testing remains open.

Results and checksums (original local evidence) · Return greeting (original local evidence) · Room order (original local evidence) · Inventory after reload (original local evidence)

For clients using the HTTP protocol below, add `"recognition":true` to a relationship request to receive an optional `greeting`. Plain text puts the score first and the greeting on a second line. Requests without that option still receive just the score.

Advertise an eligible hire by adding `"bodyguard":{"posts":["study"],"status":"I'm following you."}` to the turn's action context. List only local posts. A guard approval has kind `guard`, zero gold and an `order`, such as `post:study`. The plain text header value for that example is `guard 0 post:study`. Include the exact order in the claim. Only `APPLY` authorizes execution. The game checks eligibility and resolves directions and post names locally. An order can open the inventory window. Only the player selects the items to transfer.

### Proposed NPC actions

| Priority | Example | What the game would need to do |
| --- | --- | --- |
| 1. Point and patrol | “Patrol between the gate and the study. Tell me if anyone approaches.” | Mark a post with the aiming cursor. Save the route and report only actors the guard actually saw. Allow interruption and recall. |
| 2. Deliveries | “Take these three potions to the healer and bring me a receipt.” | Let the player pick cargo and a specific recipient. Keep cargo separate from personal stock, record who received it and return undelivered items. |
| 3. Conditional aid | “Use one of these potions if I fall below half health.” | Reserve approved supplies, limit uses, consume each dose once and report when supplies run out. |
| 4. Escort through doors | “Take me to the guild hall by the safest known route.” | Link known cells through usable doors. Pause at locked doors and give the player a choice of route. |
| 5. Introductions and favors | “Introduce me to your guild contact as Ren.” | With permission, share the chosen name with one acquaintance. Remember the introduction, its source and any outstanding favor. |

These are design proposals. Pointing and patrols can reuse the saved posts. Deliveries should start within one cell until routing through doors and recovery of missing cargo are reliable.

## Earlier v4.43 setup and reference

The following sections describe the original v4.43 release. Use the instructions above for the Windows Guard Orders build. From v4.67 onward, a retrieved PSReal disposition also adjusts the NPC’s in-game disposition.

### First conversation

1. Install the **v4.43 PSReal update** over an existing Morrowind HD v4.14 or later installation.
2. Close the previous desktop companion and open **PlayStation Real** from the v4.43 Windows release or the matching Mac release. The app reuses your installed models, pairings, profiles and conversation history. Keep the computer and PS3 on the same home network.
3. On a fresh computer, open **Models & voice**. Select **Install starter model & speech recognition** and then **Install Morrowind voice synthesis**. Select the **Data Files** directory from your desktop copy of Morrowind. It should contain `Morrowind.esm` and the loose `Sound/Vo` recordings. Both installers download their models once. The Windows installation prepared with this build already has the models.
4. On **Connection**, choose **Morrowind HD**, select or create a player profile, and click **Start companion**. Wait for **Listening**. The window shows the desktop IPv4 address and pairing code. If the operating system asks, allow the companion to accept connections on your private network.
5. On the PS3, open **Options → PSReal**. Use **Square** to enter the desktop address, **Triangle** to enter the numeric code, and **Cross** to connect. Use the address on the same network as your console if several are listed. The default TCP port is `4765`.
6. In **PSReal**, select **Replies** or press **D-pad Left/Right** to cycle the saved output preference. **Text + voice** is the default and displays a reply as soon as it is ready. **Text only** skips speech synthesis and playback. **Voice only** speaks the reply and shows a fallback caption if audio fails. This preference applies to generated NPC answers.
7. Open **Options → Audio**, press **Triangle** to open **Microphone**, and enable a talking mode. With push-to-talk, open a normal conversation with an NPC, hold your **NPC speak** button (L2, or Navigation L2 with Move + Navigation, by default), speak, and release. You can also select **PSReal - Type a message**. Microphone or keyboard input can be used with any of the three reply modes.

The microphone uses the device selected in the PS3 XMB audio settings. The microphone menu has two talk buttons per controller layout: **Player speak** talks during gameplay, and **NPC speak** talks in a conversation and runs the microphone test. To assign one, highlight its row, press **Cross**, and press the button you want; **Circle** cancels. D-pad Left/Right cycles **Unassigned** and every supported button. The defaults are **L1** (Player speak) and **L2** (NPC speak) on the DualShock 3, and **Navigation L1** / **Navigation L2** with Move + Navigation. Two Move starts with both unassigned, so you choose them. NPC speak can use L1, L2, R1, R2, L3 or R3 on the DualShock 3, Navigation L1, L2 or L3 or the Move's **Square** or **Triangle** with Move + Navigation, and **Square** or **Triangle** on either controller with two Moves; Player speak can use any button. A talk button replaces its normal action only in Push to talk and Toggle modes, and only where it is used (gameplay for Player speak, conversations and the microphone menu for NPC speak). A **Microphone** action assigned in **Controls → Move bindings** still takes priority over Player speak. Push-to-talk records while held, toggle switches on or off with a press, and voice activation follows the threshold.

The typed message field opens below the dialogue history. On the PS3 keyboard, press **Start** to accept the text. When the text appears in the field below the history, press **Cross** on the typing topic to send it. **Select** on the **PSReal** tab disables companion conversations.

## Disposition in the dialogue window

With PSReal enabled, the bar shows how this NPC feels about the current player and character. The first meeting starts from the NPC’s current vanilla disposition. A warmer or cooler exchange moves the PSReal score by two points in either direction, within 0–100. A neutral exchange keeps the score. When upgrading from v4.41, the companion carries forward the last observed vanilla disposition and earned rapport to set the initial PSReal score.

Switching PSReal off returns the bar to the game’s current disposition, including changes from ordinary persuasion. Switching it on again retrieves that character’s saved PSReal score. Vanilla persuasion, services and quest checks continue to use the game’s own disposition.

## Sharing the server

Once paired, the console checks the saved address during play. If the connection drops mid-conversation, it retries with increasing delays up to 30 seconds. It resends the original turn ID, so an answer that was already saved is returned once to the game. Leaving the dialogue cancels its pending request. Selecting **Disable** stops reconnection, and a rejected pairing key requires entering the current code. If the desktop model worker exits while the companion is running, the app restarts the worker and retains the same listener and player profiles.

On the desktop **Clients** tab, create one client for each person you invite. Give them the host address and **their own pairing code**. Keep the code on the main Connection tab for your own selected desktop profile. A guest code follows that guest across reconnects and changes of IP address. Each guest can have several characters. Two guests can use identical character names, save IDs, and NPC IDs and still have independent histories. Rotating a guest’s code retains their history. Revoking it ends access for new requests.

Other PS3s and HTTP clients can connect over a LAN or a routed private network. For another household, use a VPN route to the host, including a VPN-capable gateway on the PS3 side. The PS3 needs a reachable IPv4 address. Pairing codes and audio travel over HTTP inside that network. A native HTTP client can also connect through a separately configured HTTPS reverse proxy. The app shares a single model worker, so simultaneous turns queue and a busy server can request a retry.

### HTTP clients

Send the client's code in the `X-PSReal-Key` header on every request. `GET /v1/status` checks pairing. `POST /v1/turn` accepts a JSON object like the one below. Use a stable local character ID for `player_id`, a persistent actor instance for `npc.id`, and a new globally unique `turn_id` for each utterance. Reuse that ID if a request needs retrying.

```json
{
  "player_id": "character-01",
  "turn_id": "144e82d8-2716-46fa-ab36-e6cea21d5583",
  "npc": {
    "id": "heddvild@0.42",
    "base_id": "heddvild",
    "name": "Heddvild",
    "race": "Nord",
    "sex": "female",
    "profession": "Barbarian",
    "location": "Balmora",
    "disposition": 45,
    "topics": ["Background", "Balmora"]
  },
  "text": "My name is Darren."
}
```

Send `Content-Type: application/json` and `Accept: application/json`. The response contains `turn_id`, `reply` and `relationship`. The relationship includes `psreal_disposition` (0–100), `game_disposition` (the last stored vanilla observation, or null) and `rapport` (−8 to +8). Each successful turn also returns its PSReal score in the `X-PSReal-Disposition` response header. Clients requesting `text/plain` receive the spoken line in the body.

To display the current score when an NPC window opens, send `POST /v1/relationship` with the same pairing header and a JSON body such as `{"player_id":"character-01","npc":{"id":"heddvild@0.42","disposition":45}}`. Pass the native game disposition as the starting value. Clients without that observation start at 50. The response is the relationship object, or a bare integer with `Accept: text/plain`. Opening a dialogue creates no conversation turn.

For speech input, post a mono 16 kHz signed 16-bit PCM WAV to `/v1/transcribe` using `Content-Type: audio/wav`, then submit its returned `text` as the utterance. For a spoken response, fetch `GET /v1/audio/<turn_id>` with the same client code shortly after the turn. Written-only clients can display `reply` immediately. Spoken-only clients can play the WAV. The audio cache holds recent replies, and the database retains the conversation after cached audio expires.

An external game client opts into actions by including `action_context` in a turn. For example, `{"available":["dice","hire"],"gold":75,"npc_gold":10}` advertises two operations the current NPC can perform and the two actual purse balances. A conversation-only client can omit this field. A negotiated price or refusal is ordinary dialogue. Only an accepted offer carries a JSON `action` or the plain-text response header `X-PSReal-Action`. Before changing the world, post `turn_id`, `npc.id`, `player_id`, `kind` and `gold` to `/v1/action/claim` with the same credential. Only `APPLY` authorizes the native operation. `USED` means the claim has already been consumed. Recheck the current actor, inventory, funds and opt-in locally before applying it.

For a collection job, advertise `gather` and supply `resources` such as `[{"id":"ingred_comberry_01","name":"Comberry","quantity":2}]`. Include the approved `resource_id` and `quantity` in the claim. The plain-text action header for gathering carries the gold, quantity and hex-encoded UTF-8 record ID in that order. For armor work, advertise `repair` with `repair_id` bound to the exact equipped item and its `repair_name`. Advertise `treat` when the visitor is wounded and the NPC can supply a healing dose.

Authenticated responses carry `X-PSReal-Client`, an opaque identity that survives rotation of a guest's pairing code. Include it as `X-PSReal-For-Client` when retrying a turn so it cannot reach a different primary profile. An external client reporting a death sends `{"event":"death","death_id":"unique-id","dead_at":1893456000,"player_id":"character-01","npc":{"id":"heddvild@0.42"},"client_tag":"…"}` to `POST /v1/lifecycle`, substituting the observed Unix UTC timestamp and authenticated identity. Retry with the original event ID and time. Deliver pending death events before opening the next conversation with that NPC. The PS3 handles this automatically after its first successful connection to a v4.43 companion.

## What an NPC knows

The game supplies the current actor, profession, faction, cell, available topics and recent stock dialogue. It looks up background, trade and up to five local topics through the same dialogue filters the game uses for this NPC. This lets a resident pass along a rumor or local advice they can give in the original game. When asked about an unfamiliar person or technology, the resident can say they have never heard of it. Improvised lines can still contain mistakes.

Each actor keeps a separate conversation history for each desktop player profile and PS3 character. A new character receives an identity on first use, even before saving. The game writes that identity to subsequent saves. Existing characters keep the identity associated with their save directory. Reloading a save in the same family keeps the companion’s accumulated memories. The desktop profile label stays private. An NPC can ask for a name, remember an alias, and recall details the player shared with that NPC. The companion can recover an explicit introduction from an older conversation. It preserves the transcript, checks which speaker said each line, and filters suspect earlier replies before using them in a new turn.

Voice synthesis uses a recording linked to the NPC when the installed game has one, falling back to a matching shared race and sex voice. The game data supplies the performance reference and its transcript. New sentences are synthesized, so pronunciation, accent and resemblance vary. An NPC with a custom voice can be given a local reference in the voice map.

## Asking an NPC to act

Connect to the companion and turn on **NPC actions** in **Options → PSReal** with D-pad Up or Down. Actions start off. Make an offer by microphone or in the typing field. The NPC can accept, refuse, or name different terms. A counteroffer needs your agreement before the game can deduct gold. Read the game’s outcome in the dialogue history.

| What you want | What to say | What happens |
| --- | --- | --- |
| Hire a bodyguard | “Will you be my bodyguard for 100 gold?” | The game pays the NPC and starts OpenMW’s follower AI. They travel with you, and the game’s ordinary ally-combat rules govern their response to threats. “You’re dismissed” ends the contract. |
| Play dice | “Play a round of dice for 5 gold.” | You and the NPC each roll one die. The higher roll wins the stake. A tie keeps both purses intact. |
| Pay for an outfit change | “Take your clothes off for 100 gold.” | The NPC decides whether to agree. Removed clothing stays in their inventory. |
| Send a scout | “Scout the area for 50 gold.” | If a local route is available and the NPC agrees, they head out and return. Ask “How did the patrol go?” for their report. |
| Commission a collector | “What can you gather here?” or “Gather two comberries for 30 gold.” | Order up to five units of one loose, unowned ingredient in the current cell. Speak to the collector after they return to receive the items. |
| Visit a field medic | “Can you treat my wounds for 20 gold?” | A trained NPC or potion vendor with a healing potion can give you a dose. The potion leaves their inventory and restores your health through its usual in-game effect. |
| Pay for armor repair | “Can you mend my armor for 50 gold?” | A qualified NPC can mend your most damaged piece of worn armor. The job consumes one use of their repair tool. The condition gained depends on skill and tool quality. |

For a first armor job, try Meldor in his armorer’s shop in Balmora while wearing damaged armor. For treatment, try Scelian Plebo at the Imperial Shrine in Wolverine Hall while wounded. Both NPCs carry the relevant supplies in the original Morrowind data. Current inventory, disposition and negotiated terms still matter.

The fee for a scouting or gathering job is paid when the NPC sets out. If someone takes the ingredients first, the collector can return empty-handed. If you lack carrying capacity when they come back, make room and talk to them again.

The companion handles conversation and remembers the agreed terms. The PS3 checks eligibility and funds again before moving items, transferring gold or starting AI. If the game loses contact while claiming an agreement and cannot confirm the result, it leaves the action unexecuted and reports that in dialogue. You can make a fresh offer.

A scouting job uses a local route in the departure cell. While the scout is loaded, OpenMW handles travel, encounters with hostile creatures, recovery and the return trip. If you play elsewhere, the PS3 tracks progress along the route and saves it with your game. Menus, waiting and time with the game closed do not advance the patrol. The scout can report a defeated creature when the game observed its death. Switching off NPC actions or PSReal cancels an active patrol. A living scout you already hired resumes following you when the patrol ends.

After pairing, the game records the time it observes an NPC die. At 24 real-world hours, PSReal clears that NPC’s memory, disposition and action agreements for the affected character. The clock includes time with the game or companion closed. If PSReal was switched off or disconnected, the game delivers the recorded death on reconnection, using its original time. A future meeting starts from the current vanilla disposition. Morrowind controls whether and when the NPC respawns.

## Files and troubleshooting

The app stores settings, local models, the model worker log, `clients.sqlite3`, and `players.sqlite3` in `%LOCALAPPDATA%\PlayStation Real` on Windows or `~/Library/Application Support/PlayStation Real` on Mac. Back up both databases and settings together to preserve identities and memories. The model worker listens only on the computer’s loopback address.

If pairing fails, check that the app shows **Listening**, that the code matches, and that the desktop firewall allows TCP 4765 on the private network. If the port is in use, close the app, change the numeric `port` in its `settings.json`, and restart. Enter the displayed address including the port on the console. If a subtitle appears without audio, check the message at the bottom of the app, the selected Data Files directory, and the NPC voice map. A typed message can help distinguish a microphone problem from a model or playback problem.

The starter language model is Qwen2.5-1.5B-Instruct Q4_K_M. To use a different instruction-tuned GGUF, select its file under **Models & voice**. The language model and speech models run locally after installation. [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) · [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) · [sherpa-onnx ZipVoice](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models)

## Development

The v4.43 PS3 update is 116,105,792 bytes. Its SHA-256 is `c1e180aaa1ac70cb17d1f7968b133f59a9ae272cdbbf3cf5e2606ea284eea8fb`. The packaging check verifies the **PSReal** spelling in the linked game executable. RPCS3 displayed it in the tab, connection status, dialogue title, disposition bar and typing topic. Package verification (original local evidence) · Options tab (original local evidence) · Dialogue window (original local evidence)

The release reloaded a save made while the collector was carrying two ingredients offscreen. It retained both items after a second save. Meeting the collector transferred exactly two comberries from NPC to player, preserving the loose and merchant-owned stock in the cell. Reloading after delivery left the player’s count unchanged. A fresh collection from a stack of three preserved distinct object IDs for the remaining berry, the merchant’s berries and the collected goods across saves. Save and delivery replay (original local evidence) · Inventory and world object IDs (original local evidence)

In the bodyguard trial, Heddvild closed the gap to the player from 1,063 to 657 game units. When a hostile rat targeted the player, her native AI switched from following to fighting that rat. On a separate solo patrol, she fought another rat, recovered from 56 to 64 health at rest, and returned within 44 game units of her departure point. The tests also exercised offscreen progress, saving while paused and retrying an unacknowledged death notification. NPC lifecycle field checks (original local evidence)

In the v4.43 RPCS3 jobs check, Heddvild walked about 994 game units to collect two loose comberries. The player received both when she returned, and four merchant-owned berries remained in place. In the service checks, a healing potion left her inventory and the player reached 45 health. One hammer charge raised an equipped iron cuirass from 10 to 58 condition. These game tests used a private save and controlled negotiation responses. The packaged Windows companion was tested separately with the starter language model. Jobs and inventory results (original local evidence) · Delivery in dialogue (original local evidence)

In the v4.42 RPCS3 dialogue check, a controller-typed turn raised Heddvild’s test PSReal score from 73 to 75. Disabling the companion displayed the native 45, and reconnecting restored 75. The microphone checks used a virtual input for recorded speech and a separate run with the input disabled. Dialogue and screenshots (original local evidence) · Microphone test results (original local evidence)

From the repository root, run `python tools/playstation_real/app.py` with Python 3.12 or newer and Tk. Run `python -m unittest discover -s tools/playstation_real/tests` for the desktop tests. In a host CMake build with `BUILD_TESTING=ON`, build `psreal_voice_test`, `psreal_reconnect_test` and `psreal_lifecycle_test`, then run `ctest -R '^psreal_' --output-on-failure` from the build directory. The Windows release uses PyInstaller in windowed one-file mode. The Mac bundles include their matching CPython and Tk runtimes. The packaging recipe is in `tools/playstation_real/package_macos.py`.

In the port’s WSL build environment, build the v4.43 native units and update package from the repository root.

```sh
python3 -B tools/build_in_world_options.py --psreal
python3 -B tools/build_psreal_dialogue.py
python3 -B tools/build_psreal_lifecycle.py state
python3 -B tools/build_psreal_lifecycle.py death
python3 -B tools/build_psreal_mic.py
python3 -B tools/build_psreal_update.py --revision local
```
