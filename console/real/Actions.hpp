#pragma once

#include "Hire.hpp"
#include "GuardOrder.hpp"
#include "Lifecycle.hpp"
#include "Services.hpp"
#include <apps/openmw/mwbase/environment.hpp>
#include <apps/openmw/mwbase/world.hpp>
#include <apps/openmw/mwmechanics/actorutil.hpp>
#include <apps/openmw/mwworld/inventorystore.hpp>
#include <components/misc/rng.hpp>
#include <components/esm3/loadclot.hpp>
#include <components/esm/esmcommon.hpp>
#include <limits>

namespace OpenMWPS3::Real::Actions
{
    enum Kind : unsigned { None = 0, HireFollower = 1, Dismiss = 2, Dice = 4, Undress = 8, Dispatch = 16,
        ChangeClothes = 32, Gather = 64, Treat = 128, Repair = 256, GuardCommand = 512 };
    struct Type { Kind kind; const char* name; };
    inline constexpr Type Types[] = {
        {HireFollower, "hire"}, {Dismiss, "dismiss"}, {Dice, "dice"}, {Undress, "undress"}, {Dispatch, "dispatch"},
        {ChangeClothes, "change_clothes"}, {Gather, "gather"}, {Treat, "treat"}, {Repair, "repair"}
    };

    struct Offer { Kind kind = None; int gold = 0; std::string name, resource; int quantity = 0; };
    struct Options
    {
        unsigned mask = 0;
        int playerGold = 0, npcGold = 0, slot = -1;
        std::string gear;
        ESM::RefId item;
        std::vector<GatherSite> resources;
        Services::Available services;
    };

    inline int hexDigit(char c)
    {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        return c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
    }

    inline Offer parse(std::string_view value)
    {
        const auto at = value.find(' ');
        if (at == std::string_view::npos) return {};
        const auto name = value.substr(0, at);
        const auto extra = value.find(' ', at + 1);
        if ((name == "gather" || name == "guard") != (extra != std::string_view::npos)) return {};
        const auto amount = value.substr(at + 1, extra == std::string_view::npos ? extra : extra - at - 1);
        if (amount.empty() || amount.size() > 5 || amount.find_first_not_of("0123456789") != std::string_view::npos)
            return {};
        int gold = 0;
        for (char c : amount) gold = gold * 10 + c - '0';
        if (gold > 10000) return {};
        if (name == "guard")
        {
            const auto order = value.substr(extra + 1);
            if (gold || !Guard::valid(order)) return {};
            return {GuardCommand, 0, "guard", std::string(order), 0};
        }
        if (name == "gather")
        {
            if (value.size() <= extra + 3 || value[extra+1] < '1' || value[extra+1] > '5' || value[extra+2] != ' ') return {};
            const auto encoded = value.substr(extra+3);
            if (encoded.size() > 300 || encoded.size()%2) return {};
            std::string resource;
            for (std::size_t i = 0; i < encoded.size(); i += 2)
            {
                int hi = hexDigit(encoded[i]), lo = hexDigit(encoded[i+1]);
                if (hi < 0 || lo < 0 || (hi*16+lo) < 32 || (hi*16+lo) == 127) return {};
                resource.push_back(static_cast<char>(hi*16+lo));
            }
            return {Gather, gold, "gather", std::move(resource), value[extra+1]-'0'};
        }
        for (const auto& type : Types)
            if (name == type.name) return {type.kind, gold, type.name, {}, 0};
        return {};
    }

    inline int requestedSlot(std::string_view message)
    {
        using Inv = MWWorld::InventoryStore;
        const auto words = Misc::StringUtils::lowerCase(message);
        struct Garment { const char* name; int slot; };
        constexpr Garment garments[] = {
            {"shirt", Inv::Slot_Shirt}, {"tunic", Inv::Slot_Shirt}, {"jacket", Inv::Slot_Shirt}, {"robe", Inv::Slot_Robe},
            {"coat", Inv::Slot_Robe}, {"cloak", Inv::Slot_Robe}, {"skirt", Inv::Slot_Skirt}
        };
        for (const auto& garment : garments) if (words.find(garment.name) != std::string::npos) return garment.slot;
        return Inv::Slot_NoSlot;
    }

