// Included in Real::Autonomy. Scripted packages remain owned by the game.
namespace Missions
{
    struct Participant
    {
        std::weak_ptr<MWMechanics::AiPackage> package;
        MissionSteering steering;
        Real::Clock::time_point seen{},expires{};
        unsigned serial=0;
        bool escort=false, outdoorGoal=false;
        osg::Vec3f goal;
        Mark boarding;
        std::string cell;
    };
    static std::map<Ref,Participant> members;
    static unsigned serial=0;
    static bool eligible(const Ptr& p,const Ptr& pc)
    {
        if(!npc(p)||p==pc||!p.isInCell()||!p.getRefData().isEnabled()||!Journey::connectedSpace(p,pc))return false;
        auto& stats=p.getClass().getCreatureStats(p);
        auto& ai=stats.getAiSequence();
        return !stats.isDead() && !stats.getKnockedDown() && !ai.isInCombat() && !ai.isInPursuit()
            && (ai.getTypeId()==AI::Escort || ai.getTypeId()==AI::Follow) && ai.getActivePackage().targetIs(pc);
    }
    static void describe(Participant& m,const MWMechanics::AiPackage& active)
    {
        // Ask the original package for its saved destination. Follow's
        // getDestination() would just return the player's moving position.
        ESM::AiSequence::AiSequence saved;
        active.writeState(saved);
        if(saved.mPackages.size()!=1)return;
        const auto& entry=saved.mPackages.front();
        if(entry.mType==ESM::AiSequence::Ai_Escort){
            const auto& e=static_cast<const ESM::AiSequence::AiEscort&>(*entry.mPackage);
            m.goal={e.mData.mX,e.mData.mY,e.mData.mZ};
            m.outdoorGoal=e.mCellId.empty();
        }else if(entry.mType==ESM::AiSequence::Ai_Follow){
            const auto& e=static_cast<const ESM::AiSequence::AiFollow&>(*entry.mPackage);
            m.goal={e.mData.mX,e.mData.mY,e.mData.mZ};
            m.outdoorGoal=e.mCellId.empty()&&!e.mAlwaysFollow;
        }
        m.outdoorGoal=m.outdoorGoal && validPoint(m.goal) && m.goal.length2()>1;
    }
    static std::string point(const osg::Vec3f& p)
    {
        return "["+std::to_string(p.x())+","+std::to_string(p.y())+","+std::to_string(p.z())+"]";
    }
    static std::string report(const std::vector<Ptr>& near,const Ptr& pc)
    {
        const auto now=Real::Clock::now();
        for(auto it=members.begin();it!=members.end();){
            if(it->second.package.expired()||now-it->second.seen>std::chrono::minutes(5))it=members.erase(it);
            else ++it;
        }
        unsigned count=0;
        std::string out;
        for(const auto& p:near){
            if(count>=8)break;
            if(!eligible(p,pc))continue;
            auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
            const auto& active=ai.getActivePackage();
            const auto ref=p.getCellRef().getRefNum();
            auto& m=members[ref];
            if(m.package.lock().get()!=&active){
                const auto it=std::find_if(ai.begin(),ai.end(),[&](const auto& pkg){return pkg.get()==&active;});
                if(it==ai.end())continue;
                m=Participant{};
                m.package=*it;
                m.escort=ai.getTypeId()==AI::Escort;
                if(!serial)serial=unsigned(now.time_since_epoch().count())%1000000000;
                m.serial=++serial;
                describe(m,active);
            }
            m.seen=now;
            MWBase::Environment::get().getWorldModel()->registerPtr(p);
            if(count++)out+=",";
            out+="{\"id\":"+quote(actorId(p))+",\"serial\":"+std::to_string(m.serial)
                +",\"kind\":"+(m.escort?"\"escort\"":"\"follow\"")
                +",\"cell\":"+quote(cellName(p.getCell()))+",\"pos\":"+point(p.getRefData().getPosition().asVec3())
                +",\"goal\":"+(m.outdoorGoal && p.getCell()->isExterior()?point(m.goal):"null")
                +",\"boarding\":"+std::to_string(m.boarding.boarding)
                +",\"running\":"+(p.getClass().getCreatureStats(p).getMovementFlag(MWMechanics::CreatureStats::Flag_Run)?"true":"false")
                +",\"speaking\":"+(Journey::speaking(p)?"true":"false")+"}";
        }
        return out;
    }
    static void order(const Ref& ref,const std::string& id,std::istringstream& line,const Ptr& pc)
    {
        unsigned session;
        int pace;
        osg::Vec3f dest;
        std::string from,mode;
        if(!(line>>session>>from>>pace>>mode>>dest.x()>>dest.y()>>dest.z())||pace< -1||pace>1||!validPoint(dest))return;
        auto it=members.find(ref);
        if(it==members.end()||it->second.serial!=session)return;
        auto& m=it->second;
        auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
        if(!eligible(p,pc)||actorId(p)!=id||cellName(p.getCell())!=unhex(from)||Journey::speaking(p))return;
        auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
        if(m.package.lock().get()!=&ai.getActivePackage())return;
        const auto here=p.getRefData().getPosition().asVec3();
        const auto player=pc.getRefData().getPosition().asVec3();
        MissionSteering steer;
        steer.pace=pace;
        const bool ride=mode=="board" || mode=="ride";
        if(ride){
            std::string to,kind,master,label;
            if(!m.escort || !m.outdoorGoal || !p.getCell()->isExterior() || !(line>>to>>kind>>master>>label)
                || (kind!="boat" && kind!="strider") || !reference(unhex(master),Seats::companion))return;
            const auto target=unhex(to);
            if(target.empty()||target.front()!='#'||(here-player).length2()>1400.f*1400.f)return;
            steer.wait=true;
            Journey::passage(p,m.boarding,target,dest,session,mode,kind,unhex(label));
            Seats::companion={};
        }else{
            m.boarding.boarding=0;
            if(mode=="wait")steer.wait=true;
            else if(mode=="walk" || mode=="guide" || mode=="aside"){
                if((dest-here).length2()>3000.f*3000.f)return;
                if(mode=="aside" && (!Journey::close(here,player,550,150)||!Journey::close(here,dest,225,45)
                    || !MWBase::Environment::get().getWorld()->getLOS(pc,p)))return;
                if(mode=="walk" && !m.escort)return;
                steer.steer=true;
                steer.followPlayer=mode!="walk";
                steer.point=dest;
            }else if(mode!="native")return;
        }
        m.cell=unhex(from);
        m.steering=steer;
        m.expires=Real::Clock::now()+std::chrono::seconds(mode=="aside"?4:9);
    }
}
