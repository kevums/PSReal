#pragma once
#include <string_view>
namespace MWWorld { class Ptr; }
namespace OpenMWPS3::Real
{
    bool canStartLocalCombat(const MWWorld::Ptr& actor,const MWWorld::Ptr& target);
    bool pauseBlindPursuit(const MWWorld::Ptr& actor);
    void recognizeDefense(const MWWorld::Ptr& defender,const MWWorld::Ptr& attacker);
    void observeAssault(const MWWorld::Ptr& attacker,const MWWorld::Ptr& target,bool hit);
    bool peacefulVisitor(const MWWorld::Ptr& actor);
    bool fullAccessSchedule(bool home, std::string_view protectedActors);
    bool holdResidentSeat(const MWWorld::Ptr& actor);
    bool holdPassbySpeaker(const MWWorld::Ptr& actor);
    bool waitForPassby(const MWWorld::Ptr& actor);
    bool fullAccessHello(const MWWorld::Ptr& actor);
}
