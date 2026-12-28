#pragma once

#include "Lifecycle.hpp"
#include "DeathJournal.hpp"
#include "Patrol.hpp"
#include "Gathering.hpp"
#include "GuardOrder.hpp"
#include "Hire.hpp"
#include "Http.hpp"

#include <apps/openmw/mwbase/environment.hpp>
#include <apps/openmw/mwbase/mechanicsmanager.hpp>
#include <apps/openmw/mwbase/statemanager.hpp>
#include <apps/openmw/mwbase/world.hpp>
#include <apps/openmw/mwbase/windowmanager.hpp>
#include <apps/openmw/mwmechanics/actorutil.hpp>
#include <apps/openmw/mwmechanics/aicombat.hpp>
#include <apps/openmw/mwmechanics/aitravel.hpp>
#include <apps/openmw/mwmechanics/aiwander.hpp>
#include <apps/openmw/mwmechanics/pathgrid.hpp>
#include <apps/openmw/mwworld/actionteleport.hpp>
#include <apps/openmw/mwstate/character.hpp>
#include <apps/openmw/mwworld/cell.hpp>
#include <apps/openmw/mwworld/cellstore.hpp>
#include <apps/openmw/mwworld/esmstore.hpp>
#include <apps/openmw/mwworld/timestamp.hpp>
#include <apps/openmw/mwworld/worldmodel.hpp>
#include <components/esm3/esmreader.hpp>
#include <components/esm3/esmwriter.hpp>
#include <components/esm3/loadnpc.hpp>
#include <components/misc/coordinateconverter.hpp>
#include <ctime>
#include <limits>

namespace OpenMWPS3::Real
{
    const std::string& lifecycleClient();

    namespace Life
    {
        using Ref = ESM::RefNum;
        using Ptr = MWWorld::Ptr;
        using AI = MWMechanics::AiPackageTypeId;
        enum Phase { None, Outbound, Recovery, Returning, Finished, Cancelled, Lost, Interrupted };
        struct Post
        {
            std::string name, cell;
            osg::Vec3f point;
        };
        enum Duty { Following, Moving, Standing, Obstructed };
        struct GuardJob
        {
            std::uint32_t duty = Following;
            Post target;
            float seconds = 0;
            bool posted() const { return duty == Moving || duty == Standing; }
        };
        struct Scout
        {
            Gathering::Job goods;
            std::vector<Post> posts;
            GuardJob guard;
            std::string base, client, turn, cell, reset;
            osg::Vec3f home, destination;
            Ref enemy;
            float elapsed = 0;
            std::uint32_t phase = None;
            bool travel = false, combat = false, encountered = false, defeated = false, treated = false;
            bool reached = false, simulated = false, placeHome = false, suspendHire = false, needsTreatment = false, travelHome = false;
            // Claude 2026-12-15 (v4.96): gold the player left with the guard through Companion Share. All other
            // gold on the guard (the pay above all) is the guard's own: taking it there ends in a fight.
            std::uint32_t stored = 0;
            bool robbed = false;
        };
        static constexpr std::uint32_t MaxStored = 0xfffff; // shares the FLAG word of the save
        struct Share { Ref guard; int gold = 0; bool open = false; };
        static Share share;
        // The game save owns expedition and native-contract state. No Ptr survives a cleanup.
        static std::map<Ref, Scout> scouts;
        static Deaths::Journal deaths("/dev_hdd0/game/OMWP00010/USRDIR/config/psreal-deaths.log");
        static Http http;
        static std::string sending;
        static Clock::time_point nextSend{}, nextScan{}, nextDiscovery{};
        static float playSeconds = 0;
        static std::string familyToken;

        static std::uint64_t hash(std::string_view value)
        {
            std::uint64_t v = 14695981039346656037ull;
            for (unsigned char c : value) { v ^= c; v *= 1099511628211ull; }
            return v;
        }

        static std::string player()
        {
            const auto* c = MWBase::Environment::get().getStateManager()->getCurrentCharacter();
            return c ? "save-" + std::to_string(hash(c->getPath().filename().string())) : std::string();
        }

