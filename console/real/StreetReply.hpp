// A short reply window belongs to the last NPC who directly addressed the player.
// Never select the nearest bystander, an overheard listener or a different save.
namespace Street
{
    namespace Mic=OpenMWPS3::Audio::Mic;
    constexpr std::uint32_t Session=0xfffffff1u;
    enum Stage { Ready, Transcribing, Answering, Voicing };
    static Stage stage=Ready;
    static Ref target;
    static Http receipt,request;
    static bool confirming=false;
    static std::string caption,turn,pendingWords;
    static unsigned sequence=0,tooShort=0,failed=0;
    static Real::Clock::time_point until{},holdUntil{},check{};
    static void say(const std::string& text)
    {
        if(!text.empty())MWBase::Environment::get().getWindowManager()->messageBox(text);
    }
    static bool engaged()
    {
        return target.isSet() && (stage!=Ready || Real::Clock::now()<holdUntil ||
            (Voice::state.session==Session && (Voice::isPlaying() || Voice::state.recordedSamples.load()>0)));
    }
    static void stop()
    {
        request.cancel();stage=Ready;target={};caption.clear();holdUntil={};check={};
        if(Voice::state.session==Session)Voice::setSession(0);
    }
    static void clear()
    {
        stop();receipt.cancel();confirming=false;pendingWords.clear();
    }
    static void heardLine(const Ptr& p,const std::string& words)
    {
        if(!npc(p) || words.empty())return;
        const auto now=Real::Clock::now();
        const auto ref=p.getCellRef().getRefNum();
        if(target!=ref)stop();
        target=ref;
        until=now+std::chrono::seconds(60);
        holdUntil=now+std::chrono::seconds(10);
        const auto body="{\"player_id\":"+quote(family)+",\"id\":"+quote(actorId(p))+",\"line\":"+quote(words)+"}";
        receipt.start(configuration(),"/v1/heard","application/json",{body.begin(),body.end()},32,5);
        confirming=true;
    }
    static void ready()
    {
        stage=Ready;
        const auto now=Real::Clock::now();
        until=now+std::chrono::seconds(60);holdUntil=now+std::chrono::seconds(8);
        if(Voice::state.session==Session)Voice::setListening(true);
    }
    static void tick(bool playing,bool connected)
    {
        if(confirming){
            receipt.poll();
            if(receipt.status)confirming=false;
        }
        if(!target.isSet())return;
        const auto now=Real::Clock::now();
        if(!playing || !connected || !online.load() || client!=lifecycleClient() || family!=lifecycleFamily()){
            stop();return;
        }
        if(awaitingVoice || Voice::state.session==AmbientSession)return;
        if(Voice::state.session && Voice::state.session!=Session){stop();return;}
        if(stage==Ready && now>=until && !Voice::isPlaying() && !Voice::state.recordedSamples.load()){stop();return;}
        auto& env=MWBase::Environment::get();
        auto pc=MWMechanics::getPlayer();
        auto p=env.getWorldModel()->getPtr(target);
        if(!npc(p) || occupied(p) || !Journey::connectedSpace(p,pc) ||
            (p.getRefData().getPosition().asVec3()-pc.getRefData().getPosition().asVec3()).length2()>1050.f*1050.f){
            stop();return;
        }
        if(now>=check){
            check=now+std::chrono::milliseconds(300);
            if(!env.getWorld()->getLOS(pc,p)){stop();return;}
        }
        // Never record unsolicited open-mic input, including after a mode change.
        const auto mode=Mic::settings().mode;
        if(mode!=Mic::Mode::PushToTalk && mode!=Mic::Mode::Toggle){
            if(Voice::state.session==Session)stop();
            return;
        }
        if(stage==Ready && !Voice::state.session){
            if(Mic::shared.talkMove.load() || Mic::shared.talkPad.load() || Mic::shared.transmitting.load())return;
            Voice::setSession(Session);
            tooShort=Voice::state.tooShort.load();failed=Voice::state.memoryFailures.load();
        }
        if(Voice::state.session!=Session){stop();return;}
        if(stage==Ready){
            if(Voice::takePlaybackFailure(Session) && configuration().replies==ReplyMode::VoiceOnly)say(caption);
            if(Voice::isPlaying())return;
            if(tooShort!=Voice::state.tooShort.load()){
                tooShort=Voice::state.tooShort.load();say("PSReal heard too little. Speak a little longer.");
            }
            if(failed!=Voice::state.memoryFailures.load()){
                failed=Voice::state.memoryFailures.load();say("PSReal could not store the recording.");
            }
            Bytes wav;
            if(!Voice::takeUtterance(Session,wav))return;
            Voice::setListening(false);
            stage=Transcribing;
            request.start(configuration(),"/v1/transcribe","audio/wav",std::move(wav),4096,50);
            return;
        }
        request.poll();
        if(!request.status)return;
        if(request.status!=200 || request.clientTag!=client){
            if(stage==Voicing){
                if(configuration().replies==ReplyMode::VoiceOnly)say(caption);
            }else say(stage==Transcribing?"PSReal could not hear that. Try speaking again.":"PSReal could not finish the reply. Check the companion.");
            ready();return;
        }
        auto bytes=request.take();
        if(stage==Voicing){
            if(!Voice::playReply(Session,std::move(bytes)) && configuration().replies==ReplyMode::VoiceOnly)say(caption);
            ready();return;
        }
        std::string words(bytes.begin(),bytes.end());
        const auto& base=*p.get<ESM::NPC>()->mBase;
        const std::string name(p.getClass().getName(p));
        if(stage==Transcribing){
            if(words.empty() || words.size()>1200){say("Please try a shorter reply.");ready();return;}
            if(configuration().replies!=ReplyMode::VoiceOnly)say("You: "+words);
            auto stamp=std::chrono::system_clock::now().time_since_epoch();
            turn="street-"+std::to_string(std::chrono::duration_cast<std::chrono::microseconds>(stamp).count())+"-"+std::to_string(++sequence);
            auto body="{\"turn_id\":"+quote(turn)+",\"player_id\":"+quote(family)+",\"text\":"+quote(words)+
                ",\"npc\":{\"id\":"+quote(actorId(p))+",\"base_id\":"+quote(std::string(base.mId.toString()))+
                ",\"name\":"+quote(name)+",\"race\":"+quote(base.mRace.toString())+
                ",\"sex\":"+quote(base.isMale()?"male":"female")+",\"profession\":"+quote(base.mClass.toString())+
                ",\"faction\":"+quote(base.mFaction.toString())+",\"location\":"+quote(std::string(env.getWorld()->getCellName(p.getCell())))+
                ",\"rank\":"+std::to_string(base.getFactionRank())+",\"disposition\":"+std::to_string(env.getMechanicsManager()->getDerivedDisposition(p))+"}}";
            stage=Answering;
            request.start(configuration(),"/v1/turn","application/json",{body.begin(),body.end()},8192);
        }else{
            caption=name+": "+words;
            if(configuration().replies!=ReplyMode::VoiceOnly)say(caption);
            if(configuration().replies==ReplyMode::TextOnly){ready();return;}
            stage=Voicing;
            request.start(configuration(),"/v1/audio/"+turn,nullptr,{},Voice::Header+Voice::MaxReply*2);
        }
    }
}
