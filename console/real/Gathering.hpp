#pragma once

#include "Lifecycle.hpp"
#include "GatherPolicy.hpp"
#include <apps/openmw/mwbase/environment.hpp>
#include <apps/openmw/mwbase/world.hpp>
#include <apps/openmw/mwmechanics/pathgrid.hpp>
#include <apps/openmw/mwworld/cell.hpp>
#include <apps/openmw/mwworld/cellstore.hpp>
#include <apps/openmw/mwworld/class.hpp>
#include <apps/openmw/mwworld/containerstore.hpp>
#include <apps/openmw/mwworld/esmstore.hpp>
#include <apps/openmw/mwworld/worldmodel.hpp>
#include <components/esm3/loadingr.hpp>
#include <components/misc/coordinateconverter.hpp>

namespace OpenMWPS3::Real::Gathering
{
    using Ptr = MWWorld::Ptr;
    struct Pin { ESM::RefNum source, cargo; int count = 0; };
    struct Job
    {
        std::string id, name;
        std::vector<Pin> pins;
        int wanted = 0, picked = 0, handed = 0;
        bool attempted = false, settled = false;
        bool awaiting() const { return !settled && picked > handed; }
    };
    struct Choice
    {
        std::string id, name;
        osg::Vec3f point;
        std::vector<Pin> pins;
        int quantity = 0;
    };
    inline bool loose(const Ptr& item, const MWWorld::CellStore* cell)
    {
        if (item.isEmpty() || !item.isInCell() || item.getCell() != cell || item.getType() != ESM::REC_INGR
            || !item.getRefData().isEnabled() || item.getRefData().isDeletedByContentFile()) return false;
        const auto& r = item.getCellRef();
        return r.getCount(false) > 0 && r.getOwner().empty() && r.getFaction().empty() && r.getGlobalVariable().empty()
            && !item.getRefData().getLuaScripts()
            && item.get<ESM::Ingredient>()->mBase->mScript.empty();
    }
    inline bool clearReach(const osg::Vec3f& ground, const osg::Vec3f& item)
    {
        const auto origin = ground + osg::Vec3f(0,0,54);
        const auto diff = item + osg::Vec3f(0,0,10) - origin;
        const float d = diff.length();
        return d < 1 || MWBase::Environment::get().getWorld()->getDistToNearestRayHit(origin,diff / d,d,false) >= d - 4;
    }
    inline bool capacity(const Ptr& actor, float weight)
    {
        const auto& cls = actor.getClass();
        return weight <= std::max(0.f,cls.getCapacity(actor) - cls.getEncumbrance(actor)) + .001f;
    }
    // Group sources at a single connected walkable waypoint, so every advertised unit
    // is a loose object the NPC can actually approach. Never enumerate container inventories.
    template<class Reserved> std::vector<Choice> choices(const Ptr& actor, Reserved reserved)
    {
        const auto& env = MWBase::Environment::get();
        auto* cell = actor.getCell();
        const auto* grid = env.getESMStore()->get<ESM::Pathgrid>().search(*cell->getCell());
        if (!grid || grid->mPoints.empty()) return {};
        const auto home = actor.getRefData().getPosition().asVec3();
        const auto cv = Misc::makeCoordinateConverter(*cell->getCell());
        std::vector<osg::Vec3f> points;
        std::size_t start = 0;
        for (const auto& p : grid->mPoints)
        {
            points.push_back(cv.toWorldVec3(osg::Vec3f(p.mX,p.mY,p.mZ)));
            if ((points.back()-home).length2() < (points[start]-home).length2()) start = points.size()-1;
        }
        MWMechanics::PathgridGraph graph(*grid);
        std::map<std::pair<std::string,size_t>,Choice> clusters;
        cell->forEachType<ESM::Ingredient>([&](const Ptr& item) {
            if (!loose(item,cell)) return true;
            const auto pos = item.getRefData().getPosition().asVec3();
            if ((pos-home).length2() > 2400.f * 2400.f) return true;
            int qty = std::min(5,item.getCellRef().getCount());
            const float weight = item.getClass().getWeight(item);
            while (qty && !capacity(actor,weight * qty)) --qty;
            if (!qty) return true;
            env.getWorldModel()->registerPtr(item);
            const auto ref = item.getCellRef().getRefNum();
            if (reserved(ref)) return true;
            size_t best = points.size();
            float near = 120.f * 120.f;
            for (size_t i = 0; i < points.size(); ++i)
            {
                const float d = (points[i]-pos).length2();
                if (d <= near && graph.isPointConnected(start,i) && clearReach(points[i],pos))
                { near=d; best=i; }
            }
            if (best==points.size()) return true;
            const auto& record = *item.get<ESM::Ingredient>()->mBase;
            const std::string id(record.mId.toString());
            auto& choice = clusters[{id,best}];
            int take = std::min(5-choice.quantity,qty);
            while (take && !capacity(actor,weight*(choice.quantity+take))) --take;
            if (take<=0) return true;
            choice.id=id; choice.name=record.mName; choice.point=points[best];
            choice.pins.push_back({ref,{},take}); choice.quantity+=take; return true;
        });
        std::vector<Choice> sorted;
        for (auto& [_,c] : clusters) sorted.push_back(std::move(c));
        std::sort(sorted.begin(),sorted.end(),[&](const auto& a,const auto& b) {
            if (a.quantity!=b.quantity) return a.quantity>b.quantity;
            const auto da=(a.point-home).length2(), db=(b.point-home).length2();
            return da==db ? a.id<b.id : da<db;
        });
        std::set<std::string> unique;
        std::vector<Choice> result;
        for (auto& c:sorted) if (unique.insert(c.id).second)
        { result.push_back(std::move(c)); if (result.size()==8) break; }
        return result;
    }
    inline bool canReachPins(const Job& job,const Ptr& actor)
    {
        const auto here=actor.getRefData().getPosition().asVec3();
        auto model=MWBase::Environment::get().getWorldModel();
        for (const auto& pin:job.pins)
        {
            auto target=model->getPtr(pin.source);
            // A removed, owned or moved stack is handled by the definitive pickup recheck.
            if (!loose(target,actor.getCell())) continue;
            const auto point=target.getRefData().getPosition().asVec3();
            if (!GatherPolicy::withinReach((point-here).length2(),clearReach(here,point))) return false;
        }
        return true;
    }
    inline void pickup(Job& job, const Ptr& actor, const osg::Vec3f& waypoint, bool visible)
    {
        if (job.id.empty() || job.attempted) return;
        job.attempted=true;
        if (actor.isEmpty() || !actor.isInCell()) return;
        auto& env=MWBase::Environment::get();
        auto* cell=actor.getCell();
        std::map<ESM::RefNum,Ptr> sources;
        cell->forEachType<ESM::Ingredient>([&](const Ptr& item) {
            if (loose(item,cell) && item.get<ESM::Ingredient>()->mBase->mId.toString()==job.id)
                sources.emplace(item.getCellRef().getRefNum(),item);
            return true;
        });
        float weight=0;
        for (const auto& pin:job.pins)
        {
            const auto i=sources.find(pin.source);
            if (i==sources.end() || i->second.getCellRef().getCount()<pin.count) return;
            const auto pos=i->second.getRefData().getPosition().asVec3();
            if ((pos-waypoint).length2() > 175.f*175.f) return;
            if (visible && !GatherPolicy::withinReach((pos-actor.getRefData().getPosition().asVec3()).length2(),
                clearReach(actor.getRefData().getPosition().asVec3(),pos))) return;
            weight+=pin.count*i->second.getClass().getWeight(i->second);
        }
        if (!capacity(actor,weight)) return;
        auto& store=actor.getClass().getContainerStore(actor);
        for (auto& pin:job.pins)
        {
            auto item=sources.at(pin.source);
            const int original=item.getCellRef().getCount();
            // A partial source remains in the world with its original RefNum.
            // Add ordinary ingredient units by base ID to allocate a separate inventory ref.
            auto cargo=*store.add(item.getCellRef().getRefId(),pin.count,false);
            if (original==pin.count) env.getWorld()->deleteObject(item);
            else item.getCellRef().setCount(original-pin.count);
            const int merged=cargo.getCellRef().getCount();
            if (merged>pin.count) cargo=*store.unstack(cargo,merged-pin.count);
            pin.cargo=cargo.getCellRef().getRefNum();
            job.picked+=pin.count;
        }
        std::printf("OPENMW_PS3_GATHER picked=%d wanted=%d visible=%d\n",job.picked,job.wanted,int(visible));
    }
    inline std::string deliver(Job& job,const Ptr& actor,const Ptr& player)
    {
        if (!job.awaiting()) return {};
        auto& from=actor.getClass().getContainerStore(actor);
        auto& to=player.getClass().getContainerStore(player);
        std::vector<std::pair<Ptr,int>> stacks;
        float weight=0;
        for (auto i=from.begin(MWWorld::ContainerStore::Type_Ingredient);i!=from.end();++i)
        {
            auto item=*i;
            for (const auto& pin:job.pins)
                if (pin.cargo.isSet() && pin.cargo==item.getCellRef().getRefNum()
                    && item.get<ESM::Ingredient>()->mBase->mId.toString()==job.id)
                {
                    const int take=std::min(pin.count,item.getCellRef().getCount());
                    if (take>0) { stacks.emplace_back(item,take); weight+=take*item.getClass().getWeight(item); }
                }
        }
        if (!capacity(player,weight)) return "I have your "+job.name+". Make some room to carry it.";
        for (const auto& [item,count]:stacks)
        {
            auto received=*to.add(item.getCellRef().getRefId(),count,false);
            const int removed=from.remove(item,count);
            if (removed<count) to.remove(received,count-removed);
            job.handed+=removed;
        }
        job.settled=true;
        std::printf("OPENMW_PS3_GATHER handed=%d wanted=%d\n",job.handed,job.wanted);
        return job.handed ? "I brought you "+std::to_string(job.handed)+" "+job.name+"."
            : "I no longer have the "+job.name+" I gathered.";
    }
}