        static std::string actorId(const Ptr& actor)
        {
            const auto ref = actor.getCellRef().getRefNum();
            std::string id = std::string(actor.get<ESM::NPC>()->mBase->mId.toString()) + "@"
                + std::to_string(ref.mContentFile) + "." + std::to_string(ref.mIndex);
            if (id.size() > 150)
            {
                size_t n = 150;
                while (n && (static_cast<unsigned char>(id[n]) & 0xc0) == 0x80) --n;
                id.resize(n);
            }
            return id;
        }
        static std::string quote(const std::string& value)
        {
            std::string out = "\"";
            for (unsigned char c : value)
            {
                if (c < 32) { constexpr char d[] = "0123456789abcdef"; out += "\\u00"; out += d[c >> 4]; out += d[c & 15]; }
                else { if (c == '"' || c == '\\') out += '\\'; out += char(c); }
            }
            return out + '"';
        }
        static bool active(const Scout& s) { return s.phase >= Outbound && s.phase <= Returning; }
        static int purse(const Ptr& actor)
        {
            return actor.getClass().getContainerStore(actor).count(MWWorld::ContainerStore::sGoldId);
        }
        static bool payGuarded()
        {
            std::FILE* off = std::fopen("/dev_hdd0/game/OMWP00010/USRDIR/config/guard-pay-off", "rb");
            if (off) std::fclose(off);
            return !off;
        }
        static bool npc(const Ptr& actor)
        {
            return !actor.isEmpty() && actor.getType() == ESM::REC_NPC_ && actor.isInCell()
                && actor.getCellRef().getRefNum().isSet() && actor != MWMechanics::getPlayer();
        }
        static osg::Vec3f waypoint(const Ptr& actor)
        {
            const auto here = actor.getRefData().getPosition().asVec3();
            const auto& cell = *actor.getCell()->getCell();
            const auto* grid = MWBase::Environment::get().getESMStore()->get<ESM::Pathgrid>().search(cell);
            if (!grid || grid->mPoints.size() < 2) return here;
            const auto converter = Misc::makeCoordinateConverter(cell);
            std::vector<osg::Vec3f> points;
            std::size_t nearest = 0;
            for (const auto& p : grid->mPoints)
            {
                points.push_back(converter.toWorldVec3(osg::Vec3f(p.mX, p.mY, p.mZ)));
                if ((points.back() - here).length2() < (points[nearest] - here).length2()) nearest = points.size() - 1;
            }
            // Pick a reachable patrol point within the local cell, away from the start.
            const MWMechanics::PathgridGraph graph(*grid);
            float best = 0;
            osg::Vec3f route = here;
            for (size_t i = 0; i < points.size(); ++i)
            {
                const float distance = (points[i] - here).length2();
                if (distance > best && distance <= 2400.f * 2400.f && graph.isPointConnected(nearest, i))
                { best = distance; route = points[i]; }
            }
            return route;
        }
        static bool ownTravel(const std::shared_ptr<MWMechanics::AiPackage>& p, const osg::Vec3f& point)
        {
            return p->getTypeId() == AI::Travel && static_cast<const MWMechanics::AiTravel&>(*p).getDestination() == point;
        }
        static void stopTravel(const Ptr& actor, Scout& s)
        {
            if (!s.travel) return;
            const auto& ownedPoint = s.travelHome ? s.home : s.destination;
            actor.getClass().getCreatureStats(actor).getAiSequence().erasePackageIf(
                [&](const auto& p) { return ownTravel(p, ownedPoint); });
            s.travel = false;
        }
        static void walk(const Ptr& actor, Scout& s, const osg::Vec3f& point)
        {
            auto& ai = actor.getClass().getCreatureStats(actor).getAiSequence();
            if (ai.isInCombat() || ai.isInPursuit() || !actor.isInCell()
                || actor.getCell()->getCell()->getId().serializeText() != s.cell) return;
            const bool towardsHome = point == s.home;
            if (s.travel && towardsHome != s.travelHome) stopTravel(actor,s);
            const auto gap=(actor.getRefData().getPosition().asVec3() - point).length();
            if (!s.goods.id.empty() && !towardsHome ? gap<25.f : Patrol::arrived(gap, (s.home-s.destination).length())) return;
            if (std::any_of(ai.begin(), ai.end(), [&](const auto& p) { return ownTravel(p, point); })) return;
            ai.stack(MWMechanics::AiTravel(point.x(), point.y(), point.z(), false), actor, false);
            s.travel = true; s.travelHome = towardsHome;
        }
        static void stopCombat(const Ptr& actor, Scout& s)
        {
            if (!s.combat) return;
            actor.getClass().getCreatureStats(actor).getAiSequence().erasePackageIf([&](const auto& p) {
                if (p->getTypeId() != AI::Combat) return false;
                const auto target = p->getTarget();
                return !target.isEmpty() && target.getCellRef().getRefNum() == s.enemy;
            });
            s.combat = false;
        }
        static void scoutEncounter(const Ptr& actor, Scout& s)
        {
            auto& stats = actor.getClass().getCreatureStats(actor);
            auto& ai = stats.getAiSequence();
            if (s.encountered || ai.isInCombat() || ai.isInPursuit()) return;
            std::vector<Ptr> nearby;
            const auto pos = actor.getRefData().getPosition().asVec3();
            MWBase::Environment::get().getMechanicsManager()->getActorsInRange(pos, 900, nearby);
            float distance = std::numeric_limits<float>::max();
            Ptr closest;
            for (const auto& ptr : nearby)
            {
                if (ptr.getType() != ESM::REC_CREA || ptr.getCell() != actor.getCell() || !ptr.getRefData().isEnabled()
                    || ptr.getClass().isEssential(ptr) || !ptr.getClass().getScript(ptr).empty()) continue;
                const auto& other = ptr.getClass().getCreatureStats(ptr);
                if (other.isDead() || other.getAiSetting(MWMechanics::AiSetting::Fight).getModified() < 70
                    || other.getAiSequence().hasPackage(AI::Follow)) continue;
                const float d = (ptr.getRefData().getPosition().asVec3() - pos).length2();
                if (d < distance) { distance = d; closest = ptr; }
            }
            if (closest.isEmpty()) return;
            s.enemy = closest.getCellRef().getRefNum();
            ai.stack(MWMechanics::AiCombat(closest), actor, false);
            s.encountered = s.combat = true;
        }
        static void change(Scout& s, Phase phase)
        {
            std::printf("OPENMW_PS3_PATROL phase=%u next=%u active_seconds=%.2f reached=%d offscreen=%d\n",
                unsigned(s.phase), unsigned(phase), s.elapsed, int(s.reached), int(s.simulated));
            s.phase = phase;
            s.elapsed = 0;
        }
        static void restoreHire(const Ptr& actor, Scout& s)
        {
            if (!s.suspendHire || actor.isEmpty()) return;
            auto& stats = actor.getClass().getCreatureStats(actor);
            if (stats.isDead()) return;
            if (stats.getAiSequence().isInCombat()) return;
            if (!stats.getAiSequence().hasPackage(AI::Follow)) Hire::start(actor, MWMechanics::getPlayer());
            s.suspendHire = false;
        }

