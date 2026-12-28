#pragma once

// Included after the lifecycle primitives in the selected PS3 save manager.
#include "FullAccess.hpp"
#include "MissionSteering.hpp"
#include "Voice.hpp"
#include "VoiceGain.hpp"
#include <platform/ps3/audio/ClaudeMicrophone.hpp>
#include <components/settings/values.hpp>
#include <mutex>
#include <deque>
#include <apps/openmw/mwmechanics/aiface.hpp>
#include <apps/openmw/mwmechanics/greetingstate.hpp>
#include <apps/openmw/mwbase/soundmanager.hpp>
#include <apps/openmw/mwmechanics/actorutil.hpp>
#include <apps/openmw/mwmechanics/npcstats.hpp>
#include <atomic>
#include <sstream>
#include <apps/openmw/mwworld/inventorystore.hpp>
#include <apps/openmw/mwworld/actiontake.hpp>
#include <components/esm/exteriorcelllocation.hpp>
#include <components/esm/util.hpp>
#include <apps/openmw/mwrender/animation.hpp>
#include <apps/openmw/mwmechanics/character.hpp>
#include <apps/openmw/mwphysics/raycasting.hpp>

namespace OpenMWPS3::Clock { float sunHour(float fallback) noexcept; }

namespace OpenMWPS3::Real::Autonomy
{
    using namespace Life;
    struct Mark
    {
        std::string id, cell, token, lastCell;
        osg::Vec3f original, walk;
        bool walking = false, running = false;
        unsigned performed = 0;
        unsigned arrived = 0, boarding = 0;
        Real::Clock::time_point boardSince{}, pauseUntil{};
        unsigned searched = 0, seatAttempt = 0;
        bool recoverSeat=false;
        osg::Vec3f seatExit;
        unsigned patrolStep=0, walkStep=0;
        osg::Vec3f tripGoal;
        Ref prey{};
        Real::Clock::time_point nextHuntCheck{};
        std::map<int,std::pair<std::string,std::string>> changedSlots;
    };
    static std::map<Ref,Mark> marks;
    static Http exchange;
    static Http audio;
    static Ref speaker, listener;
    static std::string heard, pendingConversation;
    static bool conversing(const Ptr& actor,const Ref& partner,const Ptr& player)
    {
        if(!partner.isSet())return true;
        auto& env=MWBase::Environment::get();
        auto other=env.getWorldModel()->getPtr(partner);
        if(!npc(actor)||!npc(other)||other.getCell()!=player.getCell()||actor.getCell()!=other.getCell()
            || other.getClass().getCreatureStats(other).isDead())return false;
        auto pos=other.getRefData().getPosition().asVec3();
        return (pos-player.getRefData().getPosition().asVec3()).length2()<850.f*850.f
            && (pos-actor.getRefData().getPosition().asVec3()).length2()<400.f*400.f
            && env.getWorld()->getLOS(actor,other) && env.getWorld()->getLOS(player,other);
    }
    static bool awaitingVoice=false;
    constexpr std::uint32_t AmbientSession=0xfffffff0u;
    // v4.94, "Voice by distance" (VoiceGain.hpp): every frame, where the speaking NPC stands from the player.
    static Real::Clock::time_point voiceEnds{};
    static void updateVoiceGain()
    {
        if(!VoiceGain::has(VoiceGain::Distance)){VoiceGain::target.on.store(false);return;}
        const float volume=Settings::sound().mMasterVolume*Settings::sound().mVoiceVolume;
        VoiceGain::Ears ears{volume,volume}; // the dialogue window: the NPC is in front of the player
        if(awaitingVoice || Voice::state.session==AmbientSession)
        {
            auto p=MWBase::Environment::get().getWorldModel()->getPtr(speaker);auto pc=MWMechanics::getPlayer();
            if(voiceEnds!=Real::Clock::time_point{})ears={0.f,0.f};
            else if(!npc(p) || p.getCell()!=pc.getCell())return; // keep the last one; update() ends the line
            else
            {
                const auto& at=pc.getRefData().getPosition();
                const auto way=p.getRefData().getPosition().asVec3()-at.asVec3();
                ears=VoiceGain::place(way.x(),way.y(),way.z(),at.rot[2],volume);
            }
        }
        VoiceGain::target.set(ears);
    }
    static bool pending=false;
    static bool releaseMarks=false;
    static std::atomic<bool> online{false};
    static std::string client, family;
    static Real::Clock::time_point next{}, expires{}, lastSpeech{}, nextRestore{};
    static std::map<Ref,Real::Clock::time_point> greeted;
    static bool popup=true, replaceHello=false, hostVoice=true;
    struct HelloWait { Real::Clock::time_point deadline, until; };
    static std::map<Ref,HelloWait> helloWaits;
    static bool showPassbyText() { return popup && configuration().replies!=ReplyMode::VoiceOnly; }
    static bool playPassbyVoice() { return hostVoice && configuration().replies!=ReplyMode::TextOnly; }
    static unsigned page=0, witnessPage=0;
    static std::string paySeries;
    static unsigned paidTotal=0;
    static std::mutex scheduleMutex;
    static std::string exclusions;
    // Who sends residents to shops and temples: 0 nobody, 1 PSReal, 2 NPC Schedule. The lines name those NPC Schedule
    // leads just now: "\n<s|t|h><g|t|b>\t<reference>\t<record>\t<cell>" (shop, temple, home; going, there, back).
    static int shopVisits=1,templeVisits=1;
    static std::string errandLines;
    static bool home=false;
    static int nightStart=23,nightEnd=6;
    static bool weatherHome=false;
    static Real::Clock::time_point reported{};
    static std::string unhex(const std::string& s)
    {
        auto digit=[](char c){return c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:-1;};
        if (s.size()%2 || s.size()>1024) return {};
        std::string out;
        for(size_t i=0;i<s.size();i+=2) { int a=digit(s[i]),b=digit(s[i+1]); if(a<0||b<0)return {}; out+=char(16*a+b); }
        return out;
    }
    static std::string cellName(MWWorld::CellStore* c)
    {
        const auto* cell=c->getCell();
        if(c->isExterior()) return "#"+std::to_string(cell->getGridX())+","+std::to_string(cell->getGridY());
        return std::string(cell->getNameId());
    }
    static MWWorld::CellStore* cellFor(const std::string& name)
    {
        auto model=MWBase::Environment::get().getWorldModel();
        if(name.empty()||name.size()>240)return nullptr;
        if(name[0]!='#') return &model->getCell(std::string_view(name));
        int x,y,n;
        if(std::sscanf(name.c_str(),"#%d,%d%n",&x,&y,&n)!=2||size_t(n)!=name.size()||std::abs(x)>256||std::abs(y)>256)return nullptr;
        return &model->getExterior({x,y,ESM::Cell::sDefaultWorldspaceId});
    }
    static Ptr transfer(const Ptr& actor,MWWorld::CellStore* destination,const osg::Vec3f& point)
    {
        auto* source=actor.getCell();
        // A persistent reference can already be registered while its source cell is still unloaded.
        if(source->getState()!=MWWorld::CellStore::State_Loaded)source->load();
        return MWBase::Environment::get().getWorld()->moveObject(actor,destination,point);
    }
    static bool reference(const std::string& id,Ref& ref)
    {
        auto at=id.rfind('@');int n=0;
        return at!=std::string::npos && std::sscanf(id.c_str()+at+1,"%d.%u%n",&ref.mContentFile,&ref.mIndex,&n)==2
            && at+1+size_t(n)==id.size() && ref.isSet();
    }
    static bool occupied(const Ptr& p)
    {
        if(!npc(p)||!p.getRefData().isEnabled()||p.getCellRef().getCount()<=0)return true;
        const auto& stats=p.getClass().getCreatureStats(p);
        auto& ai=stats.getAiSequence();
        auto it=scouts.find(p.getCellRef().getRefNum());
        bool otherTravel=false;
        if(ai.hasPackage(AI::Travel))
        {
            auto m=marks.find(p.getCellRef().getRefNum());
            otherTravel=std::any_of(ai.begin(),ai.end(),[&](const auto& pkg){return pkg->getTypeId()==AI::Travel &&
                (m==marks.end()||!m->second.walking||!ownTravel(pkg,m->second.walk));});
        }
        return stats.isDead()||stats.getKnockedDown()||otherTravel||ai.isInCombat()||ai.isInPursuit()||ai.hasPackage(AI::Escort)
            ||ai.hasPackage(AI::Follow)||Hire::active(p)||(it!=scouts.end() && (active(it->second)||it->second.guard.posted()
            ||it->second.goods.awaiting()||it->second.suspendHire));
    }
    static bool guardClass(const Ptr& p)
    {
        auto job=std::string(p.get<ESM::NPC>()->mBase->mClass.toString());
        for(char& ch:job)if(ch>='A' && ch<='Z')ch=char(ch-'A'+'a');
        return job.find("guard")!=std::string::npos;
    }
    static bool protectedActor(const Ptr& p)
    {
        const auto& rec=*p.get<ESM::NPC>()->mBase;
        if(p.getClass().isEssential(p)||!p.getClass().getScript(p).empty()||rec.mAiData.mServices
            ||!rec.mTransport.mList.empty()||guardClass(p))return true;
        std::lock_guard<std::mutex> lock(scheduleMutex);
        return exclusions.find("|"+p.getCellRef().getRefNum().toString()+"|")!=std::string::npos;
    }
    static bool led(const Ptr& p)
    {
        std::lock_guard<std::mutex> lock(scheduleMutex);
        return errandLines.find("\t"+p.getCellRef().getRefNum().toString()+"\t")!=std::string::npos;
    }
    static std::string errandReport(int shop,int temple,const std::string& lines)
    {
        std::string out=",\"visits\":{\"shop\":"+std::to_string(shop)+",\"temple\":"+std::to_string(temple)+"},\"errands\":[";
        size_t at=0;unsigned count=0;
        while(at<lines.size() && count<12)
        {
            const auto end=std::min(lines.find('\n',at),lines.size());
            const std::string line=lines.substr(at,end-at);at=end+1;
            const auto a=line.find('\t'),b=a==std::string::npos?a:line.find('\t',a+1),c=b==std::string::npos?b:line.find('\t',b+1);
            if(a!=2 || c==std::string::npos || (line[0]!='s'&&line[0]!='t') || line.compare(a+1,2,"0x")!=0)continue;
            const unsigned long ref=std::strtoul(line.c_str()+a+1,nullptr,16);
            const std::string id=line.substr(b+1,c-b-1)+"@"+std::to_string(ref>>24)+"."+std::to_string(ref&0xffffff);
            if(id.size()>150)continue;
            if(count++)out+=",";
            out+="{\"id\":"+quote(id)+",\"kind\":"+(line[0]=='s'?"\"shop\"":"\"temple\"")+",\"phase\":"+
                (line[1]=='g'?"\"going\"":line[1]=='t'?"\"there\"":"\"back\"")+",\"to\":"+quote(line.substr(c+1,200))+"}";
        }
        return out+"]";
    }
    #include "TownWatch.hpp"
    static void cancelWalk(const Ptr& p,Mark& m)
    {
        if(m.walking) p.getClass().getCreatureStats(p).getAiSequence().erasePackageIf(
            [&](const auto& pkg){return ownTravel(pkg,m.walk);});
        if(m.running){
            auto& stats=p.getClass().getCreatureStats(p);
            if(!stats.getAiSequence().isInCombat())stats.setMovementFlag(MWMechanics::CreatureStats::Flag_Run,false);
            m.running=false;
        }
        m.walking=false;
    }
    #include "ResidentSeating.hpp"
    static bool validPoint(const osg::Vec3f& p);
    static bool replyHeld(const Ptr& actor);
    #include "JourneyNative.hpp"
    #include "MissionNative.hpp"
    #include "StreetReply.hpp"
    static bool replyHeld(const Ptr& actor)
    {
        return Street::target==actor.getCellRef().getRefNum() && Street::engaged();
    }
    static void recoverSeat(const Ptr& p,Mark& m)
    {
        if(!m.recoverSeat || !npc(p))return;
        m.recoverSeat=false;
        if(cellName(p.getCell())==m.lastCell && (p.getRefData().getPosition().asVec3()-m.seatExit).length2()<170.f*170.f
            && !p.getClass().getCreatureStats(p).isDead())
            MWBase::Environment::get().getWorld()->moveObject(p,p.getCell(),m.seatExit);
    }
    static void restore(Ref ref)
    {
        auto it=marks.find(ref); if(it==marks.end()) return;
        auto& m=it->second;
        auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
        if(p.isEmpty() && !m.lastCell.empty())
            if(auto* c=cellFor(m.lastCell))c->forEachType<ESM::NPC>([&](const Ptr& q){if(q.getCellRef().getRefNum()==ref){p=q;return false;}return true;});
        if(!npc(p)||actorId(p)!=m.id||occupied(p))return;
        // A stale plan or temporary loss of the companion must never recall
        // someone in front of the player. Retry after they leave the scene.
        if(Journey::inScene(p,MWMechanics::getPlayer()) || Journey::speaking(p)){
            cancelWalk(p,m);m.pauseUntil={};return;
        }
        Seats::release(p);recoverSeat(p,m);
        auto* target=cellFor(m.cell);if(!target)return;
        cancelWalk(p,m);
        auto& inv=p.getClass().getInventoryStore(p);
        for(const auto& [slot,ids]:m.changedSlots)
        {
            auto worn=inv.getSlot(slot);
            if(worn==inv.end() || worn->getCellRef().getRefId().toString()!=ids.second)continue;
            if(ids.first.empty()){inv.unequipSlot(slot);continue;}
            for(auto i=inv.begin();i!=inv.end();++i){
                if(i->getCellRef().getRefId().toString()!=ids.first)continue;
                const int allowed=i->getClass().canBeEquipped(*i,p).first;
                if(allowed==1 || (allowed==2 && slot==MWWorld::InventoryStore::Slot_CarriedRight
                    && inv.getSlot(MWWorld::InventoryStore::Slot_CarriedLeft)==inv.end()))inv.equip(slot,i);
                break;
            }
        }
        transfer(p,target,m.original);
        marks.erase(it);
    }
    static bool validPoint(const osg::Vec3f& p)
    {
        return std::isfinite(p.x())&&std::isfinite(p.y())&&std::isfinite(p.z())
            && std::abs(p.x())<3000000 && std::abs(p.y())<3000000 && std::abs(p.z())<200000;
    }
    static void outfit(const Ptr& p,Mark& m,bool field)
    {
        using Store=MWWorld::InventoryStore;
        auto& inv=p.getClass().getInventoryStore(p);
        unsigned checked=0;
        for(auto item=inv.begin();item!=inv.end() && checked++<128;++item)
        {
            if(inv.isEquipped(*item) || !item->getClass().getScript(*item).empty())continue;
            const auto slots=item->getClass().getEquipmentSlots(*item).first;
            if(slots.empty())continue;
            const int slot=slots.front();
            if(field ? slot!=Store::Slot_CarriedRight : (slot!=Store::Slot_Shirt && slot!=Store::Slot_Robe && slot!=Store::Slot_Pants))continue;
            if(item->getClass().canBeEquipped(*item,p).first!=1)continue;
            const auto old=inv.getSlot(slot);
            if(old!=inv.end() && !old->getClass().getScript(*old).empty())continue;
            auto before=old==inv.end()?std::string():std::string(old->getCellRef().getRefId().toString());
            auto after=std::string(item->getCellRef().getRefId().toString());
            if(before==after)continue;
            inv.equip(slot,item);
            auto& change=m.changedSlots.try_emplace(slot,before,after).first->second;
            change.second=after;
            std::printf("PSReal expedition equipment slot %d changed\n",slot);
            break;
        }
    }
    static void searchGround(const Ptr& actor,Mark& mark,unsigned step,osg::Vec3f& destination)
    {
        if(!step || mark.searched==step)return;
        const auto here=actor.getRefData().getPosition().asVec3();
        Ptr found;unsigned checked=0;float best=900.f*900.f;
        actor.getCell()->forEachType<ESM::Miscellaneous>([&](const Ptr& item){
            if(++checked>96)return false;
            const auto& ref=item.getCellRef();const auto& cls=item.getClass();
            if(!item.getRefData().isEnabled() || item.getRefData().isDeletedByContentFile() || ref.getCount(false)<=0
                || !ref.getOwner().empty() || !ref.getFaction().empty() || !ref.getGlobalVariable().empty()
                || item.getRefData().getLuaScripts() || !cls.getScript(item).empty()
                || (item.get<ESM::Miscellaneous>()->mBase->mRecordFlags & ESM::FLAG_Persistent))return true;
            if(!cls.isGold(item) && !cls.isKey(item) && cls.getValue(item)<10)return true;
            auto pos=item.getRefData().getPosition().asVec3();float distance=(pos-here).length2();
            if(distance<best && Gathering::capacity(actor,cls.getWeight(item)*ref.getCount()) && Gathering::clearReach(here,pos))
            {found=item;best=distance;}
            return true;
        });
        if(found.isEmpty())return;
        destination=found.getRefData().getPosition().asVec3();
        if(best>115.f*115.f)return;
        // ActionTake transfers the original world stack and handles gold denominations.
        const auto name=std::string(found.getClass().getName(found));
        MWWorld::ActionTake(found).execute(actor);
        mark.searched=step;destination=here;
        std::printf("PSReal expedition collected %s\n",name.c_str());
    }
    static void plan(const std::string& id,const std::string& token,const std::string& from,const std::string& to,
        osg::Vec3f dest,const std::string& activity,unsigned step,const std::string& mode,const std::string& label)
    {
        Ref ref;
        if(!reference(id,ref)||!validPoint(dest)||token.size()!=16||to.empty())return;
        auto model=MWBase::Environment::get().getWorldModel();
        auto pc=MWMechanics::getPlayer();
        auto p=model->getPtr(ref);
        if(p.isEmpty() && to==cellName(pc.getCell()) && !from.empty())
        {
            // One source cell can be loaded per heartbeat, only for an actual arrival.
            if(auto* c=cellFor(from))c->forEachType<ESM::NPC>([&](const Ptr& q){if(q.getCellRef().getRefNum()==ref){p=q;return false;}return true;});
        }
        if(!npc(p)||actorId(p)!=id||occupied(p)||protectedActor(p)||Journey::speaking(p))return;
        if(auto old=marks.find(ref);old!=marks.end())recoverSeat(p,old->second);
        if(marks.count(ref)&&marks.at(ref).token!=token){restore(ref);return;}
        const auto here=p.getRefData().getPosition().asVec3();
        const bool same=cellName(p.getCell())==to;
        const bool watching=Journey::inScene(p,pc);
        const auto pp=pc.getRefData().getPosition().asVec3();
        auto world=MWBase::Environment::get().getWorld();
        // Observations can be older than a player's door transition. A walking
        // command is never permission to relocate an actor who has left.
        if(!watching && ((!mode.empty() && mode!="arrival") || cellName(pc.getCell())!=to))return;
        if(!watching && activity!="delivery" && (dest-pp).length2()<500.f*500.f)return;
        if(!marks.count(ref)&&marks.size()>=512)return;

        auto& m=marks[ref];
        if(m.id.empty()){m.id=id;m.token=token;m.original=here;m.cell=cellName(p.getCell());m.lastCell=m.cell;}
        m.lastCell=cellName(p.getCell());
        if(!watching){
            Seats::release(p);
            Journey::move(p,m,cellFor(to),dest);
            return;
        }
        if(mode=="arrival")return;
        if(m.boarding!=step || (mode!="board" && mode!="ride"))m.boarding=0;
        if(m.arrived!=step)m.arrived=0;
        if(mode=="board" || mode=="ride"){
            Seats::release(p);
            Journey::passage(p,m,to,dest,step,mode,activity,label);
            return;
        }
        if(mode=="wait"){Journey::pause(p,m);return;}
        if(mode=="door" || (!same && !(p.getCell()->isExterior() && to.front()=='#'))){
            Seats::release(p);
            Journey::door(p,m,to,step);
            return;
        }
        if(!same && !(p.getCell()->isExterior() && to.front()=='#'))return;
        auto delta=dest-here;
        const float length=delta.length();
        if(length>3200.f){
            if(m.walking && m.walkStep==step && m.tripGoal==dest && (m.walk-here).length2()>200.f*200.f)
                dest=m.walk;
            else {m.tripGoal=dest;dest=here+delta*(2800.f/length);}
        }
        const bool run=activity=="trail" && (mode=="run" || mode=="run-act");
        const bool atSite=same && mode!="walk" && mode!="run" && length<3200.f;
        if(Seats::arrange(p,m,activity,step,atSite && p.getCell()==pc.getCell() &&
            (Seats::places.count(ref) || length<550.f),dest)){
            if(Seats::active(p))m.arrived=step;
            return;
        }
        const bool reached=atSite && Journey::close(here,dest,155.f,190.f);
        if(reached)m.arrived=step;
        if(reached && m.performed!=step && step)
        {
            m.performed=step;
            if(activity=="trail" || activity=="hunt" || activity=="dress")outfit(p,m,activity!="dress");
            if(activity=="herbs")
            {
                unsigned checked=0;
                p.getCell()->forEachType<ESM::Ingredient>([&](const Ptr& item){
                    if(++checked>48)return false;
                    if(!Gathering::loose(item,p.getCell()) || (item.getRefData().getPosition().asVec3()-here).length2()>95.f*95.f)return true;
                    model->registerPtr(item);
                    const auto pin=item.getCellRef().getRefNum();
                    for(const auto& entry:scouts)if(active(entry.second))
                        for(const auto& order:entry.second.goods.pins)if(order.source==pin)return true;
                    Gathering::Job harvest;harvest.id=std::string(item.getCellRef().getRefId().toString());harvest.wanted=1;
                    harvest.pins.push_back({pin,{},1});Gathering::pickup(harvest,p,here,true);return !harvest.picked;
                });
            }
            else if(activity=="social"||activity=="drink"||activity=="trade"||activity=="buy"||
                activity=="visit"||activity=="pray"||activity=="supper"||activity=="inquiry"||activity=="explore")
            {
                MWBase::Environment::get().getMechanicsManager()->playAnimationGroup(p,"idle3",0,1);
                const char* event=activity=="drink"?" stops for a drink.":activity=="buy"?" looks for provisions.":
                    activity=="trade"?" offers goods for sale.":activity=="pray"?" stops to pray.":
                    activity=="explore"?" looks around.":nullptr;
                if(event && showPassbyText() && (here-pp).length2()<750.f*750.f && world->getLOS(pc,p))
                    MWBase::Environment::get().getWindowManager()->messageBox(std::string(p.getClass().getName(p))+event);
            }
            else if(activity=="laugh"||activity=="cry"||activity=="eat"||activity=="search")
            {
                auto mm=MWBase::Environment::get().getMechanicsManager();
                if(!mm->playAnimationGroup(p,activity,0,1))mm->playAnimationGroup(p,"idle3",0,1);
                if(showPassbyText() && (here-pp).length2()<750.f*750.f && world->getLOS(pc,p))
                {
                    const char* gesture=activity=="laugh"?" laughs.":activity=="cry"?" wipes away tears.":
                        activity=="eat"?" stops for a meal.":" searches for treasure.";
                    MWBase::Environment::get().getWindowManager()->messageBox(std::string(p.getClass().getName(p))+gesture);
                }
            }
        }
        if(atSite && m.arrived==step && activity=="hunt" && Watch::town(p.getCell()).empty() && Real::Clock::now()>=m.nextHuntCheck)
        {
            m.nextHuntCheck=Real::Clock::now()+std::chrono::seconds(4);
            Scout hunt;
            scoutEncounter(p,hunt);
            if(hunt.combat){m.prey=hunt.enemy;return;}
        }
        if(atSite && (activity=="roam" || (activity=="hunt" && (m.patrolStep==step || (dest-here).length2()<300.f*300.f))))
        {
            auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
            if(m.walking && std::any_of(ai.begin(),ai.end(),[&](const auto& pkg){return ownTravel(pkg,m.walk);}))return;
            m.patrolStep=step;
            dest=waypoint(p);
        }
        if(atSite && activity=="search" && m.arrived==step)searchGround(p,m,step,dest);
        if(reached && (activity=="social" || activity=="eat" || activity=="drink" ||
            activity=="buy" || activity=="trade" || activity=="pray" || activity=="supper" ||
            activity=="rest" || activity=="sit" || activity=="visit")){
            Journey::pause(p,m);
            if(Seats::companion.isSet()){
                auto other=model->getPtr(Seats::companion);
                if(npc(other) && other.getCell()==p.getCell()){
                    auto face=other.getRefData().getPosition().asVec3()-here;
                    if(face.length2()<550.f*550.f && face.length2()>1.f){
                        auto rot=p.getRefData().getPosition().asRotationVec3();
                        rot.z()=std::atan2(face.x(),face.y());world->rotateObject(p,rot);
                    }
                }
            }
            return;
        }
        if(Journey::close(here,dest,Seats::places.count(ref)?35.f:85.f,135.f)){
            cancelWalk(p,m);return;
        }
        Journey::walk(p,m,dest,step,run);
    }
    // Each stage has its own nonce. Keep successful and declined commands across save/load.
    static std::deque<std::pair<std::string,int>> caseReceipts;
    static bool caseToken(const std::string& value)
    { return value.size()==16 && value.find_first_not_of("0123456789abcdef")==std::string::npos; }

