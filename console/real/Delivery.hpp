// Physical presentation of the companion's delivery ledger. Only two cargo holders and one trail site.
namespace Delivery
{
    struct Cargo
    {
        std::string actor, epoch;
        int credit=0, debit=0, held=0, baseline=0, missing=0;
    };
    static Cargo slots[2];
    static std::map<std::string,Cargo> restingStock;
    static std::string trace,traceCell,traceKind;
    static void clearTrail()
    {
        if(trace.empty())return;
        MWBase::Environment::get().getWorld()->removeEffect("psreal-spill");
        trace.clear();traceCell.clear();
    }
    static void trail(const std::string& key,std::istringstream& line,const Ptr& pc,const std::string& kind)
    {
        std::string cell;float x,y,z;
        if(!caseToken(key) || !(line>>cell>>x>>y>>z) || !validPoint({x,y,z}) || unhex(cell)!=cellName(pc.getCell()))return;
        int herb=0;
        if(kind=="F" && (!(line>>herb) || herb<0 || herb>2))return;
        if(key==trace && kind==traceKind)return;
        clearTrail();
        auto world=MWBase::Environment::get().getWorld();
        const osg::Vec3f point(x,y,z);
        MWPhysics::RayCastingResult hit{};
        auto ground=point;
        if(world->castRenderingRay(hit,point+osg::Vec3f(0,0,160),point-osg::Vec3f(0,0,240),true,true) && hit.mHit)
            ground.z()=hit.mHitPos.z();
        trace=key;traceCell=unhex(cell);traceKind=kind;
        if(kind=="F"){
            static const char* const meshes[]={"meshes/n/ingred_heather_01.nif","meshes/n/ingred_marshmerrow_01.nif","meshes/n/ingred_kresh_fiber_01.nif"};
            for(const auto& offset:{osg::Vec3f(0,0,1),osg::Vec3f(13,6,1)})
                world->spawnEffect(VFS::Path::NormalizedView(meshes[herb]),"",ground+offset,.75f,false,false,"psreal-spill",true);
            std::printf("PSReal fresh cuttings at %.0f %.0f %.0f\n",ground.x(),ground.y(),ground.z());return;
        }
        if(kind=="H" || kind=="B"){
            if(kind=="B"){
                world->spawnEffect(VFS::Path::NormalizedView("meshes/o/misc_sack00.nif"),"",ground+osg::Vec3f(32,6,1),1,false,false,"psreal-spill",true);
                std::printf("PSReal expedition pack at %.0f %.0f %.0f\n",ground.x(),ground.y(),ground.z());
            }
            world->spawnEffect(VFS::Path::NormalizedView("meshes/f/furn_firepit00.nif"),"",ground,0.75f,false,false,"psreal-spill",true);
            return;
        }
        world->spawnEffect(VFS::Path::NormalizedView("meshes/f/furn_basket_01.nif"),"",ground,1,false,false,"psreal-spill",true);
        for(const auto& offset:{osg::Vec3f(19,8,3),osg::Vec3f(28,-6,3)})
            world->spawnEffect(VFS::Path::NormalizedView("meshes/f/food_kwama_egg_01.nif"),"",ground+offset,1,false,false,"psreal-spill",true);
        std::printf("PSReal spilled egg basket at %.0f %.0f %.0f\n",ground.x(),ground.y(),ground.z());
    }
    static void forage(const std::string& nonce,std::istringstream& line,const Ptr& pc)
    {
        if(!caseToken(nonce) || std::any_of(caseReceipts.begin(),caseReceipts.end(),[&](const auto& r){return r.first==nonce;}))return;
        std::string who,plant;int herb;
        Ref person,patch;
        if(!(line>>who>>plant>>herb) || herb<0 || herb>2 || !reference(unhex(who),person) || !reference(unhex(plant),patch))return;
        auto& env=MWBase::Environment::get();
        auto p=env.getWorldModel()->getPtr(person);
        if(!npc(p) || actorId(p)!=unhex(who) || occupied(p) || protectedActor(p) || p.getCell()!=pc.getCell())return;
        auto plantPtr=env.getWorldModel()->getPtr(patch);
        if(plantPtr.isEmpty())p.getCell()->forEachType<ESM::Container>([&](const Ptr& q){
            if(q.getCellRef().getRefNum()!=patch)return true;
            plantPtr=q;return false;
        });
        if(plantPtr.isEmpty() || plantPtr.getType()!=ESM::Container::sRecordId || plantPtr.getCell()!=p.getCell()
            || (p.getRefData().getPosition().asVec3()-plantPtr.getRefData().getPosition().asVec3()).length2()>170.f*170.f)return;
        const auto& ref=plantPtr.getCellRef();
        const std::string id(ref.getRefId().toString());
        const char* const plants[]={"flora_heather_","flora_marshmerrow_","flora_kreshweed_"};
        const char* const herbs[]={"ingred_heather_01","ingred_marshmerrow_01","ingred_kresh_fiber_01"};
        int result=0;
        if(id.rfind(plants[herb],0)==0 && ref.getOwner().empty() && ref.getFaction().empty() && ref.getGlobalVariable().empty()
            && plantPtr.getRefData().isEnabled() && !plantPtr.getRefData().isDeletedByContentFile()
            && plantPtr.getClass().getScript(plantPtr).empty() && !plantPtr.getRefData().getLuaScripts()){
            auto item=ESM::RefId::stringRefId(herbs[herb]);
            auto& stock=plantPtr.getClass().getContainerStore(plantPtr);
            if(stock.count(item)>0){
                stock.remove(item,1,false);
                p.getClass().getContainerStore(p).add(item,1,false);
                result=1;
            }
        }
        caseReceipts.emplace_back(nonce,result);
        if(caseReceipts.size()>32)caseReceipts.pop_front();
        std::printf("PSReal foraging %s at %s result=%d\n",actorId(p).c_str(),id.c_str(),result);
    }
    static ESM::RefId egg(){return ESM::RefId::stringRefId("food_kwama_egg_01");}
    static Ptr holder(const Cargo& slot)
    {
        Ref ref;
        if(!reference(slot.actor,ref))return {};
        auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
        return npc(p) && actorId(p)==slot.actor?p:Ptr();
    }
    static void count(Cargo& slot,const Ptr& p)
    {
        int total=p.getClass().getContainerStore(p).count(egg());
        int held=std::min(slot.held,std::max(0,total-slot.baseline));
        slot.missing+=slot.held-held;slot.held=held;slot.baseline=total-held;
    }
    static bool release(Cargo& slot)
    {
        if(slot.held){
            auto p=holder(slot);
            if(p.isEmpty())return false;
            count(slot,p);
            if(slot.held)p.getClass().getContainerStore(p).remove(egg(),slot.held,false);
        }
        slot={};return true;
    }
    static void forget(const std::string& actor)
    {
        for(auto& slot:slots)if(slot.actor==actor)release(slot);
        auto pos=restingStock.find(actor);
        if(pos!=restingStock.end() && release(pos->second))restingStock.erase(pos);
    }
    static void releaseAll()
    {
        for(auto& slot:slots)release(slot);
        for(auto it=restingStock.begin();it!=restingStock.end();)
        {
            if(release(it->second))it=restingStock.erase(it);
            else ++it;
        }
    }
    static void inventory(const std::string& role,std::istringstream& line,const Ptr& pc)
    {
        if(role!="0" && role!="1")return;
        std::string id,epoch;int credit,debit,accounted;
        if(!(line>>id>>epoch>>credit>>debit>>accounted) || !caseToken(epoch) || credit<0 || debit<0 || accounted<0
            || credit>10000000 || debit>credit || accounted>credit)return;
        const auto actor=unhex(id);Ref ref;
        if(!reference(actor,ref))return;
        auto& slot=slots[role=="0"?0:1];
        auto p=MWBase::Environment::get().getWorldModel()->getPtr(ref);
        if(!npc(p) || actorId(p)!=actor || p.getCell()!=pc.getCell() || p.getClass().getCreatureStats(p).isDead())return;
        if(slot.actor!=actor)
        {
            if(slot.held || slot.missing){
                if(restingStock.size()>=128 && !restingStock.count(slot.actor))return;
                restingStock[slot.actor]=slot;
            }
            slot={};
            for(auto& other:slots)if(&other!=&slot && other.actor==actor){slot=other;other={};}
            auto old=restingStock.find(actor);
            if(old!=restingStock.end()){slot=old->second;restingStock.erase(old);}
        }
        if(!slot.epoch.empty() && slot.epoch!=epoch && !release(slot))return;
        if(slot.epoch.empty()){slot.actor=actor;slot.epoch=epoch;slot.missing=accounted;}
        count(slot,p);
        auto& inv=p.getClass().getContainerStore(p);
        // Sales, looting and missed updates reduce the balance even after loading an earlier save.
        int wanted=std::max(0,credit-debit-std::max(slot.missing,accounted));
        if(wanted>512)return;
        if(wanted>slot.held)inv.add(egg(),wanted-slot.held,false);
        else if(wanted<slot.held)inv.remove(egg(),slot.held-wanted,false);
        slot.credit=credit;slot.debit=debit;slot.missing=std::max(accounted,slot.missing);slot.held=wanted;
    }
    static std::string report()
    {
        std::string out=",\"eggLoss\":{";bool first=true;
        for(auto& slot:slots)if(!slot.epoch.empty()){
            auto p=holder(slot);if(!p.isEmpty())count(slot,p);
            if(!first)out+=",";first=false;out+=quote(slot.epoch)+":"+std::to_string(slot.missing);
        }
        out+="},\"eggWitnesses\":[";
        auto courier=holder(slots[0]);auto pc=MWMechanics::getPlayer();
        if(!courier.isEmpty() && courier.getCell()==pc.getCell() && !courier.getClass().getCreatureStats(courier).isDead()){
            auto& env=MWBase::Environment::get();std::vector<Ptr> people;
            env.getMechanicsManager()->getActorsInRange(courier.getRefData().getPosition().asVec3(),720.f,people);
            unsigned checked=0,seen=0;
            for(const auto& who:people){
                if(!npc(who) || who==pc || who==courier || who.getCell()!=courier.getCell()
                    || !who.getRefData().isEnabled() || who.getClass().getCreatureStats(who).isDead())continue;
                if(++checked>6)break;
                if(env.getWorld()->getLOS(who,courier)){
                    if(seen++)out+=",";out+=quote(actorId(who));
                }
            }
        }
        return out+"]";
    }
    static bool saved(){return !restingStock.empty()||!slots[0].epoch.empty()||!slots[1].epoch.empty();}
    static void write(ESM::ESMWriter& w)
    {
        auto store=[&](int i,const Cargo& s){
            if(s.epoch.empty())return;
            w.writeHNT("EGSL",i);w.writeHNString("EGID",s.actor);w.writeHNString("EGEP",s.epoch);
            int data[]={s.credit,s.debit,s.held,s.baseline,s.missing};w.writeHNT("EGQT",data);
        };
        for(int i=0;i<2;++i)store(i,slots[i]);
        for(const auto& kv:restingStock)store(2,kv.second);
    }
    static void read(ESM::ESMReader& r)
    {
        while(r.isNextSub("EGSL")){int i,n[5];r.getHT(i);auto id=r.getHNString("EGID");auto epoch=r.getHNString("EGEP");r.getHNT(n,"EGQT");
            Ref ref;if(i>=0 && i<=2 && reference(id,ref) && caseToken(epoch) && n[2]>=0 && n[2]<=512 && n[4]>=0){
                Cargo entry{id,epoch,n[0],n[1],n[2],n[3],n[4]};
                if(i<2)slots[i]=entry;
                else if(restingStock.size()<128)restingStock[id]=entry;
            }
        }
    }
}