        // Stationary wander has no time limit. Tag the unused time-of-day
        // field so cancellation after loading cannot erase a vanilla wander.
        static bool ourWatch(const std::shared_ptr<MWMechanics::AiPackage>& p)
        {
            if (p->getTypeId() != AI::Wander) return false;
            ESM::AiSequence::AiSequence state;
            p->writeState(state);
            if (state.mPackages.size() != 1 || state.mPackages[0].mType != ESM::AiSequence::Ai_Wander) return false;
            const auto& data = static_cast<const ESM::AiSequence::AiWander&>(*state.mPackages[0].mPackage).mData;
            return !data.mDistance && !data.mDuration && data.mTimeOfDay == Guard::StationaryTag;
        }
        static void endWatch(const Ptr& actor, Scout& s)
        {
            if (s.guard.posted())
            {
                auto& ai = actor.getClass().getCreatureStats(actor).getAiSequence();
                if (s.guard.duty == Moving)
                    ai.erasePackageIf([&](const auto& p){ return ownTravel(p, s.guard.target.point); });
                ai.erasePackagesIf(ourWatch);
            }
            s.guard = {};
        }
        static void advanceGuard(const Ptr& actor, Scout& s, float elapsed)
        {
            auto& stats = actor.getClass().getCreatureStats(actor);
            auto& ai = stats.getAiSequence();
            auto& g = s.guard;
            if (stats.isDead() || !configuration().enabled || !configuration().actions)
            {
                endWatch(actor,s);
                s.suspendHire = !stats.isDead();
                restoreHire(actor,s);
                return;
            }
            if (elapsed <= 0 || !actor.getRefData().getBaseNode() || ai.isInCombat() || ai.isInPursuit()) return;
            const bool sameCell = actor.getCell()->getCell()->getId().serializeText() == g.target.cell;
            if (sameCell && g.duty == Standing) return;
            const auto& point = g.target.point;
            if (sameCell && (actor.getRefData().getPosition().asVec3()-point).length2() <= 96.f*96.f)
            {
                ai.erasePackageIf([&](const auto& p){ return ownTravel(p,point); });
                g.duty = Standing;
                std::printf("OPENMW_PS3_GUARD arrived=1\n");
                return;
            }
            // Do not simulate arrival offscreen or force a move through a wall.
            g.seconds += elapsed;
            if (sameCell && g.seconds <= 90.f
                && std::any_of(ai.begin(),ai.end(),[&](const auto& p){return ownTravel(p,point);})) return;
            endWatch(actor,s);
            s.guard.duty = Obstructed;
            s.suspendHire = true;
            restoreHire(actor,s);
            MWBase::Environment::get().getWindowManager()->messageBox("Your bodyguard couldn't reach the post.");
        }
        static void heal(const Ptr& actor, Scout& s)
        {
            if (!s.needsTreatment) return;
            auto& stats = actor.getClass().getCreatureStats(actor);
            if (stats.isDead() || stats.getAiSequence().isInCombat()) return;
            auto hp = stats.getHealth();
            if (hp.getCurrent() < hp.getModified())
            {
                hp.setCurrent(std::min(hp.getModified(), hp.getCurrent() + std::max(1.f, .15f * hp.getModified())));
                stats.setHealth(hp);
                s.treated = true;
            }
            s.needsTreatment = false;
        }
        static void advance(const Ptr& actor, Scout& s, float elapsed)
        {
            const bool physical = !actor.isEmpty();
            if (s.guard.posted())
            {
                if (physical) advanceGuard(actor,s,elapsed);
                return;
            }
            const bool visible = physical && actor.getRefData().getBaseNode() != nullptr;
            const bool dead = physical && actor.getClass().getCreatureStats(actor).isDead();
            if (!configuration().actions || !configuration().enabled || dead)
            {
                if (active(s)) change(s, dead ? Lost : Cancelled);
                if (physical) { stopTravel(actor, s); stopCombat(actor, s); restoreHire(actor, s); }
                s.placeHome = s.needsTreatment = false;
                return;
            }
            if (!active(s))
            {
                if (!visible) return;
                if (s.placeHome)
                {
                    stopTravel(actor, s); stopCombat(actor, s);
                    if (actor.getCell()->getCell()->getId().serializeText() != s.cell) change(s, Interrupted);
                    else
                    {
                        auto moved = MWBase::Environment::get().getWorld()->moveObject(actor, s.home);
                        moved.getClass().adjustPosition(moved, false);
                    }
                    s.placeHome = false;
                }
                heal(actor, s); restoreHire(actor, s);
                return;
            }
            if (elapsed <= 0) return;
            s.elapsed += elapsed;
            const float length = (s.home - s.destination).length(), leg = Patrol::leg(length);
            if (!visible)
            {
                if (!s.simulated) std::printf("OPENMW_PS3_PATROL offscreen=1 phase=%u\n", unsigned(s.phase));
                s.simulated = true;
                if (s.phase == Outbound && s.elapsed >= leg)
                {
                    s.reached = true;
                    Gathering::pickup(s.goods,actor,s.destination,false);
                    change(s, Recovery);
                }
                else if (s.phase == Recovery && s.elapsed >= Patrol::Rest) { s.needsTreatment = true; change(s, Returning); }
                else if (s.phase == Returning && s.elapsed >= leg) { s.placeHome = true; change(s, Finished); }
                return;
            }
            auto& stats = actor.getClass().getCreatureStats(actor);
            auto& ai = stats.getAiSequence();
            if (actor.getCell()->getCell()->getId().serializeText() != s.cell)
            {
                stopCombat(actor, s); stopTravel(actor, s); change(s, Interrupted); restoreHire(actor, s);
                return;
            }
            if (s.phase != Outbound && s.combat) stopCombat(actor, s);
            if (s.phase == Outbound)
            {
                const auto distance = (actor.getRefData().getPosition().asVec3() - s.destination).length();
                if (s.goods.id.empty()) s.reached = s.reached || Patrol::arrived(distance,length);
                else s.reached = GatherPolicy::arrived(distance,Gathering::canReachPins(s.goods,actor));
                if (!s.reached) walk(actor, s, s.destination);
                if (s.goods.id.empty()) scoutEncounter(actor, s);
                if (s.enemy.isSet())
                {
                    const auto enemy = MWBase::Environment::get().getWorldModel()->getPtr(s.enemy);
                    if (!enemy.isEmpty() && enemy.getClass().getCreatureStats(enemy).isDead()) s.defeated = true;
                }
                const bool withdraw = s.encountered && stats.getHealth().getCurrent() <= .35f * stats.getHealth().getModified();
                if (!withdraw && !(s.reached && s.elapsed >= leg && (!ai.isInCombat() || s.defeated)))
                {
                    if (!Patrol::obstructed(s.elapsed, leg)) return;
                    if (!s.reached) { stopCombat(actor, s); stopTravel(actor, s); change(s, Interrupted); restoreHire(actor, s); return; }
                }
                stopCombat(actor, s); stopTravel(actor, s);
                if (s.reached) Gathering::pickup(s.goods,actor,s.destination,true);
                change(s, Recovery);
            }
            if (s.phase == Recovery && s.elapsed >= Patrol::Rest)
            {
                if (ai.isInCombat()) return;
                stopTravel(actor, s);
                s.needsTreatment = true; heal(actor, s);
                change(s, Returning);
            }
            if (s.phase == Returning)
            {
                if (ai.isInCombat()) return;
                const auto distance = (actor.getRefData().getPosition().asVec3() - s.home).length();
                if ((Patrol::arrived(distance,length) || (!s.goods.id.empty() && distance < 65)) && s.elapsed >= leg)
                { stopTravel(actor, s); change(s, Finished); restoreHire(actor, s); }
                else if (Patrol::obstructed(s.elapsed, leg))
                { stopTravel(actor, s); change(s, Interrupted); restoreHire(actor, s); }
                else walk(actor, s, s.home);
            }
        }

        static void deliver()
        {
            const auto& cfg = configuration();
            const auto& client = lifecycleClient();
            if (!sending.empty())
            {
                if (!cfg.enabled || client != deaths.rows.at(sending).client)
                { http.cancel(); sending.clear(); return; }
                http.poll();
                if (http.status == 0) return;
                if (http.status == 200)
                {
                    const auto body = http.take();
                    if (std::string(body.begin(), body.end()) == "OK") deaths.acknowledge(sending);
                }
                nextSend = Clock::now() + std::chrono::seconds(http.status == 200 ? 0 : 8);
                sending.clear();
            }
            if (!cfg.enabled || client.empty() || Clock::now() < nextSend) return;
            // Back off even when the journal is empty. No disk/network work in ordinary render frames.
            nextSend = Clock::now() + std::chrono::seconds(2);
            deaths.load();
            for (const auto& id : deaths.pending(client))
            {
                const auto& row = deaths.rows.at(id);
                auto body = "{\"event\":\"death\",\"client_tag\":" + quote(row.client)
                    + ",\"death_id\":" + quote(id) + ",\"dead_at\":" + std::to_string(row.utc)
                    + ",\"player_id\":" + quote(row.player) + ",\"npc\":{\"id\":" + quote(row.npc) + "}}";
                sending = id;
                http.start(cfg, "/v1/lifecycle", "application/json", {body.begin(), body.end()}, 64, 6);
                break;
            }
        }
    }

    std::string lifecycleFamily()
    {
        using namespace Life;
        if (!familyToken.empty()) return familyToken;
        auto legacy = player();
        if (!legacy.empty()) return legacy;
        if ((!configuration().enabled && lifecycleClient().empty())
            || MWBase::Environment::get().getStateManager()->getState() != MWBase::StateManager::State_Running) return {};
        // Unique prior to the first save. Persist the same identity in optional PSRF records
        // on every branch of this character; an abandoned new game can never be adopted.
        static std::uint64_t serial = 0;
        familyToken = "new-" + std::to_string(std::chrono::system_clock::now().time_since_epoch().count())
            + "-" + std::to_string(Clock::now().time_since_epoch().count()) + "-" + std::to_string(++serial);
        return familyToken;
    }

    bool canStartSoloMission(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (!configuration().enabled || !configuration().actions || !npc(actor)) return false;
        const auto& cls = actor.getClass();
        const auto& stats = cls.getCreatureStats(actor);
        const auto& ai = stats.getAiSequence();
        const auto entry = scouts.find(actor.getCellRef().getRefNum());
        return !stats.isDead() && !cls.isEssential(actor) && cls.getScript(actor).empty()
            && !ai.isInCombat() && !ai.isInPursuit() && !ai.hasPackage(AI::Escort)
            && (!ai.hasPackage(AI::Follow) || Hire::active(actor))
            && (entry == scouts.end() || (!active(entry->second) && !entry->second.goods.awaiting()
                && !entry->second.guard.posted() && !entry->second.suspendHire));
    }
    bool soloMissionActive(const MWWorld::Ptr& actor)
    {
        if (!Life::npc(actor)) return false;
        auto i = Life::scouts.find(actor.getCellRef().getRefNum());
        return i != Life::scouts.end() && Life::active(i->second);
    }