    static Ptr caseActor(const std::string& encoded,const Ptr& pc)
    {
        auto id=unhex(encoded);Ref ref;
        if(!reference(id,ref))return {};
        auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
        if(!npc(p)||actorId(p)!=id||p.getCell()!=pc.getCell()||occupied(p)||Journey::speaking(p))return {};
        return p;
    }

    static bool closeActors(const Ptr& a,const Ptr& b,float range)
    {
        return (a.getRefData().getPosition().asVec3()-b.getRefData().getPosition().asVec3()).length2()<=range*range
            && MWBase::Environment::get().getWorld()->getLOS(a,b);
    }

    static int moveCaseGold(const Ptr& from,const Ptr& to,const Ptr& helper,int wanted,bool fine)
    {
        const auto gold=MWWorld::ContainerStore::sGoldId;
        auto& wallet=from.getClass().getContainerStore(from);
        int available=wallet.count(gold);
        if(available<=0 || (fine && available<wanted))return 0;
        int amount=std::min(available,wanted),share=helper.isEmpty()?0:amount/2;
        auto& receiver=to.getClass().getContainerStore(to);
        if(receiver.count(gold)>std::numeric_limits<int>::max()-(amount-share))return 0;
        auto* second=share?&helper.getClass().getContainerStore(helper):nullptr;
        if(second && second->count(gold)>std::numeric_limits<int>::max()-share)return 0;
        receiver.add(gold,amount-share,false);
        try { if(second)second->add(gold,share,false); }
        catch(...) { receiver.remove(gold,amount-share,false);throw; }
        wallet.remove(gold,amount,false);
        return amount;
    }

