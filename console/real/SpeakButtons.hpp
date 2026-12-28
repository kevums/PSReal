#pragma once

// Claude (2026-12-08, v4.76): the two PSReal talk buttons of Options > Audio > Microphone.
//   Player speak  talks during gameplay.
//   NPC speak     talks in a PSReal conversation, and tests the microphone on the Microphone page.
// Each input profile keeps its own pair. Defaults (v4.78): Unassigned on every layout (the player picks; Circle while
// a row waits for a press clears it again). v4.76 defaulted DualShock 3 L1 / L2 and Nav L1 / Nav L2. A talk button leaves its normal role only while the microphone is in Push to talk or Toggle
// mode, and only on the screens its role uses. A "Microphone" action assigned in Controls > Move bindings still wins
// over Player speak on the Move layouts and keeps its button there, as before.
//
// Saved in USRDIR/config/psreal-speak.cfg as list positions, never as enum values: units of this executable are built
// against two InputContracts.hpp revisions whose PhysicalControl::Count differs. For the same reason every function and
// table here has internal linkage; only the settings word and the capture handshake are shared.
// Replaces TalkButtons.hpp (the old NPC talk choices) in the four units that read the talk buttons.

#include "../audio/ClaudeMicrophone.hpp"
#include "../input/InputContracts.hpp"

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>

namespace OpenMWPS3::Real::Speak
{
    using Profile = Input::InputProfile;
    using Button = Input::PhysicalControl;
    enum class Role : unsigned { Player, Npc };

    // DualShock 3 buttons as SDL reports them (SDL_GameControllerButton). L2 and R2 are SDL axes and get ids past
    // the buttons.
    inline constexpr std::uint8_t PadNone = 0xff, PadL2 = 0xf0, PadR2 = 0xf1;
    struct Pad
    {
        std::uint8_t sdl;
        const char* name;
    };
    static constexpr Pad padPlayer[] = { { 9, "L1" }, { PadL2, "L2" }, { 10, "R1" }, { PadR2, "R2" }, { 7, "L3" },
        { 8, "R3" }, { 4, "Select" }, { 2, "Square" }, { 3, "Triangle" }, { 0, "Cross" }, { 1, "Circle" },
        { 11, "D-pad Up" }, { 12, "D-pad Down" }, { 13, "D-pad Left" }, { 14, "D-pad Right" } };
    // A conversation and the Microphone page keep the d-pad and the face buttons for the menu.
    static constexpr Pad padNpc[] = { { 9, "L1" }, { PadL2, "L2" }, { 10, "R1" }, { PadR2, "R2" }, { 7, "L3" },
        { 8, "R3" } };
    static constexpr Button navPlayer[] = { Button::NavL1, Button::NavL2, Button::NavL3, Button::NavCross,
        Button::NavCircle, Button::NavDpadLeft, Button::NavDpadRight, Button::MovePrimarySquare,
        Button::MovePrimaryTriangle, Button::MovePrimaryCross, Button::MovePrimaryCircle, Button::MovePrimaryMove,
        Button::MovePrimaryTrigger };
    static constexpr Button navNpc[] = { Button::NavL1, Button::NavL2, Button::NavL3, Button::MovePrimarySquare,
        Button::MovePrimaryTriangle };
    static constexpr Button dualPlayer[] = { Button::MovePrimarySquare, Button::MovePrimaryTriangle,
        Button::MoveSecondarySquare, Button::MoveSecondaryTriangle, Button::MovePrimaryCross, Button::MovePrimaryCircle,
        Button::MoveSecondaryCross, Button::MoveSecondaryCircle, Button::MovePrimaryMove, Button::MoveSecondaryMove,
        Button::MovePrimaryTrigger, Button::MoveSecondaryTrigger };
    static constexpr Button dualNpc[] = { Button::MovePrimarySquare, Button::MovePrimaryTriangle,
        Button::MoveSecondarySquare, Button::MoveSecondaryTriangle };

