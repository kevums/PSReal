#pragma once

#include <cmath>
#include <string_view>

namespace OpenMWPS3::Real::Guard
{
    constexpr unsigned MaxPosts = 8;
    constexpr int StationaryTag = 253; // unused hour field in our stationary AI package

    inline int bearing(std::string_view order)
    {
        constexpr std::string_view names[] = { "north", "northeast", "east", "southeast",
            "south", "southwest", "west", "northwest" };
        for (int i = 0; i < 8; ++i)
            if (order == names[i]) return i;
        return -1;
    }

    inline bool postName(std::string_view name)
    {
        return !name.empty() && name.size() <= 24 && name[0] >= 'a' && name[0] <= 'z'
            && name.back() != ' ' && bearing(name) == -1
            && name.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789 -") == std::string_view::npos;
    }

    inline bool valid(std::string_view order)
    {
        if (order == "wait" || order == "follow" || order == "share" || bearing(order) >= 0) return true;
        const auto at = order.find(':');
        if (at == std::string_view::npos) return false;
        const auto verb = order.substr(0, at);
        return (verb == "mark" || verb == "post" || verb == "forget") && postName(order.substr(at+1));
    }

    // Clockwise from map north. Only consider connected nodes in the requested
    // 45-degree sector. Prefer a short, level walk and a close bearing.
    inline float score(float forward, float lateral, float dz)
    {
        lateral = std::abs(lateral);
        dz = std::abs(dz);
        if (!(forward >= 150.f && forward <= 1800.f && lateral <= .414214f * forward && dz <= 192.f))
            return -1.f;
        return std::abs(forward - 650.f) + lateral * 2.f + dz * 2.f;
    }
}
