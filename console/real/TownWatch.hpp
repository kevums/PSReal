// Included inside Real::Autonomy, beside the resident movement marks.
namespace Watch
{
    using Time=Real::Clock::time_point;
    using Seconds=std::chrono::seconds;
    struct Threat { Ref attacker,victim; Time seen; bool hit; std::vector<Ref> responders,defenders; };
    struct Sighting { std::string town; Time seen; bool watched=false; Ref localGuard{},localResident{}; Time observed{}; bool incoming=false; };
    struct Statement { std::string key,witness,person,name,town,action,other; };
    struct Pursuit {Time check{},lastSeen{}; bool visible=false; Ref target{};};
    struct Report {Ref guard,attacker,victim; osg::Vec3f point; Time until;};
    static std::deque<Report> reports;
    static std::map<Ref,Pursuit> pursuits;
    static std::deque<Threat> threats;
    struct Arrival {Ref actor;std::string place;unsigned checks;};
    static std::deque<Arrival> arrivals;
    static std::set<std::string> civicPlaces;
    static std::map<Ref,Sighting> sightings;
    static std::deque<Statement> journal;
    static Time nextScan{},nextCall{};
    static unsigned rotation=0,sequence=0;
    static bool dispatching=false;
    static const auto session=Real::Clock::now().time_since_epoch().count();
    static bool alive(const Ptr& p)
    {
        return !p.isEmpty() && p.isInCell() && p.getClass().isActor() && p.getRefData().isEnabled()
            && p.getCellRef().getCount()>0 && !p.getClass().getCreatureStats(p).isDead();
    }
    static std::string id(const Ptr& p)
    {
        if(p==MWMechanics::getPlayer())return "player";
        if(p.getType()==ESM::REC_NPC_)return actorId(p);
        auto ref=p.getCellRef().getRefNum();
        return std::string(p.getCellRef().getRefId().toString())+"@"+std::to_string(ref.mContentFile)+"."+std::to_string(ref.mIndex);
    }
    static bool nameIsCivic(std::string_view base,std::string_view label)
    {
        if(base.empty())return false;
        if(civicPlaces.count(std::string(base)))return true;
        if(label.find(", Guild of ")!=label.npos || label.find(", Council Hall")!=label.npos || label.find(", Town Hall")!=label.npos){
            if(civicPlaces.size()<96)civicPlaces.insert(std::string(base));
            return true;
        }
        return false;
    }
    static std::string town(const MWWorld::CellStore* store)
    {
        if(!store)return {};
        auto label=store->getCell()->getNameId();
        auto base=label.substr(0,label.find(','));
        static constexpr std::string_view towns[]={"Ald-ruhn","Balmora","Sadrith Mora","Vivec","Ebonheart","Caldera","Seyda Neen","Pelagiad",
            "Suran","Gnisis","Maar Gan","Molag Mar","Ald Velothi","Khuul","Dagon Fel","Hla Oad","Gnaar Mok","Tel Aruhn","Tel Branora",
            "Tel Mora","Tel Vos","Vos","Tel Fyr","Ghostgate","Mournhold","Fort Frostmoth","Raven Rock","Skaal Village","Thirsk",
            "Urshilaku Camp","Zainab Camp","Ahemmusa Camp","Erabenimsun Camp"};
        for(auto name:towns)if(base==name)return std::string(name);
        if(nameIsCivic(base,label))return std::string(base);
        return {};
    }
    static bool sharedSpace(const Ptr& a,const Ptr& b)
    {
        return a.getCell()==b.getCell() || (a.getCell()->isExterior() && b.getCell()->isExterior()
            && a.getCell()->getCell()->getWorldSpace()==b.getCell()->getCell()->getWorldSpace());
    }
    static float distance2(const Ptr& a,const Ptr& b)
    { return (a.getRefData().getPosition().asVec3()-b.getRefData().getPosition().asVec3()).length2(); }
    static void event(const Ptr& witness,const Ptr& person,const std::string& place,const char* action,const Ptr& other={})
    {
        auto key=std::to_string(session)+"."+std::to_string(++sequence);
        auto subject=id(person);
        auto second=other.isEmpty()?std::string():std::string(other.getClass().getName(other));
        auto observer=witness.isEmpty()?std::string():id(witness);
        std::printf("PSReal watch %s observer=%s subject=%s other=%s town=%s\n",action,observer.c_str(),subject.c_str(),second.c_str(),place.c_str());
        // The retail console has no TTY capture. Bound the local journal including its one backup.
        constexpr auto path="/dev_hdd0/tmp/openmw-psreal-watch.log";
        if(auto* file=std::fopen(path,"ab")){
            std::fseek(file,0,SEEK_END);
            if(std::ftell(file)>96*1024){
                std::fclose(file);std::remove("/dev_hdd0/tmp/openmw-psreal-watch.previous.log");
                std::rename(path,"/dev_hdd0/tmp/openmw-psreal-watch.previous.log");file=std::fopen(path,"ab");
            }
            if(file){std::fprintf(file,"%lld %s %s observer=%s subject=%s other=%s town=%s\n",
                static_cast<long long>(std::time(nullptr)),key.c_str(),action,observer.c_str(),subject.c_str(),
                other.isEmpty()?"":id(other).c_str(),place.c_str());std::fclose(file);}
        }
        if(!observer.empty()){
            journal.push_back({key,observer,subject,std::string(person.getClass().getName(person)),place,action,second});
            if(journal.size()>12)journal.pop_front();
        }
    }
    static bool visitor(const Ptr& p)
    {
        if(p.isEmpty() || !p.isInCell() || p.getType()!=ESM::REC_NPC_)return false;
        auto m=marks.find(p.getCellRef().getRefNum());
        if(m!=marks.end() && m->second.cell!=cellName(p.getCell()))return true;
        auto s=sightings.find(p.getCellRef().getRefNum());
        return s!=sightings.end() && s->second.incoming && !s->second.town.empty() && s->second.town==town(p.getCell());
    }
    static void defense(const Ptr& defender,const Ptr& aggressor)
    {
        if(!configuration().enabled || !alive(defender)||!alive(aggressor))return;
        auto ref=defender.getCellRef().getRefNum();
        for(auto& t:threats)if(t.attacker==aggressor.getCellRef().getRefNum()
            && t.defenders.size()<12 && std::find(t.defenders.begin(),t.defenders.end(),ref)==t.defenders.end())t.defenders.push_back(ref);
    }
    static void contact(const Ptr& a,const Ptr& b,bool hit)
    {
        if(dispatching || !configuration().enabled || !alive(a)||!alive(b)||a==b)return;
        auto now=Real::Clock::now();auto x=a.getCellRef().getRefNum(),y=b.getCellRef().getRefNum();
        for(auto& t:threats){
            if(now-t.seen>Seconds(18))continue;
            if(t.attacker==x && t.victim==y){if(hit)t.hit=true;t.seen=now;return;}
            // A defender or a guard answering this assault cannot become its perpetrator.
            if(t.attacker==y && (t.victim==x || std::find(t.responders.begin(),t.responders.end(),x)!=t.responders.end()
                || std::find(t.defenders.begin(),t.defenders.end(),x)!=t.defenders.end()))return;
            if(t.attacker==y && npc(a) && guardClass(a)){
                auto protectedActor=MWBase::Environment::get().getWorldModel()->getPtr(t.victim);
                if(alive(protectedActor) && b.getClass().getCreatureStats(b).getAiSequence().isInCombat(protectedActor))return;
            }
        }
        const auto& attackerStats=a.getClass().getCreatureStats(a);
        if(!hit && (attackerStats.getAiSequence().isFleeing() ||
            attackerStats.getAiSetting(MWMechanics::AiSetting::Flee).getModified()>=100))return;
        if(b.getClass().getCreatureStats(b).getAiSequence().isInCombat(a) &&
            !b.getClass().getCreatureStats(b).getAiSequence().isFleeing())return;
        if(hit && a!=MWMechanics::getPlayer() && !a.getClass().getCreatureStats(a).getAiSequence().isInCombat(b))return;
        if(threats.size()>=32)threats.pop_front();
        threats.push_back({x,y,now,hit,{},{}});
        event({},a,town(a.getCell()),hit?"strike":"engage",b);
    }
    static bool sees(const Ptr& witness,const Ptr& actor,float range)
    {
        return sharedSpace(witness,actor) && distance2(witness,actor)<range*range
            && MWBase::Environment::get().getWorld()->getLOS(witness,actor);
    }
    static bool perceives(const Ptr& a,const Ptr& target,bool tracking)
    {
        if(!alive(a)||!alive(target)||!sharedSpace(a,target))return false;
        float range=a.getCell()->isExterior()?1000.f:650.f;
        if(tracking)range*=1.4f;
        if(distance2(a,target)>range*range || MWMechanics::isTargetMagicallyHidden(target))return false;
        auto& env=MWBase::Environment::get();
        return env.getWorld()->getLOS(a,target) && env.getMechanicsManager()->awarenessCheck(target,a);
    }
    static bool blind(const Ptr& a)
    {
        if(!configuration().enabled)return false;
        auto& stats=a.getClass().getCreatureStats(a);
        auto& ai=stats.getAiSequence();
        // OpenMW runs flight and pursuit inside the same AiCombat package.
        // A fleeing actor must keep its escape path even after it breaks sight of the threat.
        if(ai.getTypeId()!=AI::Combat || ai.isFleeing())return false;
        auto target=ai.getActivePackage().getTarget();
        if(!alive(target))return false;
        auto ref=a.getCellRef().getRefNum();
        const auto now=Real::Clock::now();
        auto& track=pursuits[ref];
        if(track.target!=target.getCellRef().getRefNum()){track={};track.target=target.getCellRef().getRefNum();}
        if(now>=track.check || !sharedSpace(a,target)){
            // A saved combat package must reacquire contact, too.
            track.visible=perceives(a,target,track.lastSeen!=Time{} && now-track.lastSeen<Seconds(2));
            track.check=now+std::chrono::milliseconds(200);
            if(track.visible){
                // A script may stack a combat package directly, before the first hit reaches mechanics.
                if(track.lastSeen==Time{})contact(a,target,false);
                track.lastSeen=now;
            }
        }
        if(track.visible)return false;
        // During a brief obstruction, hold position. Never send the target's hidden position to pathTo.
        stats.setAttackingOrSpell(false);
        auto& movement=a.getClass().getMovementSettings(a);
        movement.mPosition[0]=movement.mPosition[1]=movement.mPosition[2]=0;
        if(track.lastSeen==Time{} || now-track.lastSeen>=Seconds(2) || !sharedSpace(a,target)){
            ai.erasePackageIf([&](const auto& pkg){return pkg->getTypeId()==AI::Combat && pkg->getTarget()==target;});
            event({},a,town(a.getCell()),"lost_contact",target);
            pursuits.erase(ref);
        }
        return true;
    }
    static bool available(const Ptr& p)
    {
        return npc(p) && alive(p) && !occupied(p) && !holdPassbySpeaker(p);
    }
    static std::pair<Ptr,Ptr> observers(const Ptr& actor,const std::string& place,const std::vector<Ptr>& near)
    {
        Ptr officer,resident;
        if(place.empty())return {};

        for(const auto& p:near){
            if(p==actor || !npc(p) || !alive(p) || p.getClass().getCreatureStats(p).getKnockedDown()
                || p.getClass().getCreatureStats(p).getAiSequence().isInCombat() || !sharedSpace(p,actor)
                || town(p.getCell())!=place)continue;
            auto& pick=guardClass(p)?officer:resident;
            if(!pick.isEmpty() && distance2(p,actor)>=distance2(pick,actor))continue;
            if(sees(p,actor,950))pick=p;
        }
        return {officer,resident};
    }
    static bool notice(const Ptr& actor,const std::string& place,const char* action,const std::vector<Ptr>& near,bool turn)
    {
        const auto pair=observers(actor,place,near);
        for(const auto& p:{pair.first,pair.second})if(!p.isEmpty()){
            event(p,actor,place,action);
            if(turn && available(p)){
                auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
                auto v=actor.getRefData().getPosition().asVec3();
                if(!ai.hasPackage(AI::Face))ai.stack(MWMechanics::AiFace(v.x(),v.y()),p,false);
            }
        }
        return !pair.first.isEmpty() || !pair.second.isEmpty();
    }
    static void cross(const Ptr& actor,const std::string& before,const std::string& after)
    {
        if(before==after || !configuration().enabled)return;
        std::vector<Ptr> near;
        MWBase::Environment::get().getMechanicsManager()->getActorsInRange(actor.getRefData().getPosition().asVec3(),1000,near);
        // For exterior borders, observers on either side can see the crossing.
        const auto previous=sightings.find(actor.getCellRef().getRefNum());
        bool recalled=false;
        if(!before.empty() && previous!=sightings.end() && previous->second.town==before && (actor==MWMechanics::getPlayer() || Real::Clock::now()-previous->second.observed<Seconds(4))){
            for(auto ref:{previous->second.localGuard,previous->second.localResident})if(ref.isSet()){
                auto witness=MWBase::Environment::get().getWorldModel()->getPtr(ref);
                if(npc(witness) && alive(witness) && town(witness.getCell())==before){
                    event(witness,actor,before,"departed");recalled=true;
                }
            }
        }
        if(!recalled)notice(actor,before,"departed",near,false);
        if(!after.empty()){
            event({},actor,after,"crossed_into");
            if(!notice(actor,after,"arrived",near,false)){
                if(arrivals.size()>=24)arrivals.pop_front();
                arrivals.push_back({actor.getCellRef().getRefNum(),after,0});
            }
        }
        auto& sight=sightings[actor.getCellRef().getRefNum()];
        sight={after,Real::Clock::now(),false};sight.incoming=!after.empty();
    }
    static void respond(Threat& t,const std::vector<Ptr>& near,Time now)
    {
        auto& env=MWBase::Environment::get();
        auto a=env.getWorldModel()->getPtr(t.attacker),v=env.getWorldModel()->getPtr(t.victim);
        auto pc=MWMechanics::getPlayer();
        if(a==pc && alive(v) && v.getClass().getCreatureStats(v).getAiSequence().isInCombat(pc)){t.seen=now;return;}
        if(!alive(a)||!alive(v)||a==pc||!sharedSpace(a,v)||!sharedSpace(a,pc)||distance2(a,pc)>3900.f*3900.f)return;
        auto& aggressorAI=a.getClass().getCreatureStats(a).getAiSequence();
        if(!aggressorAI.isInCombat(v) || aggressorAI.isFleeing())return;
        t.seen=now;
        if(v==pc && guardRobbed(a))return; // a robbed bodyguard settles it with the thief, not with the town
        // Vanilla owns player crime and arrests. An officer enforcing a charge is not a new suspect.
        if(npc(a)&&guardClass(a) && v==pc && pc.getClass().getNpcStats(pc).getBounty()>0)return;
        for(const auto& assault:threats)if(assault.attacker==t.victim && (assault.victim==t.attacker ||
            std::find(assault.responders.begin(),assault.responders.end(),t.attacker)!=assault.responders.end()))return;
        if(t.responders.size()>=3)return;
        Ptr witness,officer;
        for(const auto& p:near){
            if(p==a || !npc(p) || !alive(p) || !sharedSpace(a,p))continue;
            if(guardClass(p)){
                auto& stats=p.getClass().getCreatureStats(p);
                if(stats.getKnockedDown() || stats.getAiSequence().isInPursuit() || stats.getAiSequence().isFleeing() || Hire::active(p)
                    || (stats.getAiSequence().isInCombat() && !stats.getAiSequence().isInCombat(a)))continue;
                if(std::find(t.responders.begin(),t.responders.end(),p.getCellRef().getRefNum())!=t.responders.end())continue;
                if(sees(p,a,1350) && (p==v || sees(p,v,1500)) && (officer.isEmpty()||distance2(p,a)<distance2(officer,a)))officer=p;
            }else if((p==v || sees(p,v,1000)) && sees(p,a,1000) && (witness.isEmpty()||distance2(p,a)<distance2(witness,a)))witness=p;
        }
        Ptr caller;
        for(auto r:t.responders){auto p=env.getWorldModel()->getPtr(r);if(alive(p)&&sharedSpace(p,a)){caller=p;break;}}
        if(caller.isEmpty())caller=!officer.isEmpty()?officer:witness;
        if(caller.isEmpty())return;
        if(officer.isEmpty()){
            // A local witness or first responder can call guards who lack a direct view of the attacker.
            for(const auto& p:near){
                if(!npc(p)||!guardClass(p)||!available(p)||!sharedSpace(p,caller)||distance2(p,caller)>1450.f*1450.f)continue;
                if(std::find(t.responders.begin(),t.responders.end(),p.getCellRef().getRefNum())!=t.responders.end())continue;
                if(officer.isEmpty()||distance2(caller,p)<distance2(caller,officer))officer=p;
            }
        }
        if(officer.isEmpty())return;
        const bool first=t.responders.empty();auto place=town(caller.getCell());
        t.responders.push_back(officer.getCellRef().getRefNum());
        if(first){
            event(caller,a,place,"raised_alarm",v);
            if(now>=nextCall && sharedSpace(pc,caller) && distance2(pc,caller)<1200.f*1200.f){
                env.getWindowManager()->messageBox(std::string(caller.getClass().getName(caller))+" calls for help against "+std::string(a.getClass().getName(a))+"!");
                nextCall=now+Seconds(10);
            }
        }
        bool identified=perceives(officer,a,false);
        event(officer,a,place,first?(identified?"intervened":"investigated"):"answered_backup",v);
        auto& ai=officer.getClass().getCreatureStats(officer).getAiSequence();
        if(ai.isInCombat(a))return;
        if(!identified){
            const auto point=caller.getRefData().getPosition().asVec3();
            // A report conveys a fixed last-known location, never the suspect's future position.
            if(reports.size()<12 && !ai.hasPackage(AI::Travel)){
                ai.stack(MWMechanics::AiTravel(point.x(),point.y(),point.z(),false),officer,false);
                reports.push_back({officer.getCellRef().getRefNum(),t.attacker,t.victim,point,now+Seconds(8)});
            }
            return;
        }
        dispatching=true;
        try{env.getMechanicsManager()->startCombat(officer,a,nullptr);}catch(...){dispatching=false;throw;}
        dispatching=false;
    }
    static void investigate(Time now)
    {
        auto& env=MWBase::Environment::get();
        for(auto it=reports.begin();it!=reports.end();){
            auto g=env.getWorldModel()->getPtr(it->guard),a=env.getWorldModel()->getPtr(it->attacker),v=env.getWorldModel()->getPtr(it->victim);
            bool active=alive(g)&&alive(a)&&alive(v)&&!g.getClass().getCreatureStats(g).getAiSequence().isFleeing() &&
                a.getClass().getCreatureStats(a).getAiSequence().isInCombat(v) && !a.getClass().getCreatureStats(a).getAiSequence().isFleeing();
            bool identified=active && perceives(g,a,false) && sees(g,v,1500);
            if(active && !identified && now<it->until){++it;continue;}
            if(alive(g)){
                auto& ai=g.getClass().getCreatureStats(g).getAiSequence();
                ai.erasePackageIf([&](const auto& pkg){return ownTravel(pkg,it->point);});
                if(identified && !ai.isInCombat()){
                    dispatching=true;
                    try{env.getMechanicsManager()->startCombat(g,a,nullptr);}catch(...){dispatching=false;throw;}
                    dispatching=false;event(g,a,town(g.getCell()),"intervened",v);
                }
            }
            it=reports.erase(it);
        }
    }
    static void update(Time now)
    {
        if(now<nextScan)return;
        nextScan=now+std::chrono::milliseconds(650);
        auto pc=MWMechanics::getPlayer();if(!alive(pc))return;
        std::vector<Ptr> near;
        MWBase::Environment::get().getMechanicsManager()->getActorsInRange(pc.getRefData().getPosition().asVec3(),3900,near);
        // Discover named modded settlements with a public transport stop. Their rooms share the town prefix.
        for(const auto& p:near)if(npc(p) && p.getCell()->isExterior() && !p.get<ESM::NPC>()->mBase->mTransport.mList.empty()){
            auto label=p.getCell()->getCell()->getNameId();
            if(!label.empty()&&civicPlaces.size()<96)civicPlaces.insert(std::string(label.substr(0,label.find(','))));
        }
        for(auto it=arrivals.begin();it!=arrivals.end();){
            auto p=MWBase::Environment::get().getWorldModel()->getPtr(it->actor);
            if(!alive(p)||town(p.getCell())!=it->place||++it->checks>5||notice(p,it->place,"arrived",near,false))it=arrivals.erase(it);
            else ++it;
        }
        investigate(now);
        for(auto it=threats.begin();it!=threats.end();){
            if(now-it->seen>Seconds(18)){it=threats.erase(it);continue;}
            respond(*it,near,now);++it;
        }
        for(size_t i=0;i<=std::min<size_t>(near.size(),24);++i){
            const auto& p=i==0?pc:near[(rotation+i-1)%near.size()];
            if(i && p==pc)continue;
            if(!alive(p)||p.getType()!=ESM::REC_NPC_||!sharedSpace(p,pc))continue;
            auto r=p.getCellRef().getRefNum();auto place=town(p.getCell());
            auto it=sightings.find(r);bool recent=it!=sightings.end() && (p==pc || now-it->second.seen<Seconds(8));
            if(recent && place!=it->second.town)cross(p,it->second.town,place);
            auto& sight=sightings[r];
            if(!recent)sight.watched=false;
            sight.town=place;sight.seen=now;
            if(!place.empty() && (p==pc || (i<4 && !guardClass(p)))){
                const auto pair=observers(p,place,near);sight.observed=now;
                sight.localGuard=pair.first.isEmpty()?Ref{}:pair.first.getCellRef().getRefNum();
                sight.localResident=pair.second.isEmpty()?Ref{}:pair.second.getCellRef().getRefNum();
            } else if(!recent){sight.localGuard={};sight.localResident={};}
            if(!place.empty() && !sight.watched && (p==pc || !guardClass(p)) &&
                (p.getClass().getCreatureStats(p).getDrawState()!=MWMechanics::DrawState::Nothing ||
                 p.getClass().getCreatureStats(p).getAiSetting(MWMechanics::AiSetting::Fight).getModified()>=70)){
                sight.watched=notice(p,place,"watched",near,true);
            }
        }
        rotation+=24;
        for(auto it=pursuits.begin();it!=pursuits.end();){
            if(now-it->second.check>Seconds(6))it=pursuits.erase(it);else ++it;
        }
        for(auto it=sightings.begin();it!=sightings.end();){
            if(now-it->second.seen>Seconds(16))it=sightings.erase(it);else ++it;
        }
    }
    static std::string payload()
    {
        std::string result=",\"watch\":[";bool first=true;
        for(const auto& e:journal){
            if(!first)result+=",";first=false;
            result+="["+quote(e.key)+","+quote(e.witness)+","+quote(e.person)+","+quote(e.name)+","+quote(e.town)+","+quote(e.action)+","+quote(e.other)+"]";
        }
        return result+"]";
    }
    static void clear(){civicPlaces.clear();arrivals.clear();reports.clear();pursuits.clear();sightings.clear();threats.clear();journal.clear();nextScan={};nextCall={};rotation=0;}
}