    struct List
    {
        const Pad* pad;
        const Button* move;
        unsigned size;
    };
    template <class T, unsigned N>
    static inline constexpr unsigned count(const T (&)[N]) { return N; }
    static inline constexpr List list(Profile p, Role r)
    {
        const bool npc = r == Role::Npc;
        return p == Profile::MoveNavigation ? List{ nullptr, npc ? navNpc : navPlayer, npc ? count(navNpc) : count(navPlayer) }
             : p == Profile::DualMove ? List{ nullptr, npc ? dualNpc : dualPlayer, npc ? count(dualNpc) : count(dualPlayer) }
             : List{ npc ? padNpc : padPlayer, nullptr, npc ? count(padNpc) : count(padPlayer) };
    }

    // A stored choice: 0 = never chosen (the default below), 1 = none, 2 + n = position n of the role's list.
    inline constexpr unsigned NotSet = 0, None = 1, First = 2;
    static inline constexpr unsigned defaultChoice(Profile p, Role r)
    {
        // Claude (v4.78): no layout starts with a talk button.
        static_cast<void>(p);
        static_cast<void>(r);
        return None;
    }
    static inline constexpr unsigned slot(Profile p, Role r) { return unsigned(p) * 2 + unsigned(r); }
    static inline constexpr Profile profileOf(unsigned slot) { return Profile(slot / 2); }
    static inline constexpr Role roleOf(unsigned slot) { return Role(slot % 2); }
    inline constexpr unsigned Slots = 6, Bits = 5;

    inline constexpr const char* Path = "/dev_hdd0/game/OMWP00010/USRDIR/config/psreal-speak.cfg";
    inline constexpr const char* OldPath = "/dev_hdd0/game/OMWP00010/USRDIR/config/psreal-talk.cfg";
    inline constexpr const char* Keys[Slots] = { "pad_player", "pad_npc", "nav_player", "nav_npc", "dual_player",
        "dual_npc" };

    inline std::atomic<std::uint32_t> word{ 0 };
    inline std::atomic<bool> loaded{ false };
    // The Microphone page waits for a press: slot() of the row, or -1. Native samplers and the controller manager
    // offer presses; the page saves the captured choice on its next frame.
    inline std::atomic<int> waiting{ -1 };
    inline std::atomic<int> captured{ -1 };
    // SDL ticks of the last capture or cancel: the Navigation's SDL copy of a captured button can arrive after the
    // page has stopped waiting, and must not reach the menu.
    inline std::atomic<std::uint32_t> settledTicks{ 0 };

    static inline unsigned stored(std::uint32_t w, unsigned s) { return (w >> (Bits * s)) & ((1U << Bits) - 1); }
    static inline std::uint32_t with(std::uint32_t w, unsigned s, unsigned value)
    {
        const std::uint32_t mask = ((1U << Bits) - 1) << (Bits * s);
        return (w & ~mask) | (std::uint32_t(value) << (Bits * s));
    }
    static inline bool valid(unsigned s, unsigned value)
    {
        return value == NotSet || value == None || (value >= First && value - First < list(profileOf(s), roleOf(s)).size);
    }

    // Before psreal-speak.cfg: the DualShock 3 gameplay button lived in microphone.cfg and the NPC talk button in
    // psreal-talk.cfg (0 auto, 1 none, 2 + n of {L3, R3}, {Nav L3, Move Square, Move Triangle} or the four wand
    // Square/Triangle buttons). Explicit choices carry over; "auto" takes the new defaults.
    static inline std::uint32_t migrate()
    {
        std::uint32_t w = 0;
        const auto pad = Audio::Mic::settings().padButton;
        for (unsigned i = 0; i < count(padPlayer); ++i)
            if (pad != Audio::Mic::Unassigned && padPlayer[i].sdl == pad)
                w = with(w, slot(Profile::DualShock3, Role::Player), First + i);
        if (std::FILE* file = std::fopen(OldPath, "rb"))
        {
            unsigned old[3] = {};
            if (std::fscanf(file, "pad=%u nav=%u dual=%u", &old[0], &old[1], &old[2]) == 3)
            {
                static constexpr unsigned padMap[] = { None, First + 4, First + 5 };               // none, L3, R3
                static constexpr unsigned navMap[] = { None, First + 2, First + 3, First + 4 };    // none, Nav L3, Square, Triangle
                static constexpr unsigned dualMap[] = { None, First, First + 1, First + 2, First + 3 };
                if (old[0] >= 1 && old[0] <= 3) w = with(w, slot(Profile::DualShock3, Role::Npc), padMap[old[0] - 1]);
                if (old[1] >= 1 && old[1] <= 4) w = with(w, slot(Profile::MoveNavigation, Role::Npc), navMap[old[1] - 1]);
                if (old[2] >= 1 && old[2] <= 5) w = with(w, slot(Profile::DualMove, Role::Npc), dualMap[old[2] - 1]);
            }
            std::fclose(file);
        }
        return w;
    }