    static void caseAction(const std::string& nonce,std::istringstream& line,const Ptr& pc)
    {
        if(!caseToken(nonce) || std::any_of(caseReceipts.begin(),caseReceipts.end(),
            [&](const auto& receipt){return receipt.first==nonce;}))return;
        std::string verb,a,b,h,life;int amount;
        if(!(line>>verb>>a>>b>>h>>amount>>life) || !caseToken(life) || amount<1 || amount>500)return;
        auto actor=caseActor(a,pc),target=caseActor(b,pc);
        if(actor.isEmpty()||target.isEmpty()||actor==target||!closeActors(actor,target,320.f))return;
        auto ref=actor.getCellRef().getRefNum();
        auto mark=marks.find(ref);
        if(mark!=marks.end() && mark->second.token!=life)return;
        Ptr helper;
        if(h!="-"){
            helper=caseActor(h,pc);
            if(helper.isEmpty()||helper==actor||helper==target||!closeActors(helper,actor,380.f))return;
        }
        bool guard=guardClass(target);
        bool law=verb=="fine" || verb=="resist" || verb=="jail";
        int result=-1;
        if(verb=="notice")result=1;
        else if(!protectedActor(actor) && (helper.isEmpty()||!protectedActor(helper))
            && (law ? guard && !target.getClass().isEssential(target) && target.getClass().getScript(target).empty() : !protectedActor(target)))
        {
            if(verb=="take")result=moveCaseGold(target,actor,helper,amount,false);
            else if(verb=="fine")result=moveCaseGold(actor,target,{},amount,true);
            else if(verb=="fight"||verb=="resist"){
                auto engage=[](const Ptr& who,const Ptr& foe){
                    who.getClass().getCreatureStats(who).getAiSequence().stack(MWMechanics::AiCombat(foe),who,false);
                };
                Watch::contact(actor,target,false);
                if(!helper.isEmpty())Watch::contact(helper,target,false);
                engage(actor,target);engage(target,actor);
                if(!helper.isEmpty())engage(helper,target);
                result=1;
            }
            else if(verb=="jail"){
                std::string cell;osg::Vec3f point;
                if(!(line>>cell>>point.x()>>point.y()>>point.z())||!validPoint(point))return;
                auto dest=unhex(cell);
                if(dest.empty()||dest.front()=='#')return;
                auto* room=cellFor(dest);
                if(!room||room->isExterior()||(mark==marks.end()&&marks.size()>=512))return;
                auto& m=marks[ref];
                if(m.id.empty()){m.id=actorId(actor);m.token=life;m.original=actor.getRefData().getPosition().asVec3();m.cell=cellName(actor.getCell());}
                cancelWalk(actor,m);
                auto moved=transfer(actor,room,point);
                if(moved.isEmpty()||moved.getCell()!=room)return;
                m.lastCell=dest;result=1;
            }
            else return;
        }
        caseReceipts.emplace_back(nonce,result);
        if(caseReceipts.size()>32)caseReceipts.pop_front();
        std::printf("PSReal incident %s actor=%s other=%s result=%d\n",verb.c_str(),unhex(a).c_str(),unhex(b).c_str(),result);
    }

#include "Delivery.hpp"
    static void reply(const std::string& body)
    {
        std::istringstream input(body); std::string row;
        if(!std::getline(input,row))return;
        const bool wasOnline=online;online=row=="ON";
        if(wasOnline!=online.load())std::printf("PSReal Full Access enabled=%d\n",int(online.load()));
        releaseMarks=!online;
        if(!online){Delivery::clearTrail();Delivery::releaseAll();helloWaits.clear();greeted.clear();return;}
        // Older companions have no greeting policy row.
        popup=true; replaceHello=false; hostVoice=true;
        expires=Real::Clock::now()+std::chrono::seconds(24);
        auto pc=MWMechanics::getPlayer();
        bool sawTrail=false;
        while(std::getline(input,row))
        {
            std::istringstream line(row);std::string cmd,encoded;line>>cmd>>encoded;
            if(cmd=="Y"){try{Delivery::forage(encoded,line,pc);}catch(const std::exception&){}continue;}
            if(cmd=="T"||cmd=="H"||cmd=="B"||cmd=="F"){try{Delivery::trail(encoded,line,pc,cmd);sawTrail=Delivery::trace==encoded;}catch(const std::exception&){}continue;}
            if(cmd=="E"){try{Delivery::inventory(encoded,line,pc);}catch(const std::exception&){}continue;}
            if(cmd=="I"){try{caseAction(encoded,line,pc);}catch(const std::exception&){} continue;}
            if(cmd=="G")
            {
                int replace,voice;
                if((encoded=="0" || encoded=="1") && line>>replace>>voice)
                {popup=encoded=="1"; replaceHello=replace==1; hostVoice=voice==1;}
                if(!replaceHello){helloWaits.clear();greeted.clear();}
                continue;
            }
            if(cmd=="W")
            {
                unsigned total;
                if(encoded.size()!=16 || encoded.find_first_not_of("0123456789abcdef")!=std::string::npos || !(line>>total) || total>100000000)continue;
                unsigned previous=paySeries==encoded?paidTotal:0;
                if(total<=previous)continue;
                auto& inv=pc.getClass().getContainerStore(pc);
                int amount=static_cast<int>(total-previous);
                if(inv.count(MWWorld::ContainerStore::sGoldId)>std::numeric_limits<int>::max()-amount)continue;
                inv.add(MWWorld::ContainerStore::sGoldId,amount,false);
                paySeries=encoded;paidTotal=total;
                MWBase::Environment::get().getWindowManager()->messageBox("Your expedition share: "+std::to_string(amount)+" gold.");
                continue;
            }
            auto id=unhex(encoded);Ref ref;if(!reference(id,ref))continue;
            try {
                if(cmd=="R"){Delivery::forget(id);restore(ref);}
                else if(cmd=="Q")Missions::order(ref,id,line,pc);
                else if(cmd=="M"){
                    std::string cell;float x,y,z;
                    if(line>>cell>>x>>y>>z)Journey::aside(ref,id,unhex(cell),{x,y,z},pc);
                }
                else if(cmd=="S" || cmd=="C")
                {
                    if(Street::engaged())continue;
                    Ref partner;std::string token,speech;
                    if(cmd=="C"){
                        std::string to;
                        if(!(line>>to>>token) || !reference(unhex(to),partner) || token.size()!=16 ||
                            token.find_first_not_of("0123456789abcdef")!=std::string::npos)continue;
                    }
                    line>>speech;
                    auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
                    auto now=Real::Clock::now();
                    if(!npc(p)||actorId(p)!=id||p.getCell()!=pc.getCell()||occupied(p)||(now<lastSpeech && (token.empty() || token!=heard)) || !conversing(p,partner,pc)
                        ||(p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()>850.f*850.f
                        ||!MWBase::Environment::get().getWorld()->getLOS(pc,p))continue;
                    const auto words=unhex(speech);if(words.empty())continue;
                    auto wait=helloWaits.find(ref);
                    if(!partner.isSet() && replaceHello && wait!=helloWaits.end() && now>=wait->second.deadline)continue;
                    if(showPassbyText())
                    {
                        std::string who(p.getClass().getName(p));
                        if(partner.isSet()){
                            auto other=MWBase::Environment::get().getWorldModel()->getPtr(partner);
                            who+=" to "+std::string(other.getClass().getName(other));
                            heard=token;
                        }
                        MWBase::Environment::get().getWindowManager()->messageBox(who+": "+words);
                        if(!partner.isSet())Street::heardLine(p,words);
                        std::printf("PSReal pass-by text actor=%s conversation=%d\n",id.c_str(),int(partner.isSet()));
                        lastSpeech=now+std::chrono::seconds(5);
                        if(replaceHello)greeted[ref]=now+std::chrono::seconds(50);
                    }
                    std::string ticket;
                    if(playPassbyVoice() && !awaitingVoice && !Voice::isPlaying()
                        && line>>ticket && ticket.rfind("world.",0)==0 && ticket.size()==30
                        && ticket.find_first_not_of("0123456789abcdef",6)==std::string::npos)
                    {
                        if(Voice::state.session==Street::Session)Voice::setSession(0);
                        Street::pendingWords=words;
                        audio.start(configuration(),"/v1/audio/"+ticket,nullptr,{},Voice::Header+Voice::Rate*2*24,16);
                        speaker=ref;listener=partner;pendingConversation=token;awaitingVoice=true;
                        if(replaceHello && wait!=helloWaits.end())wait->second.deadline=now+std::chrono::seconds(17);
                    }
                }
                else if(cmd=="P")
                {
                    std::string token,from,to,activity;float x,y,z;unsigned step;
                    if(line>>token>>from>>to>>x>>y>>z>>activity>>step){std::string buddy,mode,label;int feeling=0;line>>buddy>>feeling>>mode>>label;
                        Seats::companion={};Seats::affinity=feeling;if(!buddy.empty())reference(unhex(buddy),Seats::companion);
                        plan(id,token,unhex(from),unhex(to),{x,y,z},activity,step,mode,unhex(label));}
                }
            } catch(const std::exception&) { /* Changed or missing mod cell. Retry from fresh observations. */ }
        }
        if(!sawTrail)Delivery::clearTrail();
    }
    static int charisma(const Ptr& p)
    {
        return static_cast<int>(p.getClass().getCreatureStats(p).getAttribute(ESM::RefId::stringRefId("personality")).getModified());
    }
    static Ref inventoryActor;
    static unsigned inventoryOffset=0,inventoryRotation=0;
    static uint64_t inventoryDigest=0;
    static std::string pocket(const std::vector<Ptr>& residents)
    {
        if(residents.empty())return {};
        auto selected=std::find_if(residents.begin(),residents.end(),[](const Ptr& p){return p.getCellRef().getRefNum()==inventoryActor;});
        if(!inventoryOffset || selected==residents.end()){
            selected=residents.begin()+inventoryRotation%residents.size();inventoryOffset=0;
        }
        const Ptr p=*selected;inventoryActor=p.getCellRef().getRefNum();
        auto& inv=p.getClass().getInventoryStore(p);
        unsigned index=0;uint64_t fingerprint=1469598103934665603ULL;
        std::string items;
        for(auto i=inv.begin();i!=inv.end();++i){
            const auto id=i->getCellRef().getRefId().toString();
            const int count=i->getCellRef().getCount();
            if(count<=0)continue;
            const bool worn=inv.isEquipped(*i);
            for(char ch:id)fingerprint=(fingerprint^static_cast<unsigned char>(ch))*1099511628211ULL;
            fingerprint=(fingerprint^unsigned(count))*1099511628211ULL;
            fingerprint=(fingerprint^unsigned(worn))*1099511628211ULL;
            if(index>=inventoryOffset && index-inventoryOffset<12){
                if(!items.empty())items+=",";
                items+="["+quote(std::string(id.substr(0,180)))+","+quote(std::string(i->getClass().getName(*i)).substr(0,120))+","+std::to_string(count)+","+(worn?"true":"false")+"]";
            }
            ++index;
        }
        if(inventoryOffset && fingerprint!=inventoryDigest){inventoryOffset=0;return {};}
        inventoryDigest=fingerprint;
        const unsigned offset=inventoryOffset;
        const bool done=index<=offset+12;
        inventoryOffset=done?0:offset+12;
        if(done)++inventoryRotation;
        return ",\"pocket\":{\"id\":"+quote(actorId(p))+",\"offset\":"+std::to_string(offset)+",\"revision\":"+quote(std::to_string(fingerprint))
            +",\"done\":"+(done?"true":"false")+",\"items\":["+items+"]}";
    }
    static std::string payload(const Ptr& pc,bool detail)
    {
        auto& env=MWBase::Environment::get();auto world=env.getWorld();
        std::string files="[";
        for(const auto& name:world->getContentFiles())
        {
            if(files.size()>3500)break;
            if(files.size()>1)files+=",";
            files+=quote(name.substr(0,180));
        }
        files+="]";
        if(!detail)return "{\"probe\":true,\"files\":"+files+",\"player_id\":"+quote(family)+"}";
        const auto stamp=world->getTimeStamp();
        float hour=OpenMWPS3::Clock::sunHour(stamp.getHour());
        bool shelter=hour>=23||hour<6;
        int start=23,end=6;bool storm=false;std::string visits;
        {std::lock_guard<std::mutex> lock(scheduleMutex);
         if(Real::Clock::now()-reported<std::chrono::seconds(40))
         {shelter=home;start=nightStart;end=nightEnd;storm=weatherHome;visits=errandReport(shopVisits,templeVisits,errandLines);}}
        std::string gear;
        auto& inventory=pc.getClass().getInventoryStore(pc);
        for(int slot : {MWWorld::InventoryStore::Slot_Cuirass,MWWorld::InventoryStore::Slot_Robe,MWWorld::InventoryStore::Slot_CarriedRight})
        {
            auto item=inventory.getSlot(slot);if(item!=inventory.end()){gear=std::string(item->getClass().getName(*item));break;}
        }
        const auto playerPoint=pc.getRefData().getPosition().asVec3();
        std::string out="{\"journeys\":1,\"step_aside\":1,\"expedition_pace\":1,\"player_pos\":["+std::to_string(playerPoint.x())+","+std::to_string(playerPoint.y())+","+std::to_string(playerPoint.z())+"],\"player_id\":"+quote(family)+",\"cell\":"+quote(cellName(pc.getCell()))+
            ",\"place\":"+quote(std::string(world->getCellName(pc.getCell())))+",\"minute\":"+std::to_string(stamp.getDay()*1440+int(stamp.getHour()*60))+
            ",\"hour\":"+std::to_string(hour)+",\"shelter\":"+(shelter?"true":"false")+",\"weather\":"+std::to_string(world->getCurrentWeatherScriptId())+
            ",\"night_start\":"+std::to_string(start)+",\"night_end\":"+std::to_string(end)+",\"weather_home\":"+(storm?"true":"false")+visits+
            ",\"appearance\":"+quote(gear.substr(0,100))+",\"charisma\":"+std::to_string(charisma(pc))+
            ",\"overhear\":true,\"heard\":"+quote(heard)+",\"speech_busy\":"+
                (awaitingVoice || Voice::isPlaying() || Street::engaged()?"true":"false")+
            ",\"text\":"+ (configuration().replies==ReplyMode::VoiceOnly?"false":"true") + ",\"voice\":"+(configuration().replies==ReplyMode::TextOnly?"false":"true")+",\"actors\":[";
        std::string inventoryReport,missions;
        if(detail)
        {
            auto origin=pc.getRefData().getPosition().asVec3();
            std::vector<Ptr> near;
            env.getMechanicsManager()->getActorsInRange(origin,3600.f,near);
            missions=Missions::report(near,pc);
            std::vector<Ptr> residents;
            for(const auto& p:near)if(npc(p) && p!=pc && p.getCell()==pc.getCell() && p.getRefData().isEnabled() && !p.getClass().getCreatureStats(p).isDead())residents.push_back(p);
            std::sort(residents.begin(),residents.end(),[](const Ptr& a,const Ptr& b){return a.getCellRef().getRefNum()<b.getCellRef().getRefNum();});
            inventoryReport=pocket(residents);
            auto hunting=[&](const Ptr& p){
            const auto mark=marks.find(p.getCellRef().getRefNum());
            if(mark==marks.end() || !mark->second.prey.isSet())return false;
            auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
            if(ai.getTypeId()!=AI::Combat || ai.isFleeing())return false;
            auto prey=ai.getActivePackage().getTarget();
            return Watch::alive(prey) && prey.getCellRef().getRefNum()==mark->second.prey;
        };
        near.erase(std::remove_if(near.begin(),near.end(),[&](const Ptr& p){return !npc(p)||!Journey::connectedSpace(p,pc)||(occupied(p)&&!hunting(p));}),near.end());
            std::sort(near.begin(),near.end(),[&](const Ptr& a,const Ptr& b){return (a.getRefData().getPosition().asVec3()-origin).length2()<(b.getRefData().getPosition().asVec3()-origin).length2();});
            for(size_t i=0;i<std::min<size_t>(near.size(),12);++i)
            {
                const auto& p=near[i<4?i:4+(i-4+witnessPage)%(near.size()-4)];
                env.getWorldModel()->registerPtr(p);
                const auto& rec=*p.get<ESM::NPC>()->mBase;
                auto xyz=p.getRefData().getPosition().asVec3();
                auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
                const auto mark=marks.find(p.getCellRef().getRefNum());
                const bool walking=mark!=marks.end() && mark->second.walking && ai.getTypeId()==AI::Travel &&
                    std::any_of(ai.begin(),ai.end(),[&](const auto& pkg){return ownTravel(pkg,mark->second.walk) && pkg.get()==&ai.getActivePackage();});
                if(mark!=marks.end())recoverSeat(p,mark->second);
                const char* motion=Seats::active(p)?"seated":hunting(p)?"hunting":walking?"travel":"idle";
                if(i)out+=",";
                out+="{\"id\":"+quote(actorId(p))+",\"name\":"+quote(std::string(p.getClass().getName(p)))+",\"job\":"+quote(std::string(rec.mClass.toString()))+
                    ",\"race\":"+quote(std::string(rec.mRace.toString()))+",\"sex\":"+(rec.isMale()?"\"male\"":"\"female\"")+",\"faction\":"+quote(std::string(rec.mFaction.toString()))+
                    ",\"personality\":"+std::to_string(charisma(p))+",\"guard\":"+(protectedActor(p)&&!led(p)?"true":"false")+
                    ",\"motion\":"+quote(motion)+
                    ",\"running\":"+(walking && p.getClass().getCreatureStats(p).getMovementFlag(MWMechanics::CreatureStats::Flag_Run)?"true":"false")+
                    ",\"cell\":"+quote(cellName(p.getCell()))+
                    ",\"arrived\":"+std::to_string(mark==marks.end()?0:mark->second.arrived)+
                    ",\"boarding\":"+std::to_string(mark==marks.end()?0:mark->second.boarding)+
                    ",\"speaking\":"+(Journey::speaking(p)?"true":"false")+
                    ",\"near\":"+((xyz-origin).length2()<750.f*750.f && world->getLOS(pc,p)?"true":"false")+
                    ",\"pos\":["+std::to_string(xyz.x())+","+std::to_string(xyz.y())+","+std::to_string(xyz.z())+"]}";
            }
            witnessPage+=8;
        }
        out+="],\"missions\":["+missions+"],\"incidents\":1,\"receipts\":{";
        bool firstReceipt=true;
        for(const auto& receipt:caseReceipts){
            if(!firstReceipt)out+=",";
            firstReceipt=false;out+=quote(receipt.first)+":"+std::to_string(receipt.second);
        }
        out+="},\"marks\":{";
        if(!marks.empty())
        {
            auto it=marks.begin();std::advance(it,page%marks.size());
            for(size_t i=0;i<std::min<size_t>(marks.size(),12);++i)
            {if(i)out+=",";out+=quote(it->second.id)+":"+quote(it->second.token);if(++it==marks.end())it=marks.begin();}
            page+=12;
        }
        return out+"}"+Watch::payload()+Delivery::report()+",\"files\":"+files+inventoryReport+"}";
    }
    static void clear()
    {
        Delivery::trace.clear();Delivery::traceCell.clear();for(auto& slot:Delivery::slots)slot={};Delivery::restingStock.clear();
        Seats::places.clear();Seats::nextCheck={};
        Journey::thresholds.clear();
        Journey::stepping.clear();
        Missions::members.clear();
        Street::clear();
        Watch::clear();audio.cancel();awaitingVoice=false;heard.clear();pendingConversation.clear();listener={};
        if(Voice::state.session==AmbientSession)Voice::setSession(0);
        voiceEnds={};
        exchange.cancel();pending=false;online=false;releaseMarks=false;client.clear();family.clear();marks.clear();
        helloWaits.clear();greeted.clear();replaceHello=false;popup=hostVoice=true;paySeries.clear();paidTotal=0;caseReceipts.clear();inventoryOffset=inventoryRotation=0;next={};expires={};lastSpeech={};nextRestore={};page=witnessPage=0;
        std::lock_guard<std::mutex> lock(scheduleMutex);exclusions.clear();errandLines.clear();reported={};
    }
    static void update()
    {
        const auto now=Real::Clock::now();
        if(MWBase::Environment::get().getStateManager()->getState()==MWBase::StateManager::State_Running)updateVoiceGain();
        if(online&&now>expires){online=false;releaseMarks=true;}
        const auto& cfg=configuration();
        const bool connected=cfg.enabled&&!lifecycleClient().empty();
        if(!Journey::stepping.empty() && MWBase::Environment::get().getStateManager()->getState()==MWBase::StateManager::State_Running)
            Journey::endSteps(now);
        if(cfg.enabled && MWBase::Environment::get().getStateManager()->getState()==MWBase::StateManager::State_Running
            && !MWBase::Environment::get().getWindowManager()->isGuiMode())Watch::update(now);
        if(!connected){Street::clear();}
        if(!connected && !pending && !awaitingVoice && Voice::state.session!=AmbientSession && marks.empty()){online=false;return;}
        auto& env=MWBase::Environment::get();
        if(env.getStateManager()->getState()!=MWBase::StateManager::State_Running)return;
        bool playing=!env.getWindowManager()->isGuiMode();
        if(Voice::state.session==AmbientSession)Voice::takePlaybackFailure(AmbientSession);
        if(Voice::state.session==AmbientSession && (!playing || !connected || !online || !playPassbyVoice() || !Voice::isPlaying()))Voice::setSession(0);
        static Real::Clock::time_point nextAudibility{};
        bool audible=true;
        if((awaitingVoice || Voice::state.session==AmbientSession) && playing && connected && online && now>=nextAudibility){
            nextAudibility=now+std::chrono::milliseconds(200);
            auto p=env.getWorldModel()->getPtr(speaker);auto pc=MWMechanics::getPlayer();
            const float reach=VoiceGain::target.on.load() && !awaitingVoice?VoiceGain::End:900.f;
            audible=npc(p) && !occupied(p) && p.getCell()==pc.getCell()
                && (p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()<reach*reach
                && conversing(p,listener,pc);
        }
        // With "Voice by distance" a line that has to end fades within 200 ms instead of being cut.
        if(!audible && Voice::state.session==AmbientSession)
        {
            if(!VoiceGain::target.on.load())Voice::setSession(0);
            else if(voiceEnds==Real::Clock::time_point{})voiceEnds=now+std::chrono::milliseconds(200);
        }
        if(voiceEnds!=Real::Clock::time_point{} && now>=voiceEnds)
        {
            voiceEnds={};
            if(Voice::state.session==AmbientSession)Voice::setSession(0);
        }
        if(awaitingVoice)
        {
            if(!audible || !playing || !connected || !online || !playPassbyVoice()){audio.cancel();awaitingVoice=false;}
            else
            {
                audio.poll();
                if(audio.status)
                {
                    awaitingVoice=false;
                    auto p=env.getWorldModel()->getPtr(speaker);auto pc=MWMechanics::getPlayer();
                    auto wait=helloWaits.find(speaker);
                    bool missed=!listener.isSet() && replaceHello && wait!=helloWaits.end() && now>=wait->second.deadline && !greeted.count(speaker);
                    if(!missed && audio.status==200 && audio.clientTag==client && !Voice::state.session && npc(p) && !occupied(p) && env.getWorld()->getLOS(pc,p)
                        && p.getCell()==pc.getCell() && (p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()<900.f*900.f)
                    {Voice::setSession(AmbientSession);Voice::setListening(false);voiceEnds={};
                     if(Voice::playReply(AmbientSession,audio.take()))
                     {
                         lastSpeech=now+std::chrono::seconds(5);
                         if(listener.isSet())heard=pendingConversation;
                         else Street::heardLine(p,Street::pendingWords);
                         std::printf("PSReal pass-by voice actor=%s conversation=%d\n",actorId(p).c_str(),int(listener.isSet()));
                         if(replaceHello)greeted[speaker]=now+std::chrono::seconds(50);
                     }}
                }
            }
        }
        Street::tick(playing,connected);
        if(!playing)return;
        if(!Delivery::trace.empty() && (!playing || !online || Delivery::traceCell!=cellName(MWMechanics::getPlayer().getCell())))Delivery::clearTrail();
        Seats::maintain(connected && online.load() && !releaseMarks);
        if(!connected||(!client.empty() && client!=lifecycleClient())){online=false;releaseMarks=true;pending=false;exchange.cancel();client.clear();}
        if(pending)
        {
            exchange.poll();if(exchange.status==0)return;
            pending=false;
            if(exchange.status==200 && exchange.clientTag==client)
            {auto bytes=exchange.take();reply(std::string(bytes.begin(),bytes.end()));}
            else {online=false;releaseMarks=true;}
            next=now+std::chrono::milliseconds(online?1500:12000);
        }
        if(releaseMarks&&!marks.empty() && now>=nextRestore)
        {
            nextRestore=now+std::chrono::milliseconds(750);
            auto it=marks.begin();std::advance(it,page++%marks.size());
            try{restore(it->first);}catch(const std::exception&){}
        }
        if(!online){helloWaits.clear();greeted.clear();}
        if(now<next)return;
        for(auto i=helloWaits.begin();i!=helloWaits.end();)if(i->second.until<=now)i=helloWaits.erase(i);else ++i;
        for(auto i=greeted.begin();i!=greeted.end();)if(i->second<now)i=greeted.erase(i);else ++i;
        if(!connected){next=now+std::chrono::seconds(1);return;}
        client=lifecycleClient();family=lifecycleFamily();if(family.empty())return;
        const auto body=payload(MWMechanics::getPlayer(),online);
        exchange.start(cfg,"/v1/world","application/json",Bytes(body.begin(),body.end()),12000,5);
        pending=true;
    }
    static void save(ESM::ESMWriter& w)
    {
        for(const auto& [ref,m]:marks)
        {
            w.startRecord("PSFA");w.writeHNT("RIDX",ref.mIndex);w.writeHNT("RCFI",ref.mContentFile);
            w.writeHNString("NPCI",m.id);w.writeHNString("CELL",m.cell);w.writeHNString("TOKN",m.token);
            w.writeHNString("LAST",m.lastCell);
            const float origin[]={m.original.x(),m.original.y(),m.original.z()},walk[]={m.walk.x(),m.walk.y(),m.walk.z()};
            w.writeHNT("ORIG",origin);w.writeHNT("WALK",walk);
            w.writeHNT("FLAG",uint32_t(m.walking));w.writeHNT("STEP",m.performed);w.writeHNT("LOOT",m.searched);
            const auto place=Seats::places.find(ref);
            if(m.recoverSeat || (place!=Seats::places.end() && place->second.seated))
            {
                auto point=m.recoverSeat?m.seatExit:place->second.standing;
                float exitPos[]={point.x(),point.y(),point.z()};w.writeHNT("SEXT",exitPos);
            }
            for(const auto& [slot,ids]:m.changedSlots){
                w.writeHNT("ESLT",slot);w.writeHNString("EOLD",ids.first);w.writeHNString("ENEW",ids.second);
            }
            w.endRecord("PSFA");
        }
        if(!caseReceipts.empty() || Delivery::saved()){
            w.startRecord("PSIC");
            for(const auto& item:caseReceipts){w.writeHNString("NONC",item.first);w.writeHNT("CRES",item.second);}
            Delivery::write(w);w.endRecord("PSIC");
        }
        if(!paySeries.empty()){w.startRecord("PSFP");w.writeHNString("SERS",paySeries);w.writeHNT("PAID",paidTotal);w.endRecord("PSFP");}
    }
}
namespace OpenMWPS3::Real
{
    MissionSteering missionSteering(const MWWorld::Ptr& actor,const MWMechanics::AiPackage* package)
    {
        if(!Autonomy::online || Autonomy::Missions::members.empty())return {};
        const auto it=Autonomy::Missions::members.find(actor.getCellRef().getRefNum());
        if(it==Autonomy::Missions::members.end())return {};
        const auto& m=it->second;
        if(m.expires<=Clock::now() || m.package.lock().get()!=package || !actor.isInCell()
            || (!actor.getCell()->isExterior() && m.cell!=Autonomy::cellName(actor.getCell()))
            || (actor.getCell()->isExterior() && (m.cell.empty()||m.cell.front()!='#')))return {};
        auto steer=m.steering;
        if(steer.steer && Autonomy::Journey::close(actor.getRefData().getPosition().asVec3(),steer.point,85,135))
            steer.wait=true;
        return steer;
    }
    bool canStartLocalCombat(const MWWorld::Ptr& a,const MWWorld::Ptr& b)
    {
        if(!configuration().enabled)return true;
        return Autonomy::Watch::perceives(a,b,false);
    }
    bool pauseBlindPursuit(const MWWorld::Ptr& a){return Autonomy::Watch::blind(a);}
    void recognizeDefense(const MWWorld::Ptr& defender,const MWWorld::Ptr& attacker){Autonomy::Watch::defense(defender,attacker);}
    void observeAssault(const MWWorld::Ptr& a,const MWWorld::Ptr& b,bool hit){Autonomy::Watch::contact(a,b,hit);}
    bool peacefulVisitor(const MWWorld::Ptr& p)
    {
        return Autonomy::Watch::visitor(p) && p.getClass().getCreatureStats(p).getMagicEffects()
            .getOrDefault(ESM::MagicEffect::FrenzyHumanoid).getMagnitude()<=0;
    }
    bool fullAccessSchedule(bool home,std::string_view excluded)
    {
        using namespace Autonomy;
        const bool enabled=online.load();
        std::lock_guard<std::mutex> lock(scheduleMutex); Autonomy::home=home;reported=Real::Clock::now();
        if(!excluded.empty())
        {
            auto bar=excluded.find('|');
            if(bar!=std::string_view::npos && bar<18)
            {
                int s,e,w,shop,temple;
                const int read=std::sscanf(std::string(excluded.substr(0,bar)).c_str(),"%d,%d,%d,%d,%d",&s,&e,&w,&shop,&temple);
                if(read>=3){nightStart=std::clamp(s,0,24);nightEnd=std::clamp(e,0,24);weatherHome=w==1;}
                if(read==5){shopVisits=std::clamp(shop,0,2);templeVisits=std::clamp(temple,0,2);}
                const auto list=excluded.substr(bar,65536);
                const auto visits=list.find('\n');
                // The rule alone comes just before the full list: keep the last list until then.
                if(!enabled || list.size()>1)exclusions=enabled?std::string(list.substr(0,visits)):std::string();
                if(!enabled)errandLines.clear();
                else if(visits!=std::string_view::npos)errandLines=std::string(list.substr(visits));
            }
        }
        return enabled;
    }
    bool fullAccessHello(const MWWorld::Ptr& actor)
    {
        using namespace Autonomy;
        return online.load() && replaceHello && (showPassbyText() || playPassbyVoice())
            && greeted.count(actor.getCellRef().getRefNum());
    }
    bool holdResidentSeat(const MWWorld::Ptr& actor)
    {
        using namespace Autonomy;
        if(Seats::active(actor))return true;
        if(!online.load() || marks.empty() || actor.isEmpty())return false;
        auto it=marks.find(actor.getCellRef().getRefNum());
        return it!=marks.end() && it->second.pauseUntil>Real::Clock::now() && !occupied(actor);
    }
    bool holdPassbySpeaker(const MWWorld::Ptr& actor)
    {
        using namespace Autonomy;
        if(!actor.isEmpty() && replyHeld(actor) && online.load() && npc(actor) && !occupied(actor))return true;
        if((!awaitingVoice && (Voice::state.session!=AmbientSession || !Voice::isPlaying()))
            || actor.getCellRef().getRefNum()!=speaker
            || !online.load() || !configuration().enabled || !npc(actor) || occupied(actor))return false;
        auto pc=MWMechanics::getPlayer();
        return actor.getCell()==pc.getCell() &&
            (actor.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()<900.f*900.f;
    }
    bool waitForPassby(const MWWorld::Ptr& actor)
    {
        using namespace Autonomy;
        if(!online.load() || !replaceHello || (!showPassbyText() && !playPassbyVoice()) || !npc(actor) || occupied(actor) || fullAccessHello(actor))return false;
        auto now=Real::Clock::now();
        auto ref=actor.getCellRef().getRefNum();
        if(!ref.isSet())return false;
        auto wait=helloWaits.find(ref);
        if(wait==helloWaits.end())
        {
            if(helloWaits.size()>=16)return false;
            wait=helloWaits.emplace(ref,HelloWait{now+std::chrono::seconds(8),now+std::chrono::seconds(50)}).first;
        }
        return now<wait->second.deadline || (awaitingVoice && speaker==ref);
    }
    void readFullAccess(ESM::ESMReader& r)
    {
        using namespace Autonomy;
        Ref ref; Mark m;uint32_t f;
        r.getHNT(ref.mIndex,"RIDX");r.getHNT(ref.mContentFile,"RCFI");
        m.id=r.getHNString("NPCI");m.cell=r.getHNString("CELL");m.token=r.getHNString("TOKN");
        m.lastCell=r.getHNString("LAST");
        r.getHNT("ORIG",m.original.x(),m.original.y(),m.original.z());r.getHNT("WALK",m.walk.x(),m.walk.y(),m.walk.z());r.getHNT(f,"FLAG");m.walking=f==1;
        r.getHNT(m.performed,"STEP");
        r.getHNOT(m.searched,"LOOT");
        int slot;
        if(r.isNextSub("SEXT")){r.getHT(m.seatExit.x(),m.seatExit.y(),m.seatExit.z());m.recoverSeat=validPoint(m.seatExit);}
        while(r.getHNOT("ESLT",slot)){
            auto old=r.getHNString("EOLD");auto current=r.getHNString("ENEW");
            if(slot>=0 && slot<MWWorld::InventoryStore::Slots && old.size()<256 && current.size()<256)
                m.changedSlots[slot]={std::move(old),std::move(current)};
        }
        if(marks.size()<512&&validPoint(m.original)&&validPoint(m.walk)&&m.token.size()==16&&r.applyContentFileMapping(ref))
        {auto at=m.id.rfind('@');if(at==std::string::npos)return;m.id=m.id.substr(0,at)+"@"+std::to_string(ref.mContentFile)+"."+std::to_string(ref.mIndex);marks.emplace(ref,std::move(m));}
    }
    void readCaseReceipts(ESM::ESMReader& r)
    {
        while(r.isNextSub("NONC")){
            auto key=r.getHString();int result;r.getHNT(result,"CRES");
            if(Autonomy::caseToken(key) && result>=-1 && result<=500 && Autonomy::caseReceipts.size()<32)
                Autonomy::caseReceipts.emplace_back(std::move(key),result);
        }
        Autonomy::Delivery::read(r);
    }
    void readExpeditionPay(ESM::ESMReader& r)
    {
        auto key=r.getHNString("SERS");unsigned n;r.getHNT(n,"PAID");
        if(key.size()==16 && n<=100000000){Autonomy::paySeries=std::move(key);Autonomy::paidTotal=n;}
    }
}
