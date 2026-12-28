#pragma once

#include <apps/openmw/mwbase/environment.hpp>
#include <apps/openmw/mwmechanics/actorutil.hpp>
#include <apps/openmw/mwmechanics/creaturestats.hpp>
#include <apps/openmw/mwworld/class.hpp>
#include <apps/openmw/mwworld/inventorystore.hpp>
#include <apps/openmw/mwworld/worldmodel.hpp>
#include <components/esm3/loadalch.hpp>
#include <components/esm3/loadmgef.hpp>
#include <components/esm3/loadnpc.hpp>
#include <components/esm3/loadrepa.hpp>
#include <components/esm3/loadskil.hpp>

#include <algorithm>
#include <string>

namespace OpenMWPS3::Real::Services
{
    struct Available
    {
        bool treat = false, repair = false;
        ESM::RefId medicine, tool, armor;
        int armorSlot = -1;
        std::string armorKey, armorName;
    };

    // Only the short-lived inspection keeps pointers. A quote can survive inventory changes.
    struct Selection
    {
        Available offer;
        MWWorld::Ptr dose, hammer, piece;
    };

    inline bool healingDose(const ESM::Potion& potion)
    {
        const auto& effects = potion.mEffects.mList;
        return potion.mScript.empty() && !effects.empty()
            && std::all_of(effects.begin(), effects.end(), [](const auto& effect) {
                return effect.mData.mEffectID == ESM::MagicEffect::RestoreHealth && effect.mData.mMagnMin > 0;
            });
    }

    inline Selection select(const MWWorld::Ptr& npc)
    {
        Selection s;
        auto& offer = s.offer;
        const auto player = MWMechanics::getPlayer();
        const auto& cls = npc.getClass();
        const auto services = cls.getServices(npc);
        auto& inventory = cls.getContainerStore(npc);
        const auto& health = player.getClass().getCreatureStats(player).getHealth();
        if (health.getCurrent() > 0 && health.getCurrent() < health.getModified()
            && ((services & ESM::NPC::Potions) || cls.getSkill(npc, ESM::Skill::Restoration) >= 30
                || cls.getSkill(npc, ESM::Skill::Alchemy) >= 30))
        {
            for (auto i = inventory.begin(MWWorld::ContainerStore::Type_Potion); i != inventory.end(); ++i)
            {
                if (!healingDose(*i->get<ESM::Potion>()->mBase)) continue;
                s.dose = *i;
                offer.medicine = i->getCellRef().getRefId();
                offer.treat = true;
                break;
            }
        }

        if (!(services & ESM::NPC::Repair) && cls.getSkill(npc, ESM::Skill::Armorer) < 30) return s;
        for (auto i = inventory.begin(MWWorld::ContainerStore::Type_Repair); i != inventory.end(); ++i)
        {
            const auto& tool = *i->get<ESM::Repair>()->mBase;
            if (!tool.mScript.empty() || !(tool.mData.mQuality > 0) || i->getClass().getItemHealth(*i) <= 0) continue;
            offer.tool = i->getCellRef().getRefId();
            s.hammer = *i;
            break;
        }
        if (s.hammer.isEmpty()) return s;
        auto& equipment = player.getClass().getInventoryStore(player);
        float lowest = 1.f;
        for (int slot = 0; slot < MWWorld::InventoryStore::Slots; ++slot)
        {
            auto i = equipment.getSlot(slot);
            if (i == equipment.end() || i->getType() != ESM::REC_ARMO) continue;
            const float condition = i->getClass().getItemNormalizedHealth(*i);
            if (!(condition < lowest) || i->getClass().getItemMaxHealth(*i) <= 0) continue;
            lowest = condition;
            s.piece = *i;
            offer.armorSlot = slot;
        }
        if (!s.piece.isEmpty())
        {
            if (!s.piece.getCellRef().getRefNum().isSet())
                MWBase::Environment::get().getWorldModel()->registerPtr(s.piece);
            const auto ref = s.piece.getCellRef().getRefNum();
            offer.armor = s.piece.getCellRef().getRefId();
            offer.armorKey = std::string(offer.armor.toString()) + "@" + std::to_string(ref.mContentFile)
                + "." + std::to_string(ref.mIndex);
            offer.armorName = s.piece.getClass().getName(s.piece);
            offer.repair = ref.isSet();
        }
        return s;
    }

    inline Available inspect(const MWWorld::Ptr& npc) { return select(npc).offer; }

    inline std::string perform(const MWWorld::Ptr& npc, bool repair, const Available& offered)
    {
        const auto s = select(npc);
        const auto player = MWMechanics::getPlayer();
        auto& supplies = npc.getClass().getContainerStore(npc);
        if (!repair)
        {
            if (!s.offer.treat || !offered.treat || offered.medicine != s.offer.medicine)
                return "The treatment is no longer available.";
            // Give the actual dose to the patient, then use the same consume action as the inventory.
            auto& pack = player.getClass().getContainerStore(player);
            // A partial copy of an inventory pointer would share an object ID with the supplier's remaining stack.
            const auto dose = *pack.add(s.offer.medicine, 1, false);
            const int afterAdd = dose.getCellRef().getCount();
            if (supplies.remove(s.dose, 1) != 1)
            {
                pack.remove(dose, 1);
                return "The medic no longer has the dose.";
            }
            try
            {
                if (player.getClass().consume(dose, player)) return {};
            }
            catch (...)
            {
                if (dose.getCellRef().getCount() == afterAdd) pack.remove(dose, 1);
                supplies.add(s.offer.medicine, 1, false);
                throw;
            }
            if (dose.getCellRef().getCount() == afterAdd) pack.remove(dose, 1);
            supplies.add(s.offer.medicine, 1, false);
            return "The treatment could not be administered.";
        }

        if (!s.offer.repair || !offered.repair || s.offer.armorKey != offered.armorKey || s.offer.tool != offered.tool)
            return "The agreed armor or repair tool is no longer available.";
        const int condition = std::max(0, s.piece.getClass().getItemHealth(s.piece));
        const int maximum = s.piece.getClass().getItemMaxHealth(s.piece);
        const int uses = s.hammer.getClass().getItemHealth(s.hammer);
        const float quality = s.hammer.get<ESM::Repair>()->mBase->mData.mQuality;
        const float skill = npc.getClass().getSkill(npc, ESM::Skill::Armorer);
        const double missing = static_cast<double>(maximum) - condition;
        const double improvement = static_cast<double>(quality) * std::max(10.f, skill);
        const int gain = static_cast<int>(std::min(std::max(1.0, improvement), missing));
        if (gain < 1) return "The armor is already in good condition.";

        // Keep the equipped instance and the used tool separate from pristine stacks.
        player.getClass().getContainerStore(player).unstack(s.piece);
        supplies.unstack(s.hammer);
        if (uses == 1)
        {
            if (supplies.remove(s.hammer, 1) != 1) return "The smith no longer has the tool.";
        }
        else s.hammer.getCellRef().setCharge(uses - 1);
        s.piece.getCellRef().setCharge(condition + gain);
        return {};
    }
}
