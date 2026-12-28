// Included inside Real::Autonomy. Never cache a Ptr across a cell transfer.
namespace Journey
{
    using Time=Real::Clock::time_point;
    static std::map<Ref,Time> thresholds;

    static bool connectedSpace(const Ptr& p,const Ptr& pc)
    {
        return p.getCell()==pc.getCell() || (p.getCell()->isExterior() && pc.getCell()->isExterior());
    }
    static bool inScene(const Ptr& p,const Ptr& pc)
    {
        if(!connectedSpace(p,pc))return false;
        auto d=p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3();
        // Keep a radius independent of sightlines. A stair, doorway or another
        // actor can obstruct LOS for a single frame while the player follows.
        return p.getCell()==pc.getCell() || d.length2()<4800.f*4800.f
            || (p.getRefData().getBaseNode() && MWBase::Environment::get().getWorld()->getLOS(pc,p));
    }
    static bool speaking(const Ptr& p)
    {
        auto& env=MWBase::Environment::get();
        const auto ref=p.getCellRef().getRefNum();
        return replyHeld(p) || ((ref==speaker || ref==listener) &&
                (awaitingVoice || (Voice::state.session==AmbientSession && Voice::isPlaying())))
            || env.getMechanicsManager()->getGreetingState(p)==MWMechanics::GreetingState::InProgress
            || (env.getSoundManager() && !env.getSoundManager()->sayDone(p));
    }
    static bool close(const osg::Vec3f& a,const osg::Vec3f& b,float radius,float height)
    {
        auto d=a-b;
        return std::abs(d.z())<=height && d.x()*d.x()+d.y()*d.y()<=radius*radius;
    }
    // Use the engine's normal pathfinding, collision, fatigue and gait. Only
    // this package requests running. No persistent ForceRun flag on the NPC.
    struct RunTo final : MWMechanics::AiTravel
    {
        explicit RunTo(const osg::Vec3f& point)
            : AiTravel(point.x(),point.y(),point.z(),false) {}
        std::unique_ptr<MWMechanics::AiPackage> clone() const override
        {
            return std::make_unique<RunTo>(*this);
        }
        bool execute(const Ptr& p,MWMechanics::CharacterController& ctrl,
                     MWMechanics::AiState& state,float dt) override
        {
            const bool done=AiTravel::execute(p,ctrl,state,dt);
            auto& stats=p.getClass().getCreatureStats(p);
            stats.setMovementFlag(MWMechanics::CreatureStats::Flag_Run,!done);
            return done;
        }
    };
    static void walk(const Ptr& p,Mark& m,const osg::Vec3f& dest,unsigned step,bool run=false)
    {
        auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
        m.pauseUntil={};
        if(m.walking && m.running==run && m.walk==dest && std::any_of(ai.begin(),ai.end(),
            [&](const auto& pkg){return ownTravel(pkg,dest);}))return;
        if(ai.hasPackage(AI::Travel) && !m.walking)return;
        cancelWalk(p,m);
        if(run)ai.stack(RunTo(dest),p,false);
        else ai.stack(MWMechanics::AiTravel(dest.x(),dest.y(),dest.z(),false),p,false);
        m.running=run;
        m.walking=true;m.walk=dest;m.walkStep=step;
    }
    static void pause(const Ptr& p,Mark& m)
    {
        cancelWalk(p,m);
        m.pauseUntil=Real::Clock::now()+std::chrono::seconds(5);
    }
    // A request to clear a doorway is not a change of duty. Even a stationary
    // merchant can take a short step without being enrolled in the simulation.
    struct StepAside { osg::Vec3f point; Time until; };
    static std::map<Ref,StepAside> stepping;
    static void endSteps(Time now)
    {
        for(auto it=stepping.begin();it!=stepping.end();){
            if(now<it->second.until){++it;continue;}
            const auto p=MWBase::Environment::get().getWorldModel()->getPtr(it->first);
            if(npc(p))
                p.getClass().getCreatureStats(p).getAiSequence().erasePackageIf(
                    [&](const auto& pkg){return ownTravel(pkg,it->second.point);});
            it=stepping.erase(it);
        }
    }
    static void aside(const Ref& ref,const std::string& id,const std::string& cell,
                      const osg::Vec3f& target,const Ptr& pc)
    {
        auto& env=MWBase::Environment::get();
        const auto p=env.getWorldModel()->getPtr(ref);
        if(!validPoint(target)||!npc(p)||actorId(p)!=id||!p.isInCell()||!connectedSpace(p,pc)
            ||cellName(p.getCell())!=cell||stepping.count(ref)||occupied(p)||speaking(p)
            ||Seats::active(p)||led(p)||env.getWindowManager()->isGuiMode())return;
        const auto here=p.getRefData().getPosition().asVec3();
        const auto player=pc.getRefData().getPosition().asVec3();
        if(!close(here,player,550,150)||!close(here,target,225,45)||close(here,target,65,90)
            ||!env.getWorld()->getLOS(pc,p))return;
        auto& ai=p.getClass().getCreatureStats(p).getAiSequence();
        if(ai.hasPackage(AI::Activate))return;
        auto found=marks.find(ref);
        if(found!=marks.end()){
            if(found->second.boarding)return;
            cancelWalk(p,found->second);
        }
        if(ai.hasPackage(AI::Travel))return;
        ai.stack(MWMechanics::AiTravel(target.x(),target.y(),target.z(),false),p,false);
        stepping[ref]={target,Real::Clock::now()+std::chrono::seconds(4)};
    }
    static bool freeLanding(const osg::Vec3f& point,const Ptr& p,MWWorld::CellStore* cell)
    {
        // The mechanics list omits actors already transferred to an inactive
        // interior. Check the cell itself before admitting a second arrival.
        bool clear=true;
        if(cell->getState()!=MWWorld::CellStore::State_Loaded)cell->load();
        cell->forEachType<ESM::NPC>([&](const Ptr& other){
            if(other!=p && other.getRefData().isEnabled() && other.getCellRef().getCount(false)>0 &&
                close(point,other.getRefData().getPosition().asVec3(),86.f,175.f))clear=false;
            return clear;
        });
        if(!clear)return false;
        std::vector<Ptr> crowd;
        MWBase::Environment::get().getMechanicsManager()->getActorsInRange(point,220.f,crowd);
        for(const auto& other:crowd)
            if(other!=p && other.isInCell() && other.getCell()==cell &&
                close(point,other.getRefData().getPosition().asVec3(),65.f,175.f))return false;
        return true;
    }
    static bool landingSpace(osg::Vec3f& point,const Ptr& p,MWWorld::CellStore* cell)
    {
        if(!cell || !validPoint(point))return false;
        if(freeLanding(point,p,cell))return true;
        const auto& base=*cell->getCell();
        const auto* grid=MWBase::Environment::get().getESMStore()->get<ESM::Pathgrid>().search(base);
        if(!grid || grid->mPoints.empty())return false;
        const auto convert=Misc::makeCoordinateConverter(base);
        auto pos=[&](size_t i){
            const auto& v=grid->mPoints[i];
            return convert.toWorldVec3(osg::Vec3f(v.mX,v.mY,v.mZ));
        };
        size_t nearest=0;
        for(size_t i=1;i<grid->mPoints.size();++i)
            if((pos(i)-point).length2()<(pos(nearest)-point).length2())nearest=i;
        if(!close(point,pos(nearest),340.f,175.f))return false;
        const MWMechanics::PathgridGraph graph(*grid);
        size_t choice=grid->mPoints.size();
        float best=360.f*360.f;
        for(size_t i=0;i<grid->mPoints.size();++i){
            const auto v=pos(i);
            const auto d=(v-point).length2();
            if(d>=best || std::abs(v.z()-point.z())>160.f || (i!=nearest && !graph.isPointConnected(nearest,i)))continue;
            if(validPoint(v) && freeLanding(v,p,cell)){choice=i;best=d;}
        }
        if(choice==grid->mPoints.size())return false;
        point=pos(choice);
        return true;
    }
    static void move(const Ptr& p,Mark& m,MWWorld::CellStore* cell,const osg::Vec3f& point)
    {
        if(!cell || !validPoint(point) || !freeLanding(point,p,cell))return;
        cancelWalk(p,m);
        auto before=Watch::town(p.getCell());
        auto placed=transfer(p,cell,point);
        if(placed.isEmpty() || placed.getCell()!=cell)return;
        m.lastCell=cellName(cell);
        m.boarding=m.arrived=0;m.pauseUntil={};
        Watch::cross(placed,before,Watch::town(cell));
    }
    static void door(const Ptr& p,Mark& m,const std::string& to,unsigned step)
    {
        const auto here=p.getRefData().getPosition().asVec3();
        Ptr chosen;
        float best=std::numeric_limits<float>::max();
        p.getCell()->forEachType<ESM::Door>([&](const Ptr& door){
            auto& link=door.getCellRef();
            if(!link.getTeleport() || !door.getRefData().isEnabled() || link.isLocked()
                || !link.getTrap().empty() || link.getCount(false)<=0)return true;
            auto target=link.getDestCell();
            if(to.front()=='#'){
                int x,y,n;
                if(std::sscanf(to.c_str(),"#%d,%d%n",&x,&y,&n)!=2 || size_t(n)!=to.size()
                    || target!=ESM::RefId::esm3ExteriorCell(x,y))return true;
            }else if(target!=ESM::RefId::stringRefId(to))return true;
            const float distance=(door.getRefData().getPosition().asVec3()-here).length2();
            if(distance<best){chosen=door;best=distance;}
            return true;
        });
        if(chosen.isEmpty()){pause(p,m);return;}
        const auto now=Real::Clock::now();
        for(auto it=thresholds.begin();it!=thresholds.end();)
            if(it->second<=now)it=thresholds.erase(it);else ++it;
        auto& link=chosen.getCellRef();
        const auto center=chosen.getRefData().getPosition().asVec3();
        auto id=link.getRefNum();
        bool queued=thresholds.count(id)!=0;
        if(!queued && close(here,center,215.f,445.f)){
            // Use the door's own destination, never the chair or counter that
            // the resident intends to use after entering the building.
            auto landing=link.getDoorDest().asVec3();
            auto cell=cellFor(to);
            if(landingSpace(landing,p,cell)){
                thresholds[id]=now+std::chrono::milliseconds(1250);
                move(p,m,cell,landing);
                return;
            }
            queued=true;
        }
        // Stop short of the mesh. Waiting travelers stand back on the same
        // side of the door in staggered lanes instead of stacking on its pivot.
        if(!queued && m.walking && m.walkStep==step && m.tripGoal==center &&
            close(m.walk,center,150.f,450.f) && !close(here,m.walk,75,150)){
            walk(p,m,m.walk,step);return;
        }
        osg::Vec3f direction=here-center;
        direction.z()=0;
        if(direction.normalize()<1.f)direction.set(0,1,0);
        auto point=center+direction*(queued?290.f:104.f);
        if(queued)point+=osg::Vec3f(-direction.y(),direction.x(),0)*
            (p.getCellRef().getRefNum().mIndex%2?78.f:-78.f);
        if(std::abs(center.z()-here.z())<445.f)point.z()=here.z();
        m.tripGoal=center;
        if(close(here,point,64,165))pause(p,m);
        else walk(p,m,point,step);
    }
    static bool provider(const Ptr& p,const Ptr& master)
    {
        return npc(master) && master.getRefData().isEnabled() && connectedSpace(p,master)
            && !master.getClass().getCreatureStats(master).isDead()
            && close(p.getRefData().getPosition().asVec3(),master.getRefData().getPosition().asVec3(),235,165)
            && MWBase::Environment::get().getWorld()->getLOS(p,master);
    }
    static void passage(const Ptr& p,Mark& m,const std::string& to,const osg::Vec3f& point,
                        unsigned step,const std::string& mode,const std::string& activity,const std::string& label)
    {
        if(!Seats::companion.isSet())return;
        auto master=MWBase::Environment::get().getWorldModel()->getPtr(Seats::companion);
        if(!provider(p,master)){m.boarding=0;return;}
        const auto now=Real::Clock::now();
        pause(p,m);
        if(mode=="board"){
            if(m.boarding==step)return;
            m.boarding=step;m.boardSince=now;
            MWBase::Environment::get().getMechanicsManager()->playAnimationGroup(p,"idle2",0,1);
            auto pc=MWMechanics::getPlayer();
            if(showPassbyText() && !label.empty() && label.size()<=120 &&
                (p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()<1400.f*1400.f
                && MWBase::Environment::get().getWorld()->getLOS(pc,p))
                MWBase::Environment::get().getWindowManager()->messageBox(std::string(p.getClass().getName(p))+
                    (activity=="boat"?" is taking the boat to ":activity=="strider"?" is taking the silt strider to ":" is leaving with the guild guide for ")+label+".");
            return;
        }
        if(m.boarding!=step || now-m.boardSince<std::chrono::seconds(6))return;
        // Validate the actual provider's ticket, including the arrival point.
        for(const auto& stop:master.get<ESM::NPC>()->mBase->mTransport.mList){
            const auto dest=stop.mPos.asVec3();
            if((point-dest).length2()>4.f)continue;
            if(stop.mCellName.empty()){
                const auto ext=ESM::positionToExteriorCellLocation(dest.x(),dest.y());
                if(to!="#"+std::to_string(ext.mX)+","+std::to_string(ext.mY))continue;
            }else if(!Misc::StringUtils::ciEqual(stop.mCellName,to))continue;
            auto* cell=cellFor(to);
            auto landing=dest;
            if(!landingSpace(landing,p,cell))return;
            const auto name=std::string(p.getClass().getName(p));
            move(p,m,cell,landing);
            if(!m.boarding && showPassbyText())
                MWBase::Environment::get().getWindowManager()->messageBox(name+
                    (activity=="boat"?" boards the boat.":activity=="strider"?" boards the silt strider.":" departs with the guild guide."));
            return;
        }
    }
}
