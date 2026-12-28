# Current implementation

The desktop app uses Tkinter and SQLite. Its runtime starts a loopback inference worker, initializes the speech adapters and opens the paired console bridge. The PlayStation 3 runtime handles input and playback, supplies dialogue and world observations, and authorizes effects using current game state. The bridge uses HTTP on the local network. The inference process has a separate loopback address.

| Feature | Current behavior |
| --- | --- |
| Dialogue | Typed or transcribed speech goes to a local model with the actor, disposition, place, and available game context. The host stores turns and relationships by client, player character and actor. Retried turns can return saved responses. Vanilla topics, services, and quest choices remain accessible. |
| Speech | Console push-to-talk and toggle support configurable gameplay and dialogue buttons. Supported output includes text only, speech and text, and speech with fallback captions. The voice path can use configured references from the owner's installation or other supported local voices. The app provides starter model, recognition and voice setup. |
| Native actions | The companion negotiates offers such as bodyguard jobs, dice, patrols, collecting ingredients, field treatment, repairs and clothing changes. The console checks eligibility, current actor, belongings and available funds before applying an accepted action. A consumed claim cannot be applied again. |
| Resident worlds | Optional Full Access hosts a separate SQLite world per character. It reads supported TES3 data and exchanges bounded plans and observations with the console. The host can advance the world while disconnected if enabled and left running. Current game observations help reconcile earlier plans. |
| Daily life | Residents choose routines from needs, occupation, social state, location, weather and available resources. Activities include meals, visits, seating, purchases, gatherings and expeditions. Protected or busy game actors can retain their existing duties. |
| Travel | Routes can use roads, walking points, doors, landings and existing transport services. Detours and waiting handle some blocked approaches. Eligible NPCs can follow the player's lead, resume their own route, change pace, discuss transit or step aside. |
| Expeditions and freight | Solo and group expeditions track rendezvous, participation and payment. Freight orders track supply, demand, delays, damage, handoff and return. Nearby eligible NPCs can collect items. Confirmed native changes and simulated goods are tracked separately. |
| Social and watch | NPCs can trade news, leave messages, relay reports, quarrel or reconcile. The simulation includes theft, witnesses, guard handling, fines and custody. Physical outcomes require console confirmation where supported. |
| Ambient voice | Nearby actors can offer greetings or exchange lines with each other. Some directed openings support a brief street reply window. Visibility, distance, menus and combat affect delivery. Prepared replies and contextual fallbacks cover some model delays. |
| Desktop dashboard | The character selector defaults to the most recently played character. The Residents view supports searches, sorting, inventory source filters, relationship history, locations and reset controls. Starting, last observed and simulated items have distinct meanings. |
| Lifecycle | Pairing codes and profile identity map requests to local state. Reconnection can replay pending events using their original IDs. Death reports support timed cleanup of the affected actor's memories and agreements, while Morrowind governs respawn. |

## Source map

- **Desktop shell** lives in app.py, runtime.py and clients.py. These modules handle UI state, settings, worker lifecycle and client registration.
- **Dialogue and bridge** live in bridge.py, engine.py and actions.py. The bridge handles status, transcription, turns, relationships, action claims, world exchange, lifecycle reports and delivery of cached reply audio.
- **Speech** spans setup_models.py, setup_voice.py, voice.py, voice_level.py, world_speech.py and the ambient preparation modules.
- **Resident host** starts in full_access.py, world_catalog.py and world_panel.py. Supporting modules cover schedules, inventories, social state, journeys, roads, obstacles, supply, local life, incidents, expeditions and town watch.
- **Console integration** is represented by the native headers and dialogue patch in console/. Its implementation relies on the OpenMW PS3 port for game, controller and renderer services.

## Verification and local data

The Windows app uses the PlayStation Real directory under LOCALAPPDATA. The Mac app uses the same named directory under Library/Application Support. Each contains local settings and SQLite databases. Companion releases reuse compatible local profiles. Models and voice references are configured separately.

The desktop suite covers routing, dialogue, speech helpers, replay, negotiation, residents, journeys, directions, errands, incidents and lifecycle behavior. The 5.39 notes cover the character selector and packaged Windows launch. The [historical guide](history.md) records earlier emulator checks and their scope. Current physical PS3 coverage and compatibility of the earlier Mac builds with the latest console changes are unverified.
