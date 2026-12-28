// Included in Autonomy after the native walk helpers.
namespace Seats
{
    struct Place
    {
        Ref chair;
        unsigned step;
        osg::Vec3f approach, standing, position;
        std::string cell, pose;
        Real::Clock::time_point deadline;
        bool seated=false;
        Ref guest, heldChair;
    };
    static std::map<Ref,Place> places;
    static Ref companion;
    static int affinity=0;
    static Real::Clock::time_point nextCheck{};
    static bool resting(const std::string& activity,const Ref& who,unsigned step)
    {
        if(activity=="rest" || activity=="sit" || activity=="supper")return true;
        const unsigned choice=(who.mIndex*17u+step*31u)%100;
        if(activity=="eat" || activity=="drink")return choice<75;
        return (activity=="home" || activity=="social" || activity=="shelter") && choice<45;
    }
    static bool occupiedSeat(const Ptr& actor,const Ptr& furniture)
    {
        const auto seat=furniture.getRefData().getPosition().asVec3();
        std::vector<Ptr> others;
        MWBase::Environment::get().getMechanicsManager()->getActorsInRange(seat,100,others);
        for(const auto& other:others)if(other!=actor && other.getCell()==actor.getCell())
        {
            auto delta=other.getRefData().getPosition().asVec3()-seat;
            if(delta.x()*delta.x()+delta.y()*delta.y()<38.f*38.f && std::abs(delta.z())<90.f)return true;
        }
        return false;
    }
    static std::string poseFor(std::string id)
    {
        for(char& ch:id)if(ch>='A' && ch<='Z')ch+=32;
        if(id.find("cushion")!=std::string::npos)return "psea4";
        if(id=="furn_com_rm_bar_counter")return {};
        for(auto word:{"chair","stool","bench","throne","seat","com_m_chr"})
            if(id.find(word)!=std::string::npos)return "psea6";
        return {};
    }
    // The packaged clip shares the mod's actual bone tracks. Private group names
    // keep it out of vanilla random idles. Load controllers only on an actor who sits.
    struct AnimationSource : MWRender::Animation
    {
        static void attach(MWRender::Animation& actor)
        {
            auto add=&AnimationSource::addSingleAnimSource;
            (actor.*add)("meshes/psreal_resident_seats.kf","Sitting on Chairs",false);
        }
    };
    static float surfaceHeight(const Ptr& chair)
    {
        const auto pos=chair.getRefData().getPosition().asVec3();
        const auto id=chair.getCellRef().getRefId().toString();
        if(id=="furn_de_p_chair_02" || id=="furn_de_r_chair_03")return pos.z()+1.2f;
        std::vector<float> heights;
        auto world=MWBase::Environment::get().getWorld();
        for(const auto offset:{osg::Vec2f(0,0),osg::Vec2f(12,0),osg::Vec2f(-12,0),osg::Vec2f(0,12),osg::Vec2f(0,-12)})
        {
            osg::Vec3f point=pos+osg::Vec3f(offset.x(),offset.y(),0);
            MWPhysics::RayCastingResult hit{};
            if(world->castRenderingRay(hit,point+osg::Vec3f(0,0,100),point-osg::Vec3f(0,0,12),true,true)
                && hit.mHit && hit.mHitObject==chair)heights.push_back(hit.mHitPos.z());
        }
        if(heights.empty())return pos.z()+(poseFor(std::string(id))=="psea4"?4.f:26.f);
        std::sort(heights.begin(),heights.end());
        float result=heights.front();size_t count=0;
        for(size_t i=0;i<heights.size();++i)
        {
            auto end=std::upper_bound(heights.begin()+i,heights.end(),heights[i]+6.f);
            size_t size=end-(heights.begin()+i);
            if(size>count){count=size;result=*(end-1);}
        }
        return result;
    }
    static void leave(const Ptr& p,Place& place)
    {
        if(!place.seated || !npc(p))return;
        auto world=MWBase::Environment::get().getWorld();
        if(auto* anim=world->getAnimation(p);anim && anim->isPlaying(place.pose))anim->disable(place.pose);
        const auto here=p.getRefData().getPosition().asVec3();
        if(!p.getClass().getCreatureStats(p).isDead() && cellName(p.getCell())==place.cell && (here-place.position).length2()<130.f*130.f)
            world->moveObject(p,p.getCell(),place.standing);
        place.seated=false;
        std::printf("PSReal resident stood %s\n",actorId(p).c_str());
    }
    static void release(const Ptr& p)
    {
        if(p.isEmpty())return;
        auto it=places.find(p.getCellRef().getRefNum());
        if(it!=places.end()){leave(p,it->second);places.erase(it);}
    }
    static bool active(const Ptr& p)
    {
        if(places.empty() || p.isEmpty())return false;
        auto it=places.find(p.getCellRef().getRefNum());
        return it!=places.end() && it->second.seated;
    }
    static void maintain(bool enabled)
    {
        auto now=Real::Clock::now();
        if(places.empty() || (enabled && now<nextCheck))return;
        nextCheck=now+std::chrono::milliseconds(250);
        auto& env=MWBase::Environment::get();
        for(auto it=places.begin();it!=places.end();)
        {
            auto p=env.getWorldModel()->getPtr(it->first);
            auto& place=it->second;
            bool keep=enabled && npc(p) && p.getCell()==MWMechanics::getPlayer().getCell() && !occupied(p) && now<place.deadline;
            if(keep && place.seated)
            {
                auto* animation=env.getWorld()->getAnimation(p);
                keep=animation && animation->isPlaying(place.pose)
                    && (p.getRefData().getPosition().asVec3()-place.position).length2()<110.f*110.f;
            }
            if(keep){++it;continue;}
            leave(p,place);it=places.erase(it);
        }
    }
    static bool arrange(const Ptr& p,Mark& mark,const std::string& activity,unsigned step,bool atSite,osg::Vec3f& dest)
    {
        auto ref=p.getCellRef().getRefNum();
        auto it=places.find(ref);
        if(!atSite || !resting(activity,ref,step) || (it!=places.end() && it->second.step!=step))
        {
            if(it!=places.end())release(p);
            if(!atSite || !resting(activity,ref,step))return false;
            it=places.end();
        }
        auto& env=MWBase::Environment::get();
        const auto here=p.getRefData().getPosition().asVec3();
        if(it==places.end())
        {
            if(mark.seatAttempt==step || places.size()>=8)return false;
            mark.seatAttempt=step;
            bool installed=false;
            for(const auto& f:env.getWorld()->getContentFiles())if(Misc::StringUtils::ciEqual(f,"sittingonchairs.esp")){installed=true;break;}
            if(!installed)return false;
            std::vector<std::pair<Ref,osg::Vec3f>> available;
            float best=std::numeric_limits<float>::max();Ptr nearest;std::string pose;
            auto friendPtr=companion.isSet()?env.getWorldModel()->getPtr(companion):Ptr();
            auto visit=[&](const Ptr& obj, unsigned& checked)
            {
                if(++checked>384)return false;
                const auto delta=obj.getRefData().getPosition().asVec3()-here;
                if(!obj.getRefData().isEnabled() || obj.getCellRef().getCount()<=0 || std::abs(delta.z())>68 || delta.length2()>520.f*520.f)return true;
                auto group=poseFor(std::string(obj.getCellRef().getRefId().toString()));if(group.empty())return true;
                env.getWorldModel()->registerPtr(obj);
                const auto seat=obj.getCellRef().getRefNum();
                bool heldForMe=false;
                for(const auto& entry:places){
                    if(entry.second.chair==seat)return true;
                    if(entry.second.heldChair!=seat)continue;
                    if(entry.second.guest!=ref)return true;
                    heldForMe=true;
                }
                if(occupiedSeat(p,obj))return true;
                if(!heldForMe && activity=="supper" && companion.isSet())available.emplace_back(seat,obj.getRefData().getPosition().asVec3());
                // A stable preference makes regulars choose familiar seats across visits.
                float score=delta.length2()*0.18f+float(((ref.mIndex*2654435761u)^seat.mIndex)*2246822519u%60001u);
                if(npc(friendPtr) && friendPtr.getCell()==p.getCell()){
                    const auto d=(friendPtr.getRefData().getPosition().asVec3()-obj.getRefData().getPosition().asVec3()).length2();
                    score+=(affinity<0?-1.f:1.f)*std::min(d,430.f*430.f);
                }
                if(heldForMe)score=-1e9f;
                if(score<best){nearest=obj;best=score;pose=group;}return true;
            };
            unsigned count=0;p.getCell()->forEachType<ESM::Static>([&](const Ptr& q){return visit(q,count);});
            count=0;p.getCell()->forEachType<ESM::Activator>([&](const Ptr& q){return visit(q,count);});
            count=0;p.getCell()->forEachType<ESM::Miscellaneous>([&](const Ptr& q){return visit(q,count);});
            if(nearest.isEmpty())return false;
            auto point=nearest.getRefData().getPosition().asVec3();
            auto yaw=nearest.getRefData().getPosition().rot[2];
            osg::Vec3f front(-std::sin(yaw),-std::cos(yaw),0);
            it=places.emplace(ref,Place{nearest.getCellRef().getRefNum(),step,point+front*60.f,{},point,
                cellName(p.getCell()),pose,Real::Clock::now()+std::chrono::seconds(55)}).first;
            if(activity=="supper" && companion.isSet() && !places.count(companion)){
                float limit=210.f*210.f;
                for(const auto& candidate:available){
                    auto delta=candidate.second-point;auto distance=delta.length2();
                    if(candidate.first==it->second.chair || std::abs(delta.z())>42.f || distance>=limit)continue;
                    limit=distance;it->second.heldChair=candidate.first;it->second.guest=companion;
                }
                if(it->second.heldChair.isSet())std::printf("PSReal held adjacent supper seat for %s\n",companion.toString().c_str());
            }
        }
        auto& place=it->second;
        if(place.seated)return true;
        auto chair=env.getWorldModel()->getPtr(place.chair);
        if(chair.isEmpty() || !chair.getRefData().isEnabled() || chair.getCell()!=p.getCell() || occupiedSeat(p,chair)){release(p);return false;}
        if((place.approach-here).length2()>78.f*78.f || (place.position-here).length2()>136.f*136.f)
        {dest=place.approach;return false;}
        auto world=env.getWorld();
        auto* animation=world->getAnimation(p);
        if(!animation){release(p);return false;}
        if(!animation->hasAnimation(place.pose))AnimationSource::attach(*animation);
        if(!animation->hasAnimation(place.pose)){release(p);return false;}
        cancelWalk(p,mark);
        animation->play(place.pose,MWMechanics::Priority_Scripted,MWRender::BlendMask_All,true,1.f,"start","stop",0.f,999,true);
        if(!animation->isPlaying(place.pose)){release(p);return false;}
        place.position.z()=surfaceHeight(chair);
        place.standing=here;place.seated=true;place.deadline=Real::Clock::now()+std::chrono::seconds(70+(ref.mIndex+step)%35);
        world->moveObject(p,p.getCell(),place.position);
        auto rot=p.getRefData().getPosition().asRotationVec3();
        rot.z()=chair.getRefData().getPosition().rot[2]+3.14159265f;
        world->rotateObject(p,rot);
        std::printf("PSReal resident seated %s group=%s chair=%s\n",actorId(p).c_str(),place.pose.c_str(),
            std::string(chair.getCellRef().getRefId().toString()).c_str());
        return true;
    }
}