    void observeHireContract(const MWWorld::Ptr& actor)
    {
        if (!Life::npc(actor)) return;
        auto& s = Life::scouts[actor.getCellRef().getRefNum()];
        s.base = actor.getCellRef().getRefId().serializeText(); s.client = lifecycleClient();
    }

    bool guardPosted(const MWWorld::Ptr& actor)
    {
        const auto i = Life::scouts.find(actor.getCellRef().getRefNum());
        return i != Life::scouts.end() && (i->second.guard.posted() || i->second.suspendHire || i->second.robbed);
    }

    bool guardRobbed(const MWWorld::Ptr& actor)
    {
        const auto i = Life::scouts.find(actor.getCellRef().getRefNum());
        return i != Life::scouts.end() && i->second.robbed;
    }

    bool guardAvailable(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (!configuration().enabled || !configuration().actions || !npc(actor)
            || !actor.getRefData().isEnabled() || !actor.getCellRef().getCount()) return false;
        const auto i = scouts.find(actor.getCellRef().getRefNum());
        if (i == scouts.end() || i->second.client != lifecycleClient()
            || i->second.base != actor.getCellRef().getRefId().serializeText() || active(i->second)
            || i->second.goods.awaiting()) return false;
        const auto player = MWMechanics::getPlayer();
        const auto& stats = actor.getClass().getCreatureStats(actor);
        const auto& ai = stats.getAiSequence();
        if (player.getCell() != actor.getCell() || stats.isDead() || stats.getKnockedDown()
            || ai.isInCombat() || ai.isInPursuit() || ai.hasPackage(AI::Escort)
            || (player.getRefData().getPosition().asVec3() - actor.getRefData().getPosition().asVec3()).length2() > 400.f*400.f)
            return false;
        if (std::any_of(ai.begin(),ai.end(),[](const auto& p){return p->getTypeId()==AI::Follow && !Hire::owned(p);}))
            return false;
        return i->second.guard.posted() || Hire::active(actor);
    }

    // Rescue uses existing references and the engine teleport path (including
    // its script notifications). Never use safePlaceObject: it makes a copy.
    static bool recallPoint(const Life::Ptr& player, const Life::Ptr& actor,
        const std::vector<osg::Vec3f>& reserved, osg::Vec3f& out)
    {
        const auto& env = MWBase::Environment::get();
        auto world = env.getWorld();
        const auto origin = player.getRefData().getPosition().asVec3();
        // An unloaded actor has no physics body. Use a conservative NPC
        // footprint, and query through the world's distance-only interface.
        const float scale=std::max(1.f,actor.getCellRef().getScale());
        const float width=34.f*scale, height=144.f*scale;
        auto occupied=reserved;
        {
            std::vector<Life::Ptr> nearby;
            env.getMechanicsManager()->getActorsInRange(origin,400.f,nearby);
            for (const auto& other : nearby)
                if (other!=actor) occupied.push_back(other.getRefData().getPosition().asVec3());
        }
        const osg::Vec3f up(0,0,1);
        for (float radius : {132.f, 206.f, 96.f})
            for (unsigned i=0; i<12; ++i)
            {
                const float angle = player.getRefData().getPosition().rot[2]+i*.5235988f;
                auto p = origin + osg::Vec3f(std::sin(angle),std::cos(angle),0)*radius;
                if (player.getCell()->isExterior()
                    && (std::floor(p.x()/8192.f)!=std::floor(origin.x()/8192.f)
                        || std::floor(p.y()/8192.f)!=std::floor(origin.y()/8192.f))) continue;
                auto close=[&](const osg::Vec3f& q) {
                    const float gap=width+54.f;
                    const auto d=q-p;
                    return std::abs(d.z())<height && d.x()*d.x()+d.y()*d.y()<gap*gap;
                };
                if (std::any_of(occupied.begin(),occupied.end(),close)) continue;
                auto floor=[&](const osg::Vec3f& at) {
                    return at.z()+64.f-world->getDistToNearestRayHit(at+up*64.f,-up,116.f,false);
                };
                p.z()=floor(p);
                if (std::abs(p.z()-origin.z())>36.f || world->isUnderwater(player.getCell(),p)) continue;
                bool clear=true;
                float highest=p.z();
                // Support and headroom at center and four corners, with
                // unbroken paths from the player on both sides of the torso.
                for (unsigned k=0;k<5 && clear;++k)
                {
                    osg::Vec3f q=p;
                    if (k) { q.x()+=(k&1)?width:-width; q.y()+=(k&2)?width:-width; }
                    q.z()=floor(q);
                    highest=std::max(highest,q.z());
                    if (std::abs(q.z()-p.z())>18.f
                        || world->getDistToNearestRayHit(q+up*4.f,up,height+28.f,false)<height+28.f)
                    { clear=false; break; }
                    const auto line=q-origin;
                    for (float z : {32.f,108.f})
                        if (world->getDistToNearestRayHit(origin+up*z,line,line.length(),false)<line.length()-.5f)
                            clear=false;
                }
                if (clear) { p.z()=highest+6.f; out=p; return true; }
            }
        return false;
    }

    std::string recallGuards()
    {
        using namespace Life;
        const auto& env = MWBase::Environment::get();
        if (env.getStateManager()->getState()!=MWBase::StateManager::State_Running)
            return "Load your save first.";
        if (lifecycleClient().empty()) return "Pair with your desktop first.";
        const Ptr player=MWMechanics::getPlayer();
        auto world=env.getWorld();
        if (!player.isInCell() || !world->isTeleportingEnabled() || !world->isOnGround(player)
            || world->isUnderwater(player,0.f)) return "Stand on dry ground where recall is allowed.";
        if (player.getClass().getCreatureStats(player).isDead()
            || !env.getMechanicsManager()->getActorsFighting(player).empty())
            return "Wait until you are out of combat.";
        auto model=env.getWorldModel();
        std::vector<osg::Vec3f> landed;
        unsigned blocked=0, busy=0;
        for (auto& [ref,s] : scouts)
        {
            if (s.base.empty() || s.client!=lifecycleClient()) continue;
            if (active(s) || s.goods.awaiting()) { if (s.suspendHire) ++busy; continue; }
            auto actor=model->getPtr(ref);
            if (actor.isEmpty())
            {
                // Several Imperial Guards can share one base ID. Search only
                // changed cells of this save, using the parking index to
                // reject cells without that base before they are restored.
                const auto base=ESM::RefId::deserializeText(s.base);
                model->forEachLoadedCellStore([&](MWWorld::CellStore& cell) {
                    if (!actor.isEmpty() || !cell.hasState()) return;
                    const auto found=cell.getPtr(base);
                    if (found.isEmpty()) return;
                    if (found.getCellRef().getRefNum()==ref) actor=found;
                    else cell.forEachType<ESM::NPC>([&](const Ptr& p) {
                        if (p.getCellRef().getRefNum()!=ref) return true;
                        actor=p; return false;
                    });
                });
                if (!actor.isEmpty()) model->registerPtr(actor);
            }
            if (!npc(actor) || !actor.isInCell() || actor.getCellRef().getRefNum()!=ref
                || actor.getCellRef().getRefId().serializeText()!=s.base || !actor.getRefData().isEnabled()
                || actor.getCellRef().getCount()<=0) continue;
            const auto& stats=actor.getClass().getCreatureStats(actor);
            const auto& ai=stats.getAiSequence();
            if (stats.isDead() || (!Hire::active(actor) && !s.guard.posted())) continue;
            if (stats.getKnockedDown() || ai.isInCombat() || ai.isInPursuit() || ai.hasPackage(AI::Escort)
                || std::any_of(ai.begin(),ai.end(),[](const auto& p){return p->getTypeId()==AI::Follow && !Hire::owned(p);}))
            { ++busy; continue; }
            osg::Vec3f point;
            if (!recallPoint(player,actor,landed,point)) { ++blocked; continue; }
            ESM::Position pos=player.getRefData().getPosition();
            for (int k=0;k<3;++k) pos.pos[k]=point[k];
            MWWorld::ActionTeleport(player.getCell()->getCell()->getId(),pos,false).execute(actor);
            actor=model->getPtr(ref);
            if (actor.isEmpty() || actor.getCell()!=player.getCell()
                || (actor.getRefData().getPosition().asVec3()-point).length2()>64.f) { ++blocked; continue; }
            endWatch(actor,s);
            Hire::release(actor);
            Hire::start(actor,player);
            s.suspendHire=false;
            landed.push_back(point);
        }
        if (landed.empty() && !busy && !blocked) return "No living hired guards found.";
        std::string result="Recalled "+std::to_string(landed.size());
        if (busy) result+=" / Busy "+std::to_string(busy);
        if (blocked) result+=" / Need open space "+std::to_string(blocked);
        return result;
    }

