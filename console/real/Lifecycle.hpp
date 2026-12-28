#pragma once

#include <string>
#include <vector>

namespace MWWorld { class Ptr; }

namespace OpenMWPS3::Real
{
    std::string lifecycleFamily();
    bool canStartSoloMission(const MWWorld::Ptr& actor);
    bool soloMissionActive(const MWWorld::Ptr& actor);
    struct GatherSite { std::string id, name; int available; };
    std::vector<GatherSite> gatherSites(const MWWorld::Ptr& actor);
    std::string startGatherMission(const MWWorld::Ptr& actor, const std::string& turnId, const std::string& resourceId, int count);
    std::string deliverCollection(const MWWorld::Ptr& actor);
    void observeHireContract(const MWWorld::Ptr& actor);
    bool guardAvailable(const MWWorld::Ptr& actor);
    bool guardPosted(const MWWorld::Ptr& actor);
    bool guardRobbed(const MWWorld::Ptr& actor); // the player took this hired guard's pay back (v4.96)
    std::string guardContext(const MWWorld::Ptr& actor);
    std::string guardOrder(const MWWorld::Ptr& actor, const std::string& order);
    bool dismissGuard(const MWWorld::Ptr& actor);
    std::string startSoloMission(const MWWorld::Ptr& actor, const std::string& turnId);
    std::string missionStatus(const MWWorld::Ptr& actor);
    void observeLifecycleActor(const MWWorld::Ptr& actor);
    bool lifecycleReady(const MWWorld::Ptr& actor);
    void observeNpcDeath(const MWWorld::Ptr& actor);
    void updateLifecycle(float duration);
    void pollCompanion();
}
