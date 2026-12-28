# PSReal Reunion gameplay verification

## Guard recovery and social behavior

* In a private RPCS3 test, two guards were hired, left in another cell, saved and reloaded. With the desktop connection disabled, the PSReal menu reported **Recalled 2**. The original hires resumed following, both contracts survived the next save, and Heddvild retained her carried inventory.
* The latest console save contained two separate hires named Imperial Guard. One had a living actor record. The guard moved to Mzuleft had a death flag and a recorded time of death. In a private copy of that save, the living guard was recovered on an open road. The dead NPC was left alone. The emulator's content set differed from the console's, and the console save itself was never altered.
* Through the in-game dialogue and the desktop service, Heddvild offered four visible contacts in the Balmora Mages Guild. After explicit confirmation, Masalinie Merian greeted the player as Ren and named Heddvild as the introducer. A meal promised to Heddvild remained private to her.
* All 65 desktop tests passed, including consent, expired or ambiguous introductions, save and profile isolation, favor settlement, and retry handling. The host-side C++ tests for lifecycle, reconnection, voice and packed display policy also passed.

