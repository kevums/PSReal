![PlayStation Real Compatible](assets/psreal-banner.png)

# PSReal

PlayStation Real is the Windows and macOS companion for Morrowind HD on PlayStation 3. It adds typed and spoken NPC conversations, locally generated replies, negotiated game actions, and an optional resident simulation. Morrowind HD supplies the PS3 menus, microphone and controller support, and applies game actions through OpenMW.

The current Windows companion is **5.39**. Its People table shows one character at a time, initially the most recently played character. The Intel and Apple Silicon macOS downloads are earlier builds under their original version labels.

[Companion downloads](../../releases/tag/v5.39) · [Morrowind HD 5.41](https://github.com/kevums/Morrowind-HD/releases/tag/v5.41)

## Get started

1. Launch the companion on the computer. Keep the computer and PS3 on the same local network.
2. In **Models & voice**, install the starter model and speech recognizer if you want generated dialogue and voice input. Select your PC copy of **Morrowind Data Files** for catalog-backed simulation or compatible voice references.
3. In **Connection**, choose or create a player profile and select **Start companion**. In Morrowind HD, open **Options → PSReal** and enter the displayed IPv4 address and pairing code. The default port is TCP 4765.
4. Open normal dialogue and select **PSReal – Type a message**, or enable microphone input and assign a speak button. Choose text, voice, or both for replies.
5. Enable **NPC actions** to negotiate supported jobs and services. Enable **Full Access** separately for per-character resident simulation.

## Project documentation

- [Implementation and feature reference](docs/implementation.md)
- [Historical feature and integration guide](docs/history.md)
- [Roadmap and future potential](docs/roadmap.md)
- [Windows 5.39 release notes](docs/5.39-windows.md)
- [Credits](docs/credits.md)

## Run from source

Use Python 3 with Tk available. From the repository root:

```sh
python desktop/app.py
python -m unittest discover -s desktop/tests
```

The desktop directory includes the Python application, tests and macOS packaging helper. The console directory contains PSReal integration headers and the dialogue overlay. Build the complete console application through the Morrowind HD project. Supply game data and optional models locally. The application creates its own settings, pairing information and SQLite databases.

PSReal is an independent fan project. PlayStation is a Sony Interactive Entertainment trademark.