    inline bool confirming(std::string_view message)
    {
        auto answer = Misc::StringUtils::lowerCase(message);
        const auto first = answer.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) return false;
        const auto last = answer.find_last_not_of(" .!?\t\r\n");
        if (last == std::string::npos || last < first) return false;
        answer = answer.substr(first, last - first + 1);
        return answer == "deal" || answer == "agreed" || answer == "yes" || answer == "i agree"
            || answer == "okay" || answer == "ok" || answer == "do it" || answer == "i accept"
            || answer == "you have a deal" || answer == "we have a deal";
    }

    // TES3 has no general quest-item flag. Match the vanilla generic equipment series
    // precisely: named/scripted variants often share the same prefix as an ordinary item.
    inline bool ordinaryItem(std::string_view id, bool armor)
    {
        if (armor)
        {
            for (const std::string_view material : {"fur_", "iron_", "steel_", "silver_", "netch_leather_",
                     "bonemold_", "dwarven_", "orcish_", "ebony_", "glass_", "daedric_"})
            {
                if (id.substr(0, material.size()) != material) continue;
                const auto piece = id.substr(material.size());
                for (const auto part : {"helm", "helmet", "cuirass", "greaves", "boots", "pauldron_left",
                         "pauldron_right", "gauntlet_left", "gauntlet_right", "bracer_left", "bracer_right"})
                    if (piece == part) return true;
            }
            return false;
        }
        const auto qualityEnd = id.find('_');
        if (qualityEnd == std::string_view::npos) return false;
        const auto quality = id.substr(0, qualityEnd);
        if (quality != "common" && quality != "expensive" && quality != "extravagant" && quality != "exquisite") return false;
        const auto piece = id.substr(qualityEnd + 1);
        for (const std::string_view garment : {"shoes_", "pants_", "shirt_", "skirt_", "belt_", "robe_", "glove_left_", "glove_right_"})
        {
            if (piece.substr(0, garment.size()) != garment) continue;
            const auto number = piece.substr(garment.size());
            if (number.size() != 2 && !(number.size() == 4 && number[2] == '_' && number[3] >= 'a' && number[3] <= 'z')) return false;
            return number[0] >= '0' && number[0] <= '9' && number[1] >= '0' && number[1] <= '9';
        }
        return false;
    }

    inline int outerSlot(MWWorld::InventoryStore& inventory, int preferred)
    {
        using Inv = MWWorld::InventoryStore;
        constexpr int slots[] = {Inv::Slot_Robe, Inv::Slot_Cuirass, Inv::Slot_Helmet, Inv::Slot_Skirt,
            Inv::Slot_LeftPauldron, Inv::Slot_RightPauldron, Inv::Slot_Boots, Inv::Slot_LeftGauntlet,
            Inv::Slot_RightGauntlet, Inv::Slot_Greaves, Inv::Slot_Shirt};
        for (int slot : slots)
        {
            if (preferred >= 0 && slot != preferred) continue;
            auto it = inventory.getSlot(slot);
            if (it == inventory.end() || !it->getClass().getScript(*it).empty() || !it->getClass().getEnchantment(*it).empty()) continue;
            const auto flags = it->getType() == ESM::Armor::sRecordId ? it->get<ESM::Armor>()->mBase->mRecordFlags
                : it->getType() == ESM::Clothing::sRecordId ? it->get<ESM::Clothing>()->mBase->mRecordFlags : 0;
            if (!(flags & (ESM::FLAG_Persistent | ESM::FLAG_Blocked))
                && ordinaryItem(it->getCellRef().getRefId().toString(), it->getType() == ESM::Armor::sRecordId)) return slot;
        }
        return Inv::Slot_NoSlot;
    }

    using WornClothes = std::vector<std::pair<int, MWWorld::ContainerStoreIterator>>;
    inline WornClothes ordinaryClothes(MWWorld::InventoryStore& inventory)
    {
        using Inv = MWWorld::InventoryStore;
        constexpr int slots[] = {Inv::Slot_Robe, Inv::Slot_Skirt, Inv::Slot_Shirt, Inv::Slot_Pants, Inv::Slot_Belt,
            Inv::Slot_Boots, Inv::Slot_LeftGauntlet, Inv::Slot_RightGauntlet};
        WornClothes result;
        for (int slot : slots)
        {
            auto it = inventory.getSlot(slot);
            if (it == inventory.end() || it->getType() != ESM::Clothing::sRecordId) continue;
            const auto& item = *it->get<ESM::Clothing>()->mBase;
            if (!item.mScript.empty() || !item.mEnchant.empty() || (item.mRecordFlags & (ESM::FLAG_Persistent | ESM::FLAG_Blocked))) continue;
            if (ordinaryItem(item.mId.toString(), false)) result.emplace_back(slot, it);
        }
        return result;
    }

    inline Options options(const MWWorld::Ptr& npc, int preferred = -1)
    {
        Options result;
        if (npc.isEmpty() || npc.getType() != ESM::NPC::sRecordId || !npc.getRefData().isEnabled()
            || !npc.getCellRef().getCount()) return result;
        const auto& stats = npc.getClass().getCreatureStats(npc);
        const auto& ai = stats.getAiSequence();
        using AI = MWMechanics::AiPackageTypeId;
        if (stats.isDead() || stats.getKnockedDown() || ai.isInCombat() || ai.hasPackage(AI::Pursue)) return result;
        const auto player = MWMechanics::getPlayer();
        auto& inventory = npc.getClass().getInventoryStore(npc);
        const auto& gold = MWWorld::ContainerStore::sGoldId;
        result.playerGold = player.getClass().getContainerStore(player).count(gold);
        result.npcGold = inventory.count(gold);
        result.mask = Dice;
        if (guardAvailable(npc)) result.mask |= Dismiss | GuardCommand;
        else if (!guardPosted(npc) && !soloMissionActive(npc) && !ai.hasPackage(AI::Follow) && !ai.hasPackage(AI::Escort) && !ai.hasPackage(AI::Travel)
            && !ai.hasPackage(AI::Activate)) result.mask |= HireFollower;
        const int slot = outerSlot(inventory, preferred);
        if (slot != MWWorld::InventoryStore::Slot_NoSlot)
        {
            const auto item = *inventory.getSlot(slot);
            result.slot = slot;
            result.item = item.getCellRef().getRefId();
            result.gear = item.getClass().getName(item);
            result.mask |= Undress;
        }
        if (!ordinaryClothes(inventory).empty()) result.mask |= ChangeClothes;
        if (canStartSoloMission(npc))
        {
            result.mask |= Dispatch;
            result.resources = gatherSites(npc);
            if (!result.resources.empty()) result.mask |= Gather;
        }
        result.services = Services::inspect(npc);
        if (result.services.treat) result.mask |= Treat;
        if (result.services.repair) result.mask |= Repair;
        return result;
    }

    inline bool allowed(const Offer& offer, const Options& state)
    {
        if (!(state.mask & offer.kind) || offer.gold > state.playerGold) return false;
        if (offer.kind == Dismiss) return offer.gold == 0;
        if (offer.kind == GuardCommand) return offer.gold == 0 && Guard::valid(offer.resource);
        if (offer.kind == Undress || offer.kind == ChangeClothes || offer.kind == HireFollower
            || offer.kind == Treat || offer.kind == Repair) return offer.gold > 0;
        if (offer.kind == Gather)
            return std::any_of(state.resources.begin(), state.resources.end(), [&](const GatherSite& site) {
                return site.id == offer.resource && offer.quantity > 0 && offer.quantity <= site.available;
            });
        return offer.kind != Dice || offer.gold <= state.npcGold;
    }

    inline bool transfer(MWWorld::ContainerStore& from, MWWorld::ContainerStore& to, int amount)
    {
        if (!amount) return true;
        const auto& gold = MWWorld::ContainerStore::sGoldId;
        if (from.count(gold) < amount || to.count(gold) > std::numeric_limits<int>::max() - amount) return false;
        const int removed = from.remove(gold, amount);
        if (removed == amount)
        {
            try { to.add(gold, amount, false); }
            catch (...) { from.add(gold, removed, false); throw; }
            return true;
        }
        if (removed) from.add(gold, removed, false);
        return false;
    }

    inline std::string apply(const MWWorld::Ptr& npc, const Offer& offer, const Options& earlier, const std::string& id)
    {
        const Options current = options(npc, earlier.slot);
        if (!allowed(offer, current) || (offer.kind == Undress && current.item != earlier.item)) return "The terms can no longer be fulfilled.";
        const auto player = MWMechanics::getPlayer();
        auto& purse = player.getClass().getContainerStore(player);
        auto& inventory = npc.getClass().getInventoryStore(npc);
        const std::string name(npc.getClass().getName(npc));
        if (offer.kind == Dismiss)
            return dismissGuard(npc) ? name + " has left your service." : "There is no contract to end.";
        if (offer.kind == GuardCommand) return guardOrder(npc, offer.resource);
        if (offer.kind == Dice)
        {
            auto& rng = MWBase::Environment::get().getWorld()->getPrng();
            const int yours = 1 + Misc::Rng::rollDice(6, rng);
            const int theirs = 1 + Misc::Rng::rollDice(6, rng);
            std::string line = "You rolled " + std::to_string(yours) + ". " + name + " rolled " + std::to_string(theirs) + ". ";
            if (yours == theirs) return line + "A tie. Both players keep their gold.";
            const bool win = yours > theirs;
            if (offer.gold && !(win ? transfer(inventory, purse, offer.gold) : transfer(purse, inventory, offer.gold)))
                return line + "The stake could not be paid.";
            return line + (win ? "You won" : name + " won") + (offer.gold ? " " + std::to_string(offer.gold) + " gold." : ".");
        }

        // Reserve the negotiated payment for this frame. Refund it if the native action cannot start.
        if (!transfer(purse, inventory, offer.gold)) return "You no longer have the agreed gold.";
        std::string result;
        try
        {
            if (offer.kind == HireFollower)
            {
                Hire::start(npc, player);
                observeHireContract(npc);
                result = name + " joined you as a follower.";
            }
            else if (offer.kind == Undress)
            {
                inventory.unequipSlot(current.slot);
                result = name + " removed " + current.gear + " and kept it.";
            }
            else if (offer.kind == ChangeClothes)
            {
                auto clothes = ordinaryClothes(inventory);
                for (auto& [slot, item] : clothes)
                {
                    try { item = inventory.unequipSlot(slot); }
                    catch (...)
                    {
                        for (const auto& previous : clothes)
                        {
                            if (previous.first == slot) break;
                            inventory.equip(previous.first, previous.second);
                        }
                        throw;
                    }
                }
                result = name + " removed " + std::to_string(clothes.size()) + " pieces of ordinary clothing and kept them.";
            }
            else if (offer.kind == Treat || offer.kind == Repair)
            {
                const bool repair = offer.kind == Repair;
                const auto error = Services::perform(npc, repair, earlier.services);
                if (!error.empty()) { transfer(inventory, purse, offer.gold); return error; }
                result = name + (repair ? " repaired your " + earlier.services.armorName + "." : " administered the medicine.");
            }
            else
            {
                const auto error = offer.kind == Gather ? startGatherMission(npc, id, offer.resource, offer.quantity)
                    : startSoloMission(npc, id);
                if (!error.empty()) { transfer(inventory, purse, offer.gold); return error; }
                result = name + (offer.kind == Gather ? " accepted the gathering job." : " accepted the scouting job.");
            }
        }
        catch (...)
        {
            transfer(inventory, purse, offer.gold);
            throw;
        }
        if (offer.gold) result += " You paid " + std::to_string(offer.gold) + " gold.";
        return result;
    }
}
