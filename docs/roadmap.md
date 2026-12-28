# Roadmap and future potential

These are project directions. They need implementation and verification before they become release capabilities.

| Opportunity | What it would enable | What to verify |
| --- | --- | --- |
| Console acceptance suite | Repeatable checks for microphone and controller layouts, in-game audio, recovery, dialogue and world sync on a physical PS3. | Clean install, existing saves, cold pairing, dropped connections and long play sessions. |
| Release parity | Matched Windows and macOS releases, reproducible packaging, documented tool versions and cross-version compatibility. | Clean-machine startup on Windows, Intel Mac and Apple Silicon with and without optional speech tools. |
| Client contract | A small versioned protocol and a desktop simulator for testing clients without a PS3. | Backward compatibility, bounded payloads, replay, cleanup and deterministic failures. |
| Dialogue grounding | More precise selection of verified topics, clearer knowledge boundaries, and stronger separation of rumor from observation. | Lore accuracy, context isolation between characters and confirmation for actions. |
| Speech and accessibility | Better turn latency, voice assignment, device diagnostics, multilingual exploration and accessible captions. | Latency budget, voice consent and provenance, locale coverage, interruption behavior and text-only usability. |
| Resident simulation | Better labor and travel scheduling, richer inns and supply networks, parallel orders, expanded mod profiles and stronger reconciliation. | Conservation of items and gold, repeatable routes, quest protection, host memory and long-running stability. |
| Inspection and recovery | Better event timelines, state exports, backups, schema migration checks and controls for individual simulated worlds. | Repairability after crashes, restoration of the correct character and preservation of actual game saves. |
| Model portability | Pluggable local inference, speech adapters and configurable device profiles. | Clear model capabilities, predictable fallback, no accidental data sharing and measurable performance on supported hosts. |

Keep the game authoritative for native effects. Represent each proposed action with explicit eligibility and confirmation. Validate every new simulation mechanic for conflict with ordinary quest, inventory, travel and save behavior.
