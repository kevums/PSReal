#pragma once

#include <algorithm>
#include <chrono>
#include <string_view>

namespace OpenMWPS3::Real
{
    inline bool validClientTag(std::string_view value)
    {
        return value.size() == 64 && value.find_first_not_of("0123456789abcdef") == std::string_view::npos;
    }

    // Only replay operations whose effects are read-only or deduplicated by a durable turn ID.
    inline bool canReplayRequest(std::string_view path)
    {
        return path == "/v1/turn" || path == "/v1/relationship" || path == "/v1/transcribe"
            || path.substr(0, 10) == "/v1/audio/";
    }

    struct ReconnectDelay
    {
        using Clock = std::chrono::steady_clock;
        Clock::time_point next{};
        unsigned seconds = 0;

        void failed(Clock::time_point now)
        {
            seconds = seconds ? std::min(30u, seconds * 2) : 1;
            next = now + std::chrono::seconds(seconds);
        }

        void healthy(Clock::time_point now)
        {
            seconds = 0;
            next = now + std::chrono::seconds(30);
        }
    };
}
