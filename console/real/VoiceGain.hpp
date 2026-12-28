#pragma once

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>

// v4.94 (Options > PSReal, both off at first): the companion's voices by distance and direction, like the game's own
// (AL_INVERSE_DISTANCE_CLAMPED, reference 200 units), and speech brought to one loudness by the companion.
// The main thread sets the target (FullAccessNative.hpp), the voice port's thread follows it (Voice.hpp renderStereo).
namespace OpenMWPS3::Real::VoiceGain
{
    enum : unsigned { Distance = 1, Even = 2 };
    inline constexpr const char* Path = "/dev_hdd0/game/OMWP00010/USRDIR/config/psreal-voice.cfg";
    inline constexpr float Reference = 200.f; // full volume up to here
    inline constexpr float Start = 900.f;     // a line starts within this distance (as before) ...
    inline constexpr float End = 1000.f;      // ... and is gone at this one, fading from Start

    inline unsigned load()
    {
        unsigned distance = 0, even = 0;
        if (auto* file = std::fopen(Path, "rb"))
        {
            if (std::fscanf(file, "distance=%u even=%u", &distance, &even) != 2) distance = even = 0;
            std::fclose(file);
        }
        return (distance == 1 ? Distance : 0) | (even == 1 ? Even : 0);
    }
    // First used by the main thread.
    inline std::atomic<unsigned>& options()
    {
        static std::atomic<unsigned> value{load()};
        return value;
    }
    inline bool has(unsigned option) { return (options().load(std::memory_order_relaxed) & option) != 0; }
    inline void toggle(unsigned option)
    {
        const unsigned next = options().load() ^ option;
        options().store(next);
        if (auto* file = std::fopen(Path, "wb"))
        {
            std::fprintf(file, "distance=%u\neven=%u\n", (next & Distance) ? 1U : 0U, (next & Even) ? 1U : 0U);
            std::fclose(file);
        }
    }

    struct Ears { float left = 1.f, right = 1.f; };
    // dx, dy: from the listener to the speaker. yaw: the player's rot[2] (0 looks along +y, grows clockwise).
    inline Ears place(float dx, float dy, float dz, float yaw, float volume)
    {
        const float distance = std::sqrt(dx*dx + dy*dy + dz*dz);
        float gain = volume * (distance > Reference ? Reference / distance : 1.f);
        if (distance > Start) gain *= std::clamp((End - distance) / (End - Start), 0.f, 1.f);
        // The far ear gets quieter, the near one keeps the level: no louder than the recording anywhere.
        // Within arm's reach the direction counts less (it jumps about when the player walks past).
        const float side = distance > 1.f ? (dx * std::cos(yaw) - dy * std::sin(yaw)) / std::max(distance, 150.f) : 0.f;
        return { gain * (1.f - 0.7f * std::max(side, 0.f)), gain * (1.f - 0.7f * std::max(-side, 0.f)) };
    }

    struct Target
    {
        std::atomic<bool> on{false};
        std::atomic<float> left{1.f}, right{1.f};
        void set(Ears ears)
        {
            left.store(ears.left, std::memory_order_relaxed);
            right.store(ears.right, std::memory_order_relaxed);
            on.store(true, std::memory_order_relaxed);
        }
    };
    inline Target target;

    // The voice port's thread only: one step a sample at 48 kHz, 40 ms to 63 % of a change.
    struct Follower
    {
        std::uint32_t serial = 0;
        bool on = false;
        Ears now, want;
        void begin(std::uint32_t reply)
        {
            on = target.on.load(std::memory_order_relaxed);
            want = on ? Ears{ target.left.load(std::memory_order_relaxed), target.right.load(std::memory_order_relaxed) }
                      : Ears{};
            if (serial != reply) { serial = reply; now = want; }
        }
        void step()
        {
            constexpr float Rate = 1.f / (0.04f * 48000.f);
            now.left += (want.left - now.left) * Rate;
            now.right += (want.right - now.right) * Rate;
        }
    };
    inline Follower follower;
}