    static inline std::uint32_t settings()
    {
        if (loaded.load(std::memory_order_acquire))
            return word.load(std::memory_order_acquire);
        std::uint32_t w = 0;
        bool found = false;
        if (std::FILE* file = std::fopen(Path, "rb"))
        {
            char line[64];
            while (std::fgets(line, sizeof(line), file))
            {
                char key[24] = {};
                unsigned value = 0;
                if (std::sscanf(line, "%23[a-z_]=%u", key, &value) != 2)
                    continue;
                for (unsigned s = 0; s < Slots; ++s)
                    if (!std::strcmp(key, Keys[s]) && valid(s, value))
                    {
                        w = with(w, s, value);
                        found = true;
                    }
                if (!std::strcmp(key, "speak"))
                    found = true;
            }
            std::fclose(file);
        }
        // Claude (v4.78): no migration from microphone.cfg / psreal-talk.cfg: without psreal-speak.cfg every talk
        // button is unassigned.
        static_cast<void>(found);
        word.store(w, std::memory_order_release);
        loaded.store(true, std::memory_order_release);
        return w;
    }

    // The effective choice: None or First + n.
    static inline unsigned choice(Profile p, Role r)
    {
        const unsigned value = stored(settings(), slot(p, r));
        return value == NotSet ? defaultChoice(p, r) : value;
    }
    static inline bool isDefault(Profile p, Role r) { return choice(p, r) == defaultChoice(p, r); }

    // Only the GUI writes. value: None or First + n.
    static inline bool select(Profile p, Role r, unsigned value)
    {
        const unsigned s = slot(p, r);
        if (value == NotSet || !valid(s, value))
            return false;
        const std::uint32_t next = with(settings(), s, value);
        std::FILE* file = std::fopen(Path, "wb");
        if (!file)
            return false;
        int written = std::fprintf(file, "speak=1\n");
        for (unsigned i = 0; i < Slots && written > 0; ++i)
            written = std::fprintf(file, "%s=%u\n", Keys[i], stored(next, i));
        const bool saved = std::fclose(file) == 0 && written > 0;
        if (saved)
            word.store(next, std::memory_order_release);
        return saved;
    }

    // DualShock 3: the SDL button (or PadL2 / PadR2) of a role, PadNone when unassigned.
    static inline std::uint8_t padButton(Role r)
    {
        const unsigned c = choice(Profile::DualShock3, r);
        return c < First ? PadNone : list(Profile::DualShock3, r).pad[c - First].sdl;
    }
    // Move layouts: the physical control of a role. found is false when unassigned (no Count, see the top).
    static inline Button moveButton(Profile p, Role r, bool& found)
    {
        const auto l = list(p, r);
        const unsigned c = choice(p, r);
        found = l.move && c >= First;
        return found ? l.move[c - First] : Button::MovePrimarySquare;
    }

