#pragma once

#include "../input/InputContracts.hpp"
#include <atomic>
#include <cstdio>

namespace OpenMWPS3::Real
{
    // Conversation and microphone-test screens reserve their navigation and action buttons.
    // Keep the player's gameplay binding and display the effective menu binding beside it.
    inline constexpr std::uint8_t menuPadTalk(std::uint8_t gameplay)
    {
        return gameplay == 255 || gameplay == 8 ? gameplay : 7; // Unassigned, R3 or L3
    }

    inline constexpr Input::PhysicalControl menuMoveTalk(Input::InputProfile profile, Input::PhysicalControl gameplay)
    {
        using Button = Input::PhysicalControl;
        switch (gameplay)
        {
            case Button::Count:
            case Button::NavL3:
            case Button::MovePrimarySquare:
            case Button::MovePrimaryTriangle:
            case Button::MoveSecondarySquare:
            case Button::MoveSecondaryTriangle:
                return gameplay;
            default:
                return profile == Input::InputProfile::MoveNavigation ? Button::NavL3 : Button::MovePrimarySquare;
        }
    }

    namespace Talk
    {
        using Profile = Input::InputProfile;
        using Button = Input::PhysicalControl;
        // Choice zero follows pre-existing gameplay bindings. Choice one disables the NPC button.
        inline constexpr Button pad[] = {Button::PadL3, Button::PadR3};
        inline constexpr Button navigation[] = {Button::NavL3, Button::MovePrimarySquare, Button::MovePrimaryTriangle};
        inline constexpr Button dual[] = {Button::MovePrimarySquare, Button::MovePrimaryTriangle,
            Button::MoveSecondarySquare, Button::MoveSecondaryTriangle};
        struct Choices
        {
            const Button* values;
            unsigned size;
        };
        inline constexpr Choices choices(Profile p)
        {
            return p == Profile::MoveNavigation ? Choices{navigation, 3}
                 : p == Profile::DualMove ? Choices{dual, 4} : Choices{pad, 2};
        }
        inline constexpr const char* Path = "/dev_hdd0/game/OMWP00010/USRDIR/config/psreal-talk.cfg";
        inline unsigned load()
        {
            unsigned word = 0;
            if (auto* f = std::fopen(Path, "rb"))
            {
                unsigned values[3] = {};
                if (std::fscanf(f, "pad=%u nav=%u dual=%u", &values[0], &values[1], &values[2]) == 3)
                    for (unsigned i = 0; i < 3; ++i)
                        if (values[i] < choices(Profile(i)).size + 2) word |= values[i] << (4 * i);
                std::fclose(f);
            }
            return word;
        }
        inline std::atomic<unsigned>& configuration()
        {
            static std::atomic<unsigned> settings{load()};
            return settings;
        }
        inline unsigned choice(Profile p) { return (configuration().load() >> (4 * unsigned(p))) & 15; }
        // Only the GUI writes settings. Native controller samplers just publish button edges.
        inline bool select(Profile p, unsigned value)
        {
            if (value >= choices(p).size + 2) return false;
            const unsigned shift = 4 * unsigned(p);
            const unsigned next = (configuration().load() & ~(15U << shift)) | (value << shift);
            auto* file = std::fopen(Path, "wb");
            if (!file) return false;
            const bool wrote = std::fprintf(file, "pad=%u\nnav=%u\ndual=%u\n",
                next & 15, (next >> 4) & 15, (next >> 8) & 15) > 0;
            const bool saved = std::fclose(file) == 0 && wrote;
            if (saved) configuration().store(next);
            return saved;
        }
        inline Button effective(Profile p, Button automatic)
        {
            const auto n = choice(p);
            return n == 0 ? automatic : n == 1 ? Button::Count : choices(p).values[n - 2];
        }
        inline std::uint8_t padButton(std::uint8_t gameplay)
        {
            const auto saved = menuPadTalk(gameplay);
            const auto button = effective(Profile::DualShock3, saved == 7 ? Button::PadL3 :
                saved == 8 ? Button::PadR3 : Button::Count);
            return button == Button::PadL3 ? 7 : button == Button::PadR3 ? 8 : 255;
        }
        inline Button moveButton(Profile p, Button gameplay) { return effective(p, menuMoveTalk(p, gameplay)); }
        inline std::atomic<int> waiting{-1};
        inline std::atomic<int> captured{-1};
        inline void cancel() { waiting.store(-1); captured.store(-1); }
        inline bool offer(Profile p, Button button)
        {
            if (waiting.load() != int(p)) return false;
            const auto list = choices(p);
            for (unsigned i = 0; i < list.size; ++i)
                if (list.values[i] == button)
                {
                    captured.store(int(i + 2));
                    return true;
                }
            return false;
        }
    }
}
