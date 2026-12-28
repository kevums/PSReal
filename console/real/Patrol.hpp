#pragma once

#include <algorithm>

namespace OpenMWPS3::Real::Patrol
{
    // Elapsed simulated movement is saved per leg. Only regular, unpaused gameplay
    // frames contribute; an OS suspend or a large wait/sleep delta contributes zero.
    inline float frame(float dt, bool playing) { return playing && dt > 0 && dt <= 1.f ? dt : 0.f; }
    inline float leg(float distance) { return std::clamp(distance / 95.f, 8.f, 36.f); }
    constexpr float Rest = 6.f;
    inline float radius(float routeLength) { return std::min(150.f, routeLength * .22f); }
    inline bool arrived(float distance, float routeLength) { return distance <= radius(routeLength); }
    inline bool obstructed(float seconds, float legSeconds) { return seconds > std::max(65.f, 4 * legSeconds); }
}