    static inline const char* padName(std::uint8_t sdl)
    {
        for (const auto& button : padPlayer)
            if (button.sdl == sdl)
                return button.name;
        return nullptr;
    }
    static inline const char* moveName(Profile p, Button b)
    {
        const bool two = p == Profile::DualMove;
        switch (b)
        {
            case Button::NavL1: return "Nav L1";
            case Button::NavL2: return "Nav L2";
            case Button::NavL3: return "Nav L3";
            case Button::NavCross: return "Nav Cross";
            case Button::NavCircle: return "Nav Circle";
            case Button::NavDpadLeft: return "Nav D-pad Left";
            case Button::NavDpadRight: return "Nav D-pad Right";
            case Button::MovePrimarySquare: return two ? "Square (main Move)" : "Move Square";
            case Button::MovePrimaryTriangle: return two ? "Triangle (main Move)" : "Move Triangle";
            case Button::MovePrimaryCross: return two ? "Cross (main Move)" : "Move Cross";
            case Button::MovePrimaryCircle: return two ? "Circle (main Move)" : "Move Circle";
            case Button::MovePrimaryMove: return two ? "Move button (main Move)" : "Move button";
            case Button::MovePrimaryTrigger: return two ? "Trigger (main Move)" : "Move trigger";
            case Button::MoveSecondarySquare: return "Square (second Move)";
            case Button::MoveSecondaryTriangle: return "Triangle (second Move)";
            case Button::MoveSecondaryCross: return "Cross (second Move)";
            case Button::MoveSecondaryCircle: return "Circle (second Move)";
            case Button::MoveSecondaryMove: return "Move button (second Move)";
            case Button::MoveSecondaryTrigger: return "Trigger (second Move)";
            default: return nullptr;
        }
    }
    // The button of a role as the player reads it, nullptr when unassigned.
    static inline const char* name(Profile p, Role r)
    {
        if (p == Profile::DualShock3)
        {
            const auto sdl = padButton(r);
            return sdl == PadNone ? nullptr : padName(sdl);
        }
        bool found = false;
        const auto button = moveButton(p, r, found);
        return found ? moveName(p, button) : nullptr;
    }

    // Push to talk and Toggle are the modes that take a button.
    static inline bool buttonMode()
    {
        const auto mode = Audio::Mic::settings().mode;
        return mode == Audio::Mic::Mode::PushToTalk || mode == Audio::Mic::Mode::Toggle;
    }

    // Presses the Microphone page can capture without the menu acting on them first. The DualShock 3 sees each press
    // before the menu does (the controller manager), so every listed button but Circle (cancel) works. The Move
    // layouts are sampled natively while the menu also reads the controllers, so only buttons without a menu role.
    static inline bool capturable(Profile p, Button b)
    {
        if (p == Profile::MoveNavigation)
            return b == Button::NavL1 || b == Button::NavL2 || b == Button::NavL3 || b == Button::MovePrimarySquare
                || b == Button::MovePrimaryTriangle;
        return p == Profile::DualMove
            && (b == Button::MovePrimarySquare || b == Button::MovePrimaryTriangle || b == Button::MoveSecondarySquare
                || b == Button::MoveSecondaryTriangle);
    }
    static inline void cancel()
    {
        waiting.store(-1);
        captured.store(-1);
    }
    // A press while the page waits. Returns true when it was taken.
    static inline bool offerPad(std::uint8_t sdl)
    {
        const int s = waiting.load();
        if (s < 0 || profileOf(unsigned(s)) != Profile::DualShock3 || sdl == 1)
            return false;
        const auto l = list(Profile::DualShock3, roleOf(unsigned(s)));
        for (unsigned i = 0; i < l.size; ++i)
            if (l.pad[i].sdl == sdl)
            {
                captured.store(int(First + i));
                return true;
            }
        return false;
    }
    static inline bool offerMove(Profile p, Button b)
    {
        const int s = waiting.load();
        if (s < 0 || profileOf(unsigned(s)) != p || !capturable(p, b))
            return false;
        const auto l = list(p, roleOf(unsigned(s)));
        for (unsigned i = 0; i < l.size; ++i)
            if (l.move[i] == b)
            {
                captured.store(int(First + i));
                return true;
            }
        return false;
    }
}
