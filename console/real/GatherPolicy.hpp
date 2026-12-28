#pragma once

namespace OpenMWPS3::Real::GatherPolicy
{
    inline bool withinReach(float distanceSquared, bool clear) { return distanceSquared <= 210.f * 210.f && clear; }
    inline bool arrived(float waypointDistance, bool allSourcesReachable) { return waypointDistance <= 150.f && allSourcesReachable; }
    inline bool canDeliver(bool active, bool alive, bool sameClient, bool carried)
    { return !active && alive && sameClient && carried; }
}