    std::string guardContext(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        const auto& s = scouts.at(actor.getCellRef().getRefNum());
        const auto cell = actor.getCell()->getCell()->getId().serializeText();
        const auto& g = s.guard;
        std::string state = "I'm following you.";
        if (g.duty == Moving) state = "I'm on my way to my post (" + g.target.name + ").";
        if (g.duty == Standing) state = "I'm standing watch at my post (" + g.target.name + ").";
        if (g.duty == Obstructed) state = "I couldn't reach that post. I'm following you again.";
        std::string list;
        for (const auto& p : s.posts)
            if (p.cell == cell) list += (list.empty() ? "" : ",") + Life::quote(p.name);
        return ",\"bodyguard\":{\"posts\":[" + list + "],\"status\":" + Life::quote(state) + "}";
    }

    bool dismissGuard(const MWWorld::Ptr& actor)
    {
        if (!guardAvailable(actor)) return false;
        auto& s = Life::scouts.at(actor.getCellRef().getRefNum());
        Life::endWatch(actor,s);
        s.posts.clear();
        Hire::release(actor);
        s.suspendHire = false;
        return true;
    }

    static bool guardRoute(const MWWorld::Ptr& actor, int bearing, osg::Vec3f& target)
    {
        const auto here = actor.getRefData().getPosition().asVec3();
        const auto& cell = *actor.getCell()->getCell();
        const auto* grid = MWBase::Environment::get().getESMStore()->get<ESM::Pathgrid>().search(cell);
        if (!grid || grid->mPoints.empty()) return false;
        const auto converter = Misc::makeCoordinateConverter(cell);
        auto point = [&](size_t i) {
            const auto& p = grid->mPoints[i];
            return converter.toWorldVec3(osg::Vec3f(p.mX,p.mY,p.mZ));
        };
        auto nearest = [&](const osg::Vec3f& pos) {
            size_t best = 0;
            for (size_t i=1; i<grid->mPoints.size(); ++i)
                if ((point(i)-pos).length2() < (point(best)-pos).length2()) best = i;
            return best;
        };
        const auto from = nearest(here);
        if ((point(from)-here).length2() > 512.f*512.f) return false;
        const MWMechanics::PathgridGraph graph(*grid);
        if (bearing < 0)
        {
            const auto to = nearest(target);
            return (here-target).length2() <= 2400.f*2400.f && (point(to)-target).length2() <= 320.f*320.f
                && (from == to || graph.isPointConnected(from,to));
        }
        float angle = bearing * .7853981634f;
        if (!cell.isExterior())
        {
            const auto north = actor.getCell()->searchConst(ESM::RefId::stringRefId("northmarker"));
            if (!north.isEmpty()) angle += north.getRefData().getPosition().rot[2];
        }
        const float dx = std::sin(angle), dy = std::cos(angle);
        float best = -1;
        for (size_t i=0; i<grid->mPoints.size(); ++i)
        {
            const auto delta = point(i)-here;
            const auto score = Guard::score(delta.x()*dx+delta.y()*dy, delta.x()*dy-delta.y()*dx, delta.z());
            if (score >= 0 && (best < 0 || score < best) && graph.isPointConnected(from,i))
            { target = point(i); best = score; }
        }
        return best >= 0;
    }

    std::string guardOrder(const MWWorld::Ptr& actor, const std::string& order)
    {
        using namespace Life;
        if (!Guard::valid(order) || !guardAvailable(actor)) return "No hired guard is available here.";
        auto& s = scouts.at(actor.getCellRef().getRefNum());
        if (order == "share")
        {
            const int gold = purse(actor);
            s.stored = std::min<std::uint32_t>(s.stored, std::max(gold, 0));
            share = { actor.getCellRef().getRefNum(), gold, payGuarded() };
            MWBase::Environment::get().getWindowManager()->pushGuiMode(MWGui::GM_Companion, actor);
            const int own = gold - static_cast<int>(s.stored);
            return "Choose items to give or take. Check your guard's carrying capacity." + (share.open && own > 0
                ? " " + std::to_string(own) + " gold is your guard's own pay. Taking it starts a fight." : std::string());
        }
        if (order == "follow")
        {
            if (s.guard.posted()) Hire::start(actor, MWMechanics::getPlayer());
            endWatch(actor,s);
            return "Your bodyguard is following you.";
        }
        const auto here = actor.getRefData().getPosition().asVec3();
        const auto cell = actor.getCell()->getCell()->getId().serializeText();
        Post target{order=="wait" ? "here" : order, cell, here};
        const auto at = order.find(':');
        if (at != std::string::npos)
        {
            target.name = order.substr(at+1);
            auto old = std::find_if(s.posts.begin(),s.posts.end(),[&](const Post& p) {
                return p.cell == cell && p.name == target.name;
            });
            if (order.compare(0,5,"mark:")==0)
            {
                target.point = MWMechanics::getPlayer().getRefData().getPosition().asVec3();
                if (old != s.posts.end()) *old = target;
                else if (s.posts.size() < Guard::MaxPosts) s.posts.push_back(target);
                else return "All eight posts are in use. Visit one and say 'forget post' followed by its name.";
                return "Marked your position as " + target.name + ".";
            }
            if (old == s.posts.end()) return "There is no post by that name in this area.";
            if (order.compare(0,7,"forget:")==0)
            { s.posts.erase(old); return "Forgot the post named " + target.name + "."; }
            target = *old;
        }
        if (order != "wait" && !guardRoute(actor,Guard::bearing(order),target.point))
            return "No connected local route to that post. Your previous order still stands.";
        auto& ai = actor.getClass().getCreatureStats(actor).getAiSequence();
        if (ai.hasPackage(AI::Travel) && s.guard.duty != Moving)
            return "Your guard already has other travel orders.";
        const bool move = (target.point-here).length2() > 64.f*64.f;
        endWatch(actor,s);
        s.guard = {Standing,target,0};
        try
        {
            ai.stack(MWMechanics::AiWander(0,0,Guard::StationaryTag,{},false),actor,false);
            if (move)
            {
                const auto& v = target.point;
                ai.stack(MWMechanics::AiTravel(v.x(),v.y(),v.z(),false),actor,false);
                s.guard.duty = Moving;
            }
            Hire::release(actor);
        }
        catch (...)
        {
            endWatch(actor,s);
            s.suspendHire = true;
            restoreHire(actor,s);
            throw;
        }
        std::printf("OPENMW_PS3_GUARD moving=%d distance=%.1f\n",int(move),(target.point-here).length());
        return move ? "Your guard will walk to the post ("+target.name+") and wait." : "Your guard is holding position.";
    }

