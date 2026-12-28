#pragma once

#include <cstdint>

namespace OpenMWPS3::Real
{
    struct CaptureHealth
    {
        enum class Action { None, Stale, CheckAttached, Reopen };
        // CELL_MICIN_ERROR_DEVICE_NOT_FOUND can be returned even for a registered input slot.
        static constexpr bool missingDevice(int status) { return static_cast<std::uint32_t>(status) == 0x8014010eU; }
        std::int64_t lastFrame = 0, lastCheck = 0;
        bool stale = false;

        void received(std::int64_t now) { lastFrame = lastCheck = now; stale = false; }

        Action empty(std::int64_t now)
        {
            const auto age = now - lastFrame;
            if (age < 2000000) return Action::None;
            if (age >= 10000000) return Action::Reopen;
            if (!stale) { stale = true; lastCheck = now; return Action::Stale; }
            if (now - lastCheck < 1000000) return Action::None;
            lastCheck = now;
            return Action::CheckAttached;
        }
    };
}
