#pragma once

#include <apps/openmw/mwmechanics/aifollow.hpp>
#include <apps/openmw/mwmechanics/aisequence.hpp>
#include <apps/openmw/mwmechanics/creaturestats.hpp>
#include <apps/openmw/mwworld/class.hpp>
#include <apps/openmw/mwworld/ptr.hpp>
#include <components/esm3/aisequence.hpp>

namespace OpenMWPS3::Real::Hire
{
    // A native Follow package can end at a named cell. A private, unreachable cell name
    // identifies our indefinite contract after save/load without modifying quest followers.
    inline constexpr char ContractCell[] = "__psreal_hired_follow__";

    inline bool owned(const std::shared_ptr<MWMechanics::AiPackage>& package)
    {
        if (package->getTypeId() != MWMechanics::AiPackageTypeId::Follow) return false;
        ESM::AiSequence::AiSequence state;
        package->writeState(state);
        if (state.mPackages.size() != 1 || state.mPackages[0].mType != ESM::AiSequence::Ai_Follow) return false;
        return static_cast<const ESM::AiSequence::AiFollow&>(*state.mPackages[0].mPackage).mCellId == ContractCell;
    }

    inline bool active(const MWWorld::Ptr& npc)
    {
        const auto& ai = npc.getClass().getCreatureStats(npc).getAiSequence();
        return std::any_of(ai.begin(), ai.end(), owned);
    }

    inline bool release(const MWWorld::Ptr& npc)
    {
        if (!active(npc)) return false;
        npc.getClass().getCreatureStats(npc).getAiSequence().erasePackagesIf(owned);
        return true;
    }

    inline void start(const MWWorld::Ptr& npc, const MWWorld::Ptr& player)
    {
        MWMechanics::AiFollow follow(player.getCellRef().getRefId(), ContractCell, 0, 0, 0, 0, false);
        npc.getClass().getCreatureStats(npc).getAiSequence().stack(follow, npc, false);
    }
}