    static std::string launchMission(const MWWorld::Ptr& actor, const std::string& turnId,
        const osg::Vec3f& destination, Gathering::Job goods)
    {
        using namespace Life;
        if (!npc(actor) || turnId.empty()) return "No scout is available.";
        auto ref = actor.getCellRef().getRefNum();
        auto it = scouts.find(ref);
        if (it != scouts.end() && it->second.turn == turnId) return {};
        if (!canStartSoloMission(actor)) return "This scout cannot leave their current duties.";
        const auto home = actor.getRefData().getPosition().asVec3();
        if (goods.id.empty() && (destination - home).length2() < 80.f * 80.f) return "There is no reachable patrol route here.";
        Scout next;
        next.goods=std::move(goods);
        if (it != scouts.end())
        {
            next.reset = it->second.reset;
            if (it->second.client == lifecycleClient()) next.posts = it->second.posts;
        }
        next.home = home; next.destination = destination;
        next.base = actor.getCellRef().getRefId().serializeText();
        next.client = lifecycleClient(); next.turn = turnId;
        next.cell = actor.getCell()->getCell()->getId().serializeText(); next.phase = Outbound;
        next.suspendHire = Hire::release(actor);
        walk(actor, next, destination);
        if (!next.travel && (next.goods.id.empty() || (destination-home).length()>65))
        { restoreHire(actor, next); return "The scout cannot start this route."; }
        std::printf("OPENMW_PS3_PATROL dispatch=1 distance=%.1f home=%.1f,%.1f,%.1f\n",
            (home - destination).length(), home.x(), home.y(), home.z());
        scouts[ref] = std::move(next);
        return {};
    }
    std::string startSoloMission(const MWWorld::Ptr& actor, const std::string& turnId)
    {
        if (!Life::npc(actor)) return "No scout is available.";
        return launchMission(actor,turnId,Life::waypoint(actor),{});
    }
    static std::vector<Gathering::Choice> localSources(const MWWorld::Ptr& actor)
    {
        if (!canStartSoloMission(actor)) return {};
        return Gathering::choices(actor,[](const ESM::RefNum& ref) {
            for (const auto& [_, s] : Life::scouts)
                if (Life::active(s) && !s.goods.attempted)
                    for (const auto& pin:s.goods.pins) if (pin.source==ref) return true;
            return false;
        });
    }
    std::vector<GatherSite> gatherSites(const MWWorld::Ptr& actor)
    {
        std::vector<GatherSite> out;
        for (auto& c:localSources(actor)) out.push_back({std::move(c.id),std::move(c.name),c.quantity});
        return out;
    }
    std::string startGatherMission(const MWWorld::Ptr& actor,const std::string& turn,const std::string& resource,int count)
    {
        if (count<1 || count>5) return "I can't carry that order.";
        for (const auto& c:localSources(actor)) if (c.id==resource && c.quantity>=count)
        {
            Gathering::Job job; job.id=c.id; job.name=c.name; job.wanted=count;
            for (auto pin:c.pins)
            {
                pin.count=std::min(pin.count,count);
                job.pins.push_back(pin); count-=pin.count;
                if (!count) break;
            }
            return launchMission(actor,turn,c.point,std::move(job));
        }
        return "I can't find enough unclaimed ingredients for that trip.";
    }
    std::string deliverCollection(const MWWorld::Ptr& actor)
    {
        if (!configuration().enabled || !configuration().actions || !Life::npc(actor)) return {};
        auto i=Life::scouts.find(actor.getCellRef().getRefNum());
        if (i==Life::scouts.end() || !GatherPolicy::canDeliver(Life::active(i->second), !actor.getClass().getCreatureStats(actor).isDead(),
            i->second.client==lifecycleClient(),i->second.goods.awaiting())) return {};
        auto player=MWMechanics::getPlayer();
        if (player.getCell()!=actor.getCell() || (player.getRefData().getPosition().asVec3()-actor.getRefData().getPosition().asVec3()).length()>400.f) return {};
        return Gathering::deliver(i->second.goods,actor,player);
    }

    std::string missionStatus(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (!npc(actor)) return {};
        const auto it = scouts.find(actor.getCellRef().getRefNum());
        if (it == scouts.end() || it->second.client != lifecycleClient()) return {};
        const auto& s = it->second;
        if (s.robbed) return "You took back the gold you had paid me, and we came to blows over it. I won't work for you again.";
        if (!s.goods.id.empty())
        {
            const auto& g=s.goods;
            if (s.phase==Outbound) return "I'm going to gather "+std::to_string(g.wanted)+" "+g.name+".";
            if (g.settled) return g.handed ? "I handed you "+std::to_string(g.handed)+" "+g.name+"."
                : "I lost the "+g.name+" before I could hand it over.";
            if (g.picked) return "I gathered "+std::to_string(g.picked)+" "+g.name+(s.phase==Finished ? " and brought it back." :
                !active(s) ? " before the trip ended. Come see me for it." : " and I'm bringing it back.");
            return "I couldn't bring back the "+g.name+" you asked for.";
        }
        switch (s.phase)
        {
            case Outbound: return s.encountered ? "I ran into a hostile creature on the trail." : "I'm still scouting the trail you sent me down.";
            case Recovery: return "I've stopped to rest before making my way back.";
            case Returning: return "I'm on my way back to where you sent me off.";
            case Finished: return std::string(s.reached ? "I made it to the patrol point and back. " : "I had to turn back before I reached the patrol point. ") + (s.defeated ? "I brought down a hostile creature along the way." :
                s.encountered ? "I ran into a hostile creature and withdrew." : "I have no trouble to report from the trail.")
                + (s.treated ? " I dressed my wounds when I stopped to rest." : "");
            case Cancelled: return "I called off the patrol.";
            case Lost: return "I fell on that patrol.";
            case Interrupted: return "I couldn't finish the route you gave me.";
            default: return {};
        }
    }

    void observeNpcDeath(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (lifecycleClient().empty() || !npc(actor)) return;
        const auto utc = std::time(nullptr);
        if (utc < 1) return;
        const auto client = lifecycleClient(), profile = lifecycleFamily(), id = actorId(actor);
        if (profile.empty()) return;
        deaths.load();
        const std::string seed = std::to_string(hash(client + "/" + profile + "/" + id)) + "-" + std::to_string(utc) + "-";
        unsigned n = 0;
        while (deaths.rows.count(seed + std::to_string(n))) ++n;
        deaths.record({seed + std::to_string(n), client, profile, id, utc});
        auto& s = scouts[actor.getCellRef().getRefNum()];
        s.base = actor.getCellRef().getRefId().serializeText();
        if (configuration().enabled && active(s)) { stopCombat(actor, s); stopTravel(actor, s); s.phase = Lost; }
        nextSend = {};
    }

    bool lifecycleReady(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (!configuration().enabled || !npc(actor)) return true;
        deaths.load();
        for (const auto& key : deaths.actor(lifecycleClient(), lifecycleFamily(), actorId(actor)))
            if (!deaths.rows.at(key).acknowledged) return false;
        return true;
    }

    void observeLifecycleActor(const MWWorld::Ptr& actor)
    {
        using namespace Life;
        if (!configuration().enabled || !npc(actor) || lifecycleClient().empty()) return;
        deaths.load();
        const auto now = std::time(nullptr);
        const Deaths::Entry* last = nullptr;
        for (const auto& key : deaths.actor(lifecycleClient(), lifecycleFamily(), actorId(actor)))
        {
            const auto& d = deaths.rows.at(key);
            if (now >= d.utc + Deaths::Day && (!last || std::tie(d.utc,d.id) > std::tie(last->utc,last->id))) last = &d;
        }
        if (!last) return;
        auto& s = scouts[actor.getCellRef().getRefNum()];
        if (s.reset == last->id) return;
        if (!s.client.empty() && s.client != last->client) return;
        stopTravel(actor, s); stopCombat(actor, s); endWatch(actor,s); Hire::release(actor);
        s = {};
        s.base = actor.getCellRef().getRefId().serializeText();
        s.client = last->client;
        s.reset = last->id;
    }

#ifdef PSREAL_FULL_ACCESS
}
#include "FullAccessNative.hpp"
namespace OpenMWPS3::Real
{
#endif
    namespace Life
    {
        // The share window has closed. Gold the player had put in may come out again; more than that was the
        // guard's pay. Judged only now, so that gold picked up and put back does no harm.
        static void settleShare()
        {
            const auto session = share;
            share = {};
            auto& env = MWBase::Environment::get();
            const auto entry = scouts.find(session.guard);
            const auto actor = env.getWorldModel()->getPtr(session.guard);
            if (entry == scouts.end() || !npc(actor) || actor.getClass().getCreatureStats(actor).isDead()) return;
            auto& s = entry->second;
            const int change = purse(actor) - session.gold, stored = static_cast<int>(s.stored);
            if (stored + change >= 0)
            {
                s.stored = std::min<std::uint32_t>(stored + change, MaxStored);
                return;
            }
            const int taken = -change - stored;
            s.stored = 0;
            s.robbed = true;
            endWatch(actor, s);
            s.posts.clear();
            Hire::release(actor);
            s.suspendHire = false;
            std::printf("PSReal guard robbed actor=%s gold=%d\n", actorId(actor).c_str(), taken);
            const auto windows = env.getWindowManager();
            if (windows->containsMode(MWGui::GM_Dialogue)) windows->removeGuiMode(MWGui::GM_Dialogue);
            windows->messageBox(std::string(actor.getClass().getName(actor)) + ": \"Those " + std::to_string(taken)
                + " gold were my pay. Thief!\"");
            env.getMechanicsManager()->startCombat(actor, MWMechanics::getPlayer(), nullptr);
        }
    }
    void updateLifecycle(float dt)
    {
        using namespace Life;
#ifdef PSREAL_FULL_ACCESS
        Autonomy::update();
#endif
        // No NPC, world or state manager may be touched while startup is still constructing them.
        if (!configuration().enabled && scouts.empty() && sending.empty()) return;
        deliver();
        const auto& env = MWBase::Environment::get();
        if (env.getStateManager()->getState() != MWBase::StateManager::State_Running) return;
        if (share.open && !env.getWindowManager()->containsMode(MWGui::GM_Companion)) settleShare();
        if (configuration().enabled && !lifecycleClient().empty() && Clock::now() >= nextDiscovery)
        {
            nextDiscovery = Clock::now() + std::chrono::seconds(10);
            deaths.load();
            const auto utc = std::time(nullptr);
            // A background scan must not allocate a new family before the first real interaction.
            const auto family = familyToken.empty() ? player() : familyToken;
            if (!family.empty()) deaths.forFamily(lifecycleClient(), family, [&](const auto& id, const auto& ids) {
                const auto at = id.rfind('@');
                Ref ref;
                int end = 0;
                if (at == std::string::npos || std::sscanf(id.c_str() + at + 1, "%d.%u%n", &ref.mContentFile, &ref.mIndex, &end) != 2
                    || at + 1 + size_t(end) != id.size() || scouts.count(ref)) return;
                if (std::none_of(ids.begin(),ids.end(),[&](const auto& key){return utc >= deaths.rows.at(key).utc + Deaths::Day;})) return;
                auto actor = env.getWorldModel()->getPtr(ref);
                if (npc(actor) && actorId(actor) == id) observeLifecycleActor(actor);
            });
        }
        if (scouts.empty()) return;
        const bool playing = !env.getWindowManager()->isGuiMode();
        playSeconds += Patrol::frame(dt, playing);
        if (Clock::now() < nextScan) return;
        nextScan = Clock::now() + std::chrono::seconds(1);
        float elapsed = playSeconds;
        playSeconds = 0;
        if (env.getStateManager()->getState() != MWBase::StateManager::State_Running) return;
        for (auto& [ref, s] : scouts)
        {
            auto actor = MWBase::Environment::get().getWorldModel()->getPtr(ref);
            if (actor.isEmpty() && !s.goods.id.empty() && s.phase==Outbound && elapsed>0
                && s.elapsed+elapsed>=Patrol::leg((s.destination-s.home).length()))
            {
                // After loading a save from another cell, restore just the origin's logical
                // cell data at pickup. No scene activation or rendering is needed.
                auto& origin=env.getWorldModel()->getCell(ESM::RefId::deserializeText(s.cell));
                origin.forEachType<ESM::NPC>([&](const MWWorld::Ptr& p){
                    if (p.getCellRef().getRefNum()!=ref) return true;
                    actor=p; env.getWorldModel()->registerPtr(p); return false;
                });
            }
            if (!actor.isEmpty() && (!npc(actor) || actor.getCellRef().getRefId().serializeText() != s.base)) continue;
            if (!actor.isEmpty()) observeLifecycleActor(actor);
            advance(actor, s, elapsed);
        }
    }

    void clearLifecycle() {
#ifdef PSREAL_FULL_ACCESS
        Autonomy::clear();
#endif
        Life::scouts.clear(); Life::share = {}; Life::familyToken.clear(); Life::nextScan = {}; Life::nextDiscovery = {}; Life::playSeconds = 0;
    }
    size_t lifecycleRecordCount() {
#ifdef PSREAL_FULL_ACCESS
        return Autonomy::marks.size() + (!Autonomy::caseReceipts.empty() || Autonomy::Delivery::saved()) + !Autonomy::paySeries.empty() + Life::scouts.size() + !Life::familyToken.empty();
#else
        return Life::scouts.size() + !Life::familyToken.empty();
#endif
    }
    static void writePost(ESM::ESMWriter& w, const Life::Post& p)
    {
        w.writeHNString("PNAM",p.name);
        w.writeHNString("PCEL",p.cell);
        const float xyz[] = {p.point.x(),p.point.y(),p.point.z()};
        w.writeHNT("PPOS",xyz);
    }

    static bool readPost(ESM::ESMReader& r, Life::Post& p)
    {
        p.name = r.getHNString("PNAM");
        p.cell = r.getHNString("PCEL");
        float xyz[3];
        r.getHNT("PPOS",xyz);
        p.point.set(xyz[0],xyz[1],xyz[2]);
        return !p.cell.empty() && (Guard::postName(p.name) || Guard::bearing(p.name)>=0)
            && std::isfinite(xyz[0]) && std::isfinite(xyz[1]) && std::isfinite(xyz[2]);
    }

    void writeLifecycle(ESM::ESMWriter& w)
    {
#ifdef PSREAL_FULL_ACCESS
        Autonomy::save(w);
#endif
        if (!Life::familyToken.empty())
        {
            w.startRecord("PSRF"); w.writeHNT("VERS", uint32_t(1));
            w.writeHNString("FMLY", Life::familyToken); w.endRecord("PSRF");
        }
        for (const auto& [ref, s] : Life::scouts)
        {
            const bool guard = s.guard.duty != Life::Following || !s.posts.empty();
            w.startRecord("PSRL"); w.writeHNT("VERS", uint32_t(guard ? 4 : 3));
            w.writeHNT("RIDX", ref.mIndex); w.writeHNT("RCFI", ref.mContentFile);
            w.writeHNString("BASE", s.base); w.writeHNString("CLNT", s.client); w.writeHNString("TURN", s.turn);
            w.writeHNString("CELL", s.cell); w.writeHNString("RSET", s.reset);
            w.writeHNT("TIME", s.elapsed); w.writeHNT("PHAS", s.phase);
            w.writeHNT("EIDX", s.enemy.mIndex); w.writeHNT("ECFI", s.enemy.mContentFile);
            float home[] = {s.home.x(), s.home.y(), s.home.z()}, dest[] = {s.destination.x(), s.destination.y(), s.destination.z()};
            w.writeHNT("HOME", home); w.writeHNT("DEST", dest);
            const uint32_t flags = unsigned(s.travel) | unsigned(s.combat) << 1 | unsigned(s.encountered) << 2
                | unsigned(s.defeated) << 3 | unsigned(s.treated) << 4 | unsigned(s.reached) << 5
                | unsigned(s.simulated) << 6 | unsigned(s.placeHome) << 7 | unsigned(s.suspendHire) << 8
                | unsigned(s.needsTreatment) << 9 | unsigned(s.travelHome) << 10 | unsigned(s.robbed) << 11
                | std::min(s.stored, Life::MaxStored) << 12;
            w.writeHNT("FLAG", flags);
            if (!s.goods.id.empty())
            {
                const auto& g=s.goods;
                w.writeHNString("GOOD",g.id); w.writeHNString("GNAM",g.name);
                w.writeHNT("WANT",g.wanted); w.writeHNT("PICK",g.picked); w.writeHNT("GAVE",g.handed);
                w.writeHNT("GFLG",uint32_t(g.attempted)|(uint32_t(g.settled)<<1));
                for (const auto& p:g.pins)
                {
                    w.writeHNT("PINX",p.source.mIndex); w.writeHNT("PINC",p.source.mContentFile);
                    w.writeHNT("CARX",p.cargo.mIndex); w.writeHNT("CARC",p.cargo.mContentFile); w.writeHNT("QNTY",p.count);
                }
            }
            if (guard)
            {
                w.writeHNT("DUTY",s.guard.duty);
                w.writeHNT("SECS",s.guard.seconds);
                if (s.guard.posted()) writePost(w,s.guard.target);
                for (const auto& p : s.posts) writePost(w,p);
            }
            w.endRecord("PSRL");
        }
    }
    void readLifecycleFamily(ESM::ESMReader& r)
    {
        uint32_t version; r.getHNT(version, "VERS");
        if (version != 1) { r.skipRecord(); return; }
        auto id = r.getHNString("FMLY");
        if (id.size() >= 9 && id.size() <= 96 && id.rfind("new-",0) == 0 && id.find_first_not_of("0123456789-",4) == std::string::npos)
            Life::familyToken = std::move(id);
    }
    void readLifecycle(ESM::ESMReader& r)
    {
        using namespace Life;
        uint32_t v, flags;
        r.getHNT(v, "VERS");
        if (v < 1 || v>4) { r.skipRecord(); return; }
        Ref ref;
        Scout s;
        r.getHNT(ref.mIndex, "RIDX"); r.getHNT(ref.mContentFile, "RCFI");
        s.base = r.getHNString("BASE"); s.client = r.getHNString("CLNT"); s.turn = r.getHNString("TURN");
        s.cell = r.getHNString("CELL"); s.reset = r.getHNString("RSET");
        if (v == 1) { double oldGameTime; r.getHNT(oldGameTime, "STRT"); }
        else r.getHNT(s.elapsed, "TIME");
        r.getHNT(s.phase, "PHAS");
        r.getHNT(s.enemy.mIndex, "EIDX"); r.getHNT(s.enemy.mContentFile, "ECFI");
        r.getHNT("HOME", s.home.x(), s.home.y(), s.home.z());
        r.getHNT("DEST", s.destination.x(), s.destination.y(), s.destination.z());
        r.getHNT(flags, "FLAG");
        if (v>=3 && r.peekNextSub("GOOD"))
        {
            auto& g=s.goods;
            g.id=r.getHNString("GOOD"); g.name=r.getHNString("GNAM");
            r.getHNT(g.wanted,"WANT");r.getHNT(g.picked,"PICK");r.getHNT(g.handed,"GAVE");
            uint32_t f; r.getHNT(f,"GFLG"); g.attempted=f&1;g.settled=f&2;
            if (g.wanted<1 || g.wanted>5 || g.picked<0 || g.picked>g.wanted || g.handed<0 || g.handed>g.picked)
            { r.skipRecord(); return; }
            int total=0;
            while (r.peekNextSub("PINX"))
            {
                Gathering::Pin p;
                r.getHNT(p.source.mIndex,"PINX");r.getHNT(p.source.mContentFile,"PINC");
                r.getHNT(p.cargo.mIndex,"CARX");r.getHNT(p.cargo.mContentFile,"CARC");r.getHNT(p.count,"QNTY");
                if (p.count<1 || p.count>g.wanted-total) { r.skipRecord(); return; }
                total+=p.count;
                if (!r.applyContentFileMapping(p.source)) p.source={};
                if (!r.applyContentFileMapping(p.cargo)) p.cargo={};
                g.pins.push_back(p);
            }
            if(total!=g.wanted) { r.skipRecord(); return; }
        }
        if (v==4)
        {
            r.getHNT(s.guard.duty,"DUTY");
            r.getHNT(s.guard.seconds,"SECS");
            if (s.guard.duty>Obstructed || !(s.guard.seconds>=0 && s.guard.seconds<=90)
                || (s.guard.posted() && (active(s) || !readPost(r,s.guard.target))))
            { r.skipRecord(); return; }
            while (r.peekNextSub("PNAM"))
            {
                Post p;
                if (s.posts.size()>=Guard::MaxPosts || !readPost(r,p) || !Guard::postName(p.name))
                { r.skipRecord(); return; }
                s.posts.push_back(std::move(p));
            }
        }
        if (!ref.isSet() || !r.applyContentFileMapping(ref) || s.phase > Interrupted) return;
        if (!r.applyContentFileMapping(s.enemy)) s.enemy = {};
        s.travel = flags & 1; s.combat = flags & 2; s.encountered = flags & 4; s.defeated = flags & 8; s.treated = flags & 16;
        s.reached = flags & 32; s.simulated = flags & 64; s.placeHome = flags & 128; s.suspendHire = flags & 256; s.needsTreatment = flags & 512;
        s.travelHome = (flags & 1024) || (v == 1 && s.phase == Returning);
        s.robbed = flags & 2048; s.stored = flags >> 12; // both zero in saves from before v4.96
        scouts.emplace(ref, std::move(s));
    }
}
