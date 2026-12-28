#pragma once

#include <cerrno>
#include "Http.hpp"
#include "Voice.hpp"
#include "Actions.hpp"
#include "TalkButtons.hpp"
#include "SpeakButtons.hpp"
#include <platform/ps3/audio/ClaudeMicrophone.hpp>
#include <platform/ps3/input/GameplayConfigurationBinding.hpp>
#include <platform/ps3/input/MoveAssignableActions.hpp>
#include <MyGUI_EditBox.h>
#include <MyGUI_TextBox.h>
#include <MyGUI_InputManager.h>
#include <apps/openmw/mwbase/statemanager.hpp>
#include <apps/openmw/mwdialogue/filter.hpp>
#include <apps/openmw/mwscript/interpretercontext.hpp>
#include <components/interpreter/defines.hpp>
#include <components/esm3/loadinfo.hpp>
#include <apps/openmw/mwstate/character.hpp>

namespace OpenMWPS3::Real
{
    constexpr const char* SettingsFile = "/dev_hdd0/game/OMWP00010/USRDIR/config/psreal.cfg";
    constexpr const char* TypeTopic = "PSReal - Type a message";
    static Configuration saved, pending;
    static std::string status;
    static Http http;
    enum class Request { None, Pair, Relationship, Transcribe, Reply, Audio, ReconnectProbe, ActionClaim };
    static Request request = Request::None;
    static std::uint32_t generation = 0, sequence = 0;
    static std::string draft, actorJson, turnId, actorName, playerId, submitted;
    static bool greetingShown = false;
    static bool updateGuardTopics = false;
    static ReplyMode turnMode = ReplyMode::TextAndVoice;
    static std::string hiddenCaption;
    static Actions::Options offeredActions;
    static Actions::Offer proposedAction;
    static std::string actionContext, actionActor, deliveryReceipt;

    static int relationship = -1;
    static bool relationshipRequested = false, editing = false;
    static int lastTitle = -1;
    static std::vector<std::string> stockLines;
    static bool previouslyMet = false;
    static ReconnectDelay probeSchedule;
    static bool keyRejected = false;
    static bool persist();

    // v4.45: one line under the dialogue history says whether the microphone is on, how to talk, and what
    // PSReal is doing with the last utterance. frame() decides the text; layoutInput() places it.
    static bool micLineWanted = false;
    static int reservedHeight = 0, micTone = 0; // tone: 0 normal, 1 microphone on, 2 problem
    static std::string micLine, appliedMicLine, micNotice;
    static int micNoticeTone = 0;
    static MyGUI::Widget* appliedMicWidget = nullptr;
    static MyGUI::Colour micDefaultColour(1.f, 1.f, 1.f);
    static std::uint32_t seenMemoryFailures = 0, seenTooShort = 0;
    static Clock::time_point micNoticeUntil{}, nextMicLine{};

    const std::string& lifecycleClient() { return configuration().clientTag; }

    static void noteConnection(int result)
    {
        if ((result == 200 || result == 409) && http.clientTag != saved.clientTag)
        {
            saved.clientTag = http.clientTag;
            persist();
            relationship = -1;
            relationshipRequested = false;
        }
        if (result == 200)
        {
            probeSchedule.healthy(Clock::now());
            status = "Connected to PSReal";
        }
        else if (result == 401 || result == 403)
        {
            keyRejected = true;
            status = "Pairing key rejected. Enter the current key to reconnect.";
        }
        else if (result < 0)
        {
            probeSchedule.failed(Clock::now());
            status = "Companion offline. Reconnecting...";
        }
    }

    const Configuration& configuration()
    {
        static bool loaded = false;
        if (!loaded)
        {
            loaded = true;
            auto* file = std::fopen(SettingsFile, "rb");
            if (!file && errno == ENOENT) file = std::fopen((std::string(SettingsFile) + ".prev").c_str(), "rb");
            if (file)
            {
                int enabled = 0, mode = 0, actions = 0;
                char host[22]{}, key[33]{}, tag[65]{};
                if (std::fscanf(file, "%d %21s %32s %d %d %64s", &enabled, host, key, &mode, &actions, tag) >= 3)
                {
                    sockaddr_in addr{};
                    if (endpoint(host, addr)) saved.host = host;
                    if (validKey(key)) saved.key = key;
                    saved.enabled = enabled == 1 && !saved.host.empty() && !saved.key.empty();
                    saved.actions = actions == 1;
                    if (validClientTag(tag)) saved.clientTag = tag;
                    if (mode >= 0 && mode <= int(ReplyMode::VoiceOnly)) saved.replies = static_cast<ReplyMode>(mode);
                }
                std::fclose(file);
            }
            status = saved.enabled ? "Enabled for NPC conversations" : "Disabled";
        }
        return saved;
    }

    static bool persist()
    {
        const std::string tmp = std::string(SettingsFile) + ".tmp";
        auto* file = std::fopen(tmp.c_str(), "wb");
        if (!file) return false;
        const auto wrote = std::fprintf(file, "%d %s %s %d %d %s\n", int(saved.enabled), saved.host.empty() ? "-" : saved.host.c_str(),
            saved.key.empty() ? "-" : saved.key.c_str(), int(saved.replies), int(saved.actions),
            saved.clientTag.empty() ? "-" : saved.clientTag.c_str());
        if (std::fclose(file) != 0 || wrote <= 0) return false;
        if (std::rename(tmp.c_str(), SettingsFile) == 0) return true;
        // CellFs can refuse to replace an existing destination. Keep the last valid copy during the swap.
        const std::string backup = std::string(SettingsFile) + ".prev";
        if (errno != EEXIST || (std::remove(backup.c_str()) != 0 && errno != ENOENT)
            || std::rename(SettingsFile, backup.c_str()) != 0) return false;
        if (std::rename(tmp.c_str(), SettingsFile) == 0) { std::remove(backup.c_str()); return true; }
        std::rename(backup.c_str(), SettingsFile);
        return false;
    }

    const std::string& connectionStatus()
    {
        configuration();
        static const std::string retrying = "Connection lost. Reconnecting...";
        return http.reconnecting() ? retrying : status;
    }

    void toggleActions()
    {
        configuration();
        saved.actions = !saved.actions;
        if (!persist()) status = "Action setting changed for this game session";
    }

    void cycleReplyMode(bool forward)
    {
        configuration();
        saved.replies = static_cast<ReplyMode>((int(saved.replies) + (forward ? 1 : 2)) % 3);
        if (!persist()) status = "Reply mode changed for this game session";
    }

    static void stop(bool forgetRelationship = true)
    {
        Voice::setSession(0);
        generation = 0;
        micLineWanted = false;
        if (forgetRelationship || request == Request::Relationship) { relationship = -1; relationshipRequested = false; }
        http.cancel();
        request = Request::None;
        hiddenCaption.clear();
        draft.clear();
        submitted.clear();
    }

    void connectCompanion(std::string host, std::string key)
    {
        configuration();
        stop();
        sockaddr_in address{};
        if (!endpoint(host, address) || !validKey(key))
        {
            status = "Enter the desktop IPv4 address and numeric key.";
            return;
        }
        pending = {std::move(host), std::move(key), true};
        keyRejected = false;
        status = "Connecting...";
        request = Request::Pair;
        http.start(pending, "/v1/status", nullptr, {}, 8192);
    }

    void pollConnectionTest()
    {
        if (request != Request::Pair) return;
        http.poll();
        if (!http.status) return;
        const auto response = http.take();
        if (http.status == 200 && response.size() == 2 && response[0] == 'O' && response[1] == 'K')
        {
            pending.replies = saved.replies;
            pending.actions = saved.actions;
            pending.clientTag = http.clientTag;
            saved = pending;
            probeSchedule.healthy(Clock::now());
            status = persist() ? "Connected to PSReal" : "Connected for this game session";
        }
        else
        {
            const bool denied = http.status == 401 || http.status == 403;
            keyRejected = denied && pending.key == saved.key && pending.host == saved.host;
            status = denied ? "Pairing key rejected" : "Companion unavailable";
            probeSchedule.failed(Clock::now());
        }
        request = Request::None;
    }

    // Called on the main thread during ordinary play. All traffic shares the same socket owner.
    void pollCompanion()
    {
        if (!configuration().enabled || keyRejected) return;
        if (request == Request::ReconnectProbe)
        {
            http.poll();
            if (http.status == 0) return;
            const auto reply = http.take();
            const bool ready = http.status == 200 && reply.size() == 2 && reply[0] == 'O' && reply[1] == 'K';
            noteConnection(ready ? 200 : (http.status == 401 || http.status == 403 ? http.status : -1));
            request = Request::None;
            return;
        }
        if (request != Request::None || Clock::now() < probeSchedule.next) return;
        request = Request::ReconnectProbe;
        http.start(saved, "/v1/status", nullptr, {}, 16, 4);
    }

    void leaveSettings()
    {
        if (request == Request::Pair)
        {
            stop();
            status = "Connection test cancelled";
        }
    }

    void disconnectCompanion()
    {
        configuration();
        stop();
        saved.enabled = false;
        keyRejected = false;
        probeSchedule = {};
        status = persist() ? "Disabled" : "Disabled for this game session";
    }

    // Constrain JSON strings on Unicode boundaries, preserving UTF-8 in names and subtitles.
    static std::string clip(std::string_view value, size_t bytes)
    {
        size_t n = std::min(value.size(), bytes);
        while (n < value.size() && n && (static_cast<unsigned char>(value[n]) & 0xc0) == 0x80) --n;
        return std::string(value.substr(0, n));
    }

    static std::string quote(std::string_view value)
    {
        std::string json = "\"";
        for (unsigned char c : value)
        {
            if (c == '"' || c == '\\') json += '\\';
            if (c >= 32) json += char(c);
            else json += ' ';
        }
        return json + '"';
    }

    static void remember(std::string_view text)
    {
        if (!configuration().enabled || text.empty()) return;
        // Expanded greetings can contain %PCName. Do not disclose that name as learned NPC knowledge.
        const auto player = MWMechanics::getPlayer();
        auto name = player.getClass().getName(player);
        std::string line = clip(text, 350);
        if (!name.empty())
        {
            std::size_t pos = 0;
            while ((pos = line.find(name, pos)) != std::string::npos)
            {
                line.replace(pos, name.size(), "traveler");
                pos += 8;
            }
        }
        if (stockLines.size() == 4) stockLines.erase(stockLines.begin());
        stockLines.push_back(std::move(line));
    }

    static void startDialogue(const MWWorld::Ptr& actor)
    {
        greetingShown = false;
        lastTitle = -1;
        actionActor.clear();
        offeredActions = {};
        deliveryReceipt.clear();
        if (configuration().enabled && actor.getType() == ESM::NPC::sRecordId)
        {
            observeLifecycleActor(actor);
            if (configuration().actions) deliveryReceipt = deliverCollection(actor);
        }
        previouslyMet = actor.getClass().getCreatureStats(actor).hasTalkedToPlayer();
        stockLines.clear();
    }

    static std::string profile()
    {
        return lifecycleFamily();
    }

    static std::string instanceId(const MWWorld::Ptr& actor)
    {
        const auto ref = actor.getCellRef().getRefNum();
        return clip(std::string(actor.get<ESM::NPC>()->mBase->mId.toString()) + "@"
            + std::to_string(ref.mContentFile) + "." + std::to_string(ref.mIndex), 150);
    }

    // Claude (v4.67): the companion's relationship score becomes the NPC's real disposition. Before this it was only
    // shown on the dialogue bar ("PSReal NN/100") while barter prices, persuasion, services and greetings kept using the
    // game's own value. The NPC's base disposition is moved so the game's (clamped) derived disposition equals the score;
    // the dialogue manager treats that as a script change, so persuasion and haggling in the same talk stack on top.
    static void applyRelationship(const MWWorld::Ptr& actor, int score)
    {
        if (score < 0 || score > 100 || actor.isEmpty() || actor.getType() != ESM::NPC::sRecordId)
            return;
        const auto& mechanics = MWBase::Environment::get().getMechanicsManager();
        if (mechanics->getDerivedDisposition(actor) == score)
            return;
        auto& stats = actor.getClass().getNpcStats(actor);
        const int before = stats.getBaseDisposition();
        stats.setBaseDisposition(before + score - mechanics->getDerivedDisposition(actor, false));
        Log(Debug::Info) << "OPENMW_PS3_PSREAL_DISPOSITION npc=" << actor.getCellRef().getRefId() << " score=" << score
                         << " base_before=" << before << " base_after=" << stats.getBaseDisposition()
                         << " derived=" << mechanics->getDerivedDisposition(actor);
    }

    static void fetchRelationship(const MWWorld::Ptr& actor)
    {
        const auto player = profile();
        const auto disposition = MWBase::Environment::get().getMechanicsManager()->getDerivedDisposition(actor);
        const auto body = "{\"recognition\":true,\"npc\":{\"id\":" + quote(instanceId(actor)) + ",\"disposition\":"
            + std::to_string(disposition) + "}" + (player.empty() ? "" : ",\"player_id\":" + quote(player)) + "}";
        relationshipRequested = true;
        request = Request::Relationship;
        http.start(saved, "/v1/relationship", "application/json", {body.begin(), body.end()}, 512, 6);
    }

    static void context(const MWWorld::Ptr& actor, const std::list<std::string>& keywords)
    {
        auto& env = MWBase::Environment::get();
        const auto& base = *actor.get<ESM::NPC>()->mBase;
        const std::string baseId(base.mId.toString());
        actorName = clip(actor.getClass().getName(actor), 160);
        const auto location = clip(env.getWorld()->getCellName(actor.getCell()), 160);
        const auto city = Misc::StringUtils::lowerCase(location.substr(0, location.find(',')));
        std::string background, knowledge;
        unsigned snippets = 0;
        for (const auto& topic : keywords)
        {
            const auto topicId = Misc::StringUtils::lowerCase(topic);
            const bool bio = topicId == "background" || topicId == "my background" || topicId == "my trade";
            const bool lore = topicId == "local lore" || topicId == "latest rumors" || topicId == "little advice"
                || topicId == "morrowind lore" || topicId == city;
            if ((!bio || background.size() >= 440) && (!lore || snippets >= 5)) continue;
            const auto* record = env.getESMStore()->get<ESM::Dialogue>().search(ESM::RefId::stringRefId(topicId));
            if (!record) continue;
            const auto* info = MWDialogue::Filter(actor, -1, previouslyMet).search(*record, false).second;
            if (!info) continue;
            const auto raw = Misc::StringUtils::lowerCase(info->mResponse);
            if (raw.find("%pc") != std::string::npos || raw.find("^pc") != std::string::npos) continue;
            MWScript::InterpreterContext formatter(&actor.getRefData().getLocals(), actor);
            const auto response = Interpreter::fixDefinesDialog(info->mResponse, formatter);
            if (bio)
            {
                if (!background.empty()) background += " ";
                background += clip(response, 400);
            }
            else
            {
                if (snippets++) knowledge += ',';
                knowledge += "{\"topic\":" + quote(topic) + ",\"text\":" + quote(clip(response, 280)) + "}";
            }
        }
        actorJson = "{\"id\":" + quote(instanceId(actor)) + ",\"base_id\":" + quote(clip(baseId, 120))
                  + ",\"name\":" + quote(actorName) + ",\"race\":" + quote(base.mRace.toString())
                  + ",\"sex\":" + quote(base.isMale() ? "male" : "female")
                  + ",\"profession\":" + quote(base.mClass.toString()) + ",\"faction\":" + quote(base.mFaction.toString())
                  + ",\"location\":" + quote(location) + ",\"knowledge\":[" + knowledge + "]"
                  + ",\"background\":" + quote(clip(background, 440)) + ",\"rank\":" + std::to_string(base.getFactionRank()) + ",\"disposition\":" +
                    std::to_string(env.getMechanicsManager()->getDerivedDisposition(actor)) + ",\"topics\":[";
        int written = 0;
        for (const auto& topic : keywords)
        {
            if (written) actorJson += ',';
            actorJson += quote(clip(topic, 90));
            if (++written >= 160) break;
        }
        actorJson += "],\"dialogue\":[";
        for (size_t i = 0; i < stockLines.size(); ++i) actorJson += (i ? "," : "") + quote(stockLines[i]);
        actorJson += "]}";
        playerId = profile();
        const auto stamp = std::chrono::system_clock::now().time_since_epoch();
        turnId = "ps3-" + std::to_string(std::chrono::duration_cast<std::chrono::microseconds>(stamp).count()) +
                 "-" + std::to_string(++sequence);
    }

    static bool titleChanged(std::string& title, const MWWorld::Ptr& actor)
    {
        const int next = generation ? (http.reconnecting() ? -2 : static_cast<int>(request) + 1) : 0;
        if (lastTitle == next) return false;
        lastTitle = next;
        title = actor.getClass().getName(actor);
        if (generation)
        {
            if (http.waitingForSlot()) title += " - Busy, retrying...";
            else if (http.reconnecting()) title += " - Reconnecting...";
            else if (request == Request::Transcribe) title += " - Transcribing...";
            else if (request == Request::Reply) title += " - Thinking...";
            else if (request == Request::ActionClaim) title += " - Checking agreement...";
            else if (request == Request::Audio) title += " - Preparing voice...";
            else title += " - PSReal";
        }
        return true;
    }

    // An introduction is between two identified people present together.
    // Do not send a directory of the player's other conversations.
    static std::string contacts(const std::string& text, const MWWorld::Ptr& actor)
    {
        auto query=text;
        for (auto& c:query) if(c>='A' && c<='Z') c+=('a'-'A');
        if (query.find("introduc")==std::string::npos && query.find("acquaint")==std::string::npos
            && query.find("who do you know")==std::string::npos) return {};
        auto& env=MWBase::Environment::get();
        std::vector<MWWorld::Ptr> people;
        env.getMechanicsManager()->getActorsInRange(actor.getRefData().getPosition().asVec3(),800.f,people);
        std::string result=",\"contacts\":[";
        unsigned count=0;
        const auto guild=actor.get<ESM::NPC>()->mBase->mFaction;
        for (const auto& p : people)
        {
            if (p==actor || p==MWMechanics::getPlayer() || p.getType()!=ESM::NPC::sRecordId
                || p.getCell()!=actor.getCell() || !p.getRefData().isEnabled() || p.getCellRef().getCount()<=0)
                continue;
            const auto& stats=p.getClass().getCreatureStats(p);
            if (stats.isDead() || stats.getKnockedDown() || stats.getAiSequence().isInCombat()
                || !env.getWorld()->getLOS(actor,p)) continue;
            std::string name(p.getClass().getName(p));
            if (name.empty() || name.size()>100 || instanceId(p).size()>=150) continue;
            if (++count>16) return ",\"contacts\":[],\"crowded\":true";
            if (count>1) result+=',';
            result+="{\"id\":"+quote(instanceId(p))+",\"name\":"+quote(name)+",\"guild\":"
                +(!guild.empty() && p.get<ESM::NPC>()->mBase->mFaction==guild ? "true" : "false")+"}";
        }
        return result+"]";
    }

    static void sendText(const std::string& text, const MWWorld::Ptr& actor)
    {
        const auto target = instanceId(actor);
        submitted = text;
        const int slot = actionActor == target && Actions::confirming(text) ? offeredActions.slot : Actions::requestedSlot(text);
        actionActor = target;
        offeredActions = {};
        proposedAction = {};
        actionContext.clear();
        if (configuration().actions)
        {
            offeredActions = Actions::options(actor, slot);
            actionContext = ",\"action_context\":{\"available\":[";
            bool first = true;
            for (const auto& type : Actions::Types)
            {
                if (!(offeredActions.mask & type.kind)) continue;
                if (!first) actionContext += ',';
                first = false;
                actionContext += quote(type.name);
            }
            actionContext += "],\"gold\":" + std::to_string(offeredActions.playerGold) + ",\"npc_gold\":"
                + std::to_string(offeredActions.npcGold) + ",\"outer_item\":" + quote(clip(offeredActions.gear, 160))
                + ",\"outer_id\":" + quote(clip(offeredActions.item.toString(), 150))
                + ",\"mission_status\":" + quote(clip(missionStatus(actor), 350));
            if (offeredActions.mask & Actions::GuardCommand)
                actionContext += guardContext(actor);
            if (offeredActions.services.repair)
                actionContext += ",\"repair_id\":" + quote(offeredActions.services.armorKey)
                    + ",\"repair_name\":" + quote(clip(offeredActions.services.armorName, 160));
            if (!offeredActions.resources.empty())
            {
                actionContext += ",\"resources\":[";
                bool comma = false;
                for (const auto& site : offeredActions.resources)
                {
                    if (comma) actionContext += ',';
                    comma = true;
                    actionContext += "{\"id\":" + quote(site.id) + ",\"name\":" + quote(clip(site.name, 160))
                        + ",\"quantity\":" + std::to_string(site.available) + "}";
                }
                actionContext += ']';
            }
            actionContext += contacts(text,actor);
            actionContext += '}';
        }

        const std::string json = "{\"turn_id\":" + quote(turnId) + ",\"npc\":" + actorJson +
            (playerId.empty() ? "" : ",\"player_id\":" + quote(playerId)) + actionContext + ",\"text\":" + quote(text) + "}";
        request = Request::Reply;
        http.start(saved, "/v1/turn", "application/json", {json.begin(), json.end()}, 8192);
    }

    static bool beginAction(MWGui::DialogueWindow& window, const MWWorld::Ptr& actor)
    {
        if (http.action.empty() || !configuration().actions || actionActor != instanceId(actor)) return false;
        proposedAction = Actions::parse(http.action);
        if (!Actions::allowed(proposedAction, offeredActions) || !Actions::allowed(proposedAction, Actions::options(actor, offeredActions.slot)))
        {
            window.addMessageBox("PSReal: the offered terms cannot be fulfilled.");
            return false;
        }
        const std::string body = "{\"turn_id\":" + quote(turnId) + ",\"npc\":{\"id\":" + quote(actionActor)
            + "},\"kind\":" + quote(proposedAction.name) + ",\"gold\":" + std::to_string(proposedAction.gold)
            + (proposedAction.kind == Actions::GuardCommand ? ",\"order\":" + quote(proposedAction.resource) : "")
            + (proposedAction.kind == Actions::Gather ? ",\"resource_id\":" + quote(proposedAction.resource)
                + ",\"quantity\":" + std::to_string(proposedAction.quantity) : "")
            + (playerId.empty() ? "" : ",\"player_id\":" + quote(playerId)) + "}";
        request = Request::ActionClaim;
        http.start(saved, "/v1/action/claim", "application/json", {body.begin(), body.end()}, 16, 7);
        return true;
    }

    static void finishAction(MWGui::DialogueWindow& window, const MWWorld::Ptr& actor, const std::string& claim)
    {
        if (claim != "APPLY" || !configuration().actions || actionActor != instanceId(actor) || playerId != profile())
        {
            window.addMessageBox(claim == "USED" ? "PSReal: this agreement was already claimed."
                : "PSReal: the agreement could not be confirmed.");
            return;
        }
        try
        {
            updateGuardTopics = true;
            window.addMessageBox(Actions::apply(actor, proposedAction, offeredActions, turnId));
        }
        catch (const std::exception&) { window.addMessageBox("PSReal: the action could not be completed."); }
    }

    static bool requestReplyAudio()
    {
        if (turnMode == ReplyMode::TextOnly) return false;
        request = Request::Audio;
        http.start(saved, "/v1/audio/" + turnId, nullptr, {}, Voice::Header + Voice::MaxReply * 2);
        return true;
    }

    static void accept(MyGUI::EditBox* edit)
    {
        draft = edit->getCaption().asUTF8();
        editing = false;
        MWBase::Environment::get().getWindowManager()->setKeyFocusWidget(nullptr);
        edit->setVisible(false);
    }

    static bool layoutInput(MyGUI::Widget* window, MyGUI::Widget* viewport, MyGUI::Widget* scroll)
    {
        auto* line = window->findWidget("PSRealMicStatus");
        if (!editing && !reservedHeight && !micLineWanted && !(line && line->getVisible())) return false;
        auto* edit = window->findWidget("PSRealUtterance");
        if (edit && editing && !configuration().enabled)
        {
            MWBase::Environment::get().getWindowManager()->setKeyFocusWidget(nullptr);
            edit->setVisible(false);
            editing = false;
        }
        const bool typing = editing && edit && edit->getVisible();
        if (micLineWanted && !line)
        {
            auto* text = window->createWidget<MyGUI::TextBox>("SandText", 0, 0, 1, 1,
                MyGUI::Align::Default, "PSRealMicStatus");
            text->setNeedMouseFocus(false);
            text->setNeedKeyFocus(false);
            text->setTextAlign(MyGUI::Align::Left | MyGUI::Align::VCenter);
            micDefaultColour = text->getTextColour();
            line = text;
        }
        const bool showLine = micLineWanted && line;
        constexpr int inputHeight = 34, lineHeight = 24;
        const int wanted = (typing ? inputHeight : 0) + (showLine ? lineHeight : 0);
        const bool changed = wanted != reservedHeight;
        if (changed)
        {
            const auto delta = MyGUI::IntSize(0, reservedHeight - wanted);
            viewport->setSize(viewport->getSize() + delta);
            scroll->setSize(scroll->getSize() + delta);
            reservedHeight = wanted;
        }
        const auto rect = viewport->getCoord();
        int top = rect.top + rect.height;
        if (line)
        {
            if (line->getVisible() != showLine) line->setVisible(showLine);
            if (showLine)
            {
                auto* text = line->castType<MyGUI::TextBox>();
                const MyGUI::IntCoord target(rect.left + 4, top + 2, std::max(1, rect.width - 4), lineHeight - 2);
                if (text->getCoord() != target) text->setCoord(target);
                if (appliedMicWidget != text || appliedMicLine != micLine)
                {
                    text->setCaption(micLine);
                    appliedMicLine = micLine;
                    appliedMicWidget = text;
                }
                const MyGUI::Colour colour = micTone == 1 ? MyGUI::Colour(0.45f, 1.f, 0.45f)
                    : micTone == 2 ? MyGUI::Colour(1.f, 0.55f, 0.35f) : micDefaultColour;
                if (text->getTextColour() != colour) text->setTextColour(colour);
                top += lineHeight;
            }
        }
        if (typing)
        {
            const MyGUI::IntCoord target(rect.left, top + 4, rect.width, inputHeight - 4);
            if (edit->getCoord() != target) edit->setCoord(target);
        }
        return changed;
    }

    // The NPC speak button of Options > Audio > Microphone (SpeakButtons.hpp), nullptr when unassigned.
    static const char* talkButtonName()
    {
        namespace Speak = OpenMWPS3::Real::Speak;
        return Speak::name(OpenMWPS3::Input::gameplayConfigurationStorage().configuration.profile, Speak::Role::Npc);
    }

    static void watchMicEvents()
    {
        seenMemoryFailures = Voice::state.memoryFailures.load(std::memory_order_relaxed);
        seenTooShort = Voice::state.tooShort.load(std::memory_order_relaxed);
        micNotice.clear();
        nextMicLine = {};
    }

    static void updateMicLine(const MWWorld::Ptr& actor)
    {
        namespace Mic = OpenMWPS3::Audio::Mic;
        const auto now = Clock::now();
        const auto settings = Mic::settings();
        const bool buttonMode = settings.mode == Mic::Mode::PushToTalk || settings.mode == Mic::Mode::Toggle;
        const auto memory = Voice::state.memoryFailures.load(std::memory_order_relaxed);
        const auto shortOnes = Voice::state.tooShort.load(std::memory_order_relaxed);
        if (memory != seenMemoryFailures)
        {
            seenMemoryFailures = memory;
            micNotice = "Not enough free memory to record that. Try again, or type.";
            micNoticeTone = 2;
            micNoticeUntil = now + std::chrono::seconds(5);
            nextMicLine = {};
        }
        if (shortOnes != seenTooShort)
        {
            seenTooShort = shortOnes;
            if (buttonMode)
            {
                micNotice = "Too short. Keep holding while you speak.";
                if (settings.mode == Mic::Mode::Toggle) micNotice = "Too short. Speak before you press again.";
                micNoticeTone = 2;
                micNoticeUntil = now + std::chrono::seconds(3);
                nextMicLine = {};
            }
        }
        if (now < nextMicLine) return;
        nextMicLine = now + std::chrono::milliseconds(100);
        micLineWanted = true;
        micTone = 0;
        const std::string name(actor.getClass().getName(actor));
        if (http.waitingForSlot()) { micLine = "PSReal is busy. Retrying..."; micTone = 2; return; }
        if (http.reconnecting()) { micLine = "Reconnecting to PSReal..."; micTone = 2; return; }
        switch (request)
        {
            case Request::Transcribe: micLine = "Mic off. Sending what you said..."; return;
            case Request::Reply: micLine = "Mic off. " + name + " is thinking..."; return;
            case Request::ActionClaim: micLine = "Mic off. Checking the agreement..."; return;
            case Request::Audio: micLine = "Mic off. Preparing " + name + "'s voice..."; return;
            default: break;
        }
        if (Voice::isPlaying()) { micLine = "Mic off while " + name + " speaks."; return; }
        if (!micNotice.empty() && now < micNoticeUntil) { micLine = micNotice; micTone = micNoticeTone; return; }
        if (settings.mode == Mic::Mode::Off)
        {
            micLine = "Microphone off (Options > Audio > Microphone). You can type instead.";
            return;
        }
        switch (static_cast<Mic::State>(Mic::shared.state.load(std::memory_order_acquire)))
        {
            case Mic::State::Ready: break;
            case Mic::State::NoDevice: micLine = "No microphone found. Check the PS3 Audio Device Settings."; micTone = 2; return;
            case Mic::State::NoModule:
            case Mic::State::Failed: micLine = "Microphone unavailable. See Options > Audio > Microphone."; micTone = 2; return;
            default: micLine = "Microphone starting..."; return;
        }
        const char* button = talkButtonName();
        if (buttonMode && !button)
        {
            micLine = "No NPC speak button. Assign one in Options > Audio > Microphone.";
            micTone = 2;
            return;
        }
        const bool live = Mic::shared.transmitting.load(std::memory_order_acquire);
        if (!live)
        {
            micLine = settings.mode == Mic::Mode::PushToTalk ? std::string("Mic off. Hold ") + button + " to talk."
                : settings.mode == Mic::Mode::Toggle ? std::string("Mic off. Press ") + button + " to talk."
                : std::string("Mic ready. Start speaking.");
            return;
        }
        const unsigned level = std::min(1000U, unsigned(Mic::shared.level.load(std::memory_order_acquire)));
        const unsigned bars = (level + 99U) / 100U;
        const unsigned seconds = Voice::state.recordedSamples.load(std::memory_order_relaxed) / Voice::Rate;
        micLine = "MIC ON  [" + std::string(bars, '|') + std::string(10U - bars, '.') + "]  "
            + std::to_string(seconds) + "/" + std::to_string(Voice::MaxInput / Voice::Rate) + " s  ";
        micLine += settings.mode == Mic::Mode::PushToTalk ? std::string("Release ") + button + " to send."
            : settings.mode == Mic::Mode::Toggle ? std::string("Press ") + button + " again to send."
            : std::string("Listening...");
        micTone = 1;
    }

    static void type(MyGUI::Widget* window)
    {
        if (request != Request::None && request != Request::Relationship && request != Request::ReconnectProbe) return;
        auto* found = window->findWidget("PSRealUtterance");
        auto* box = found ? found->castType<MyGUI::EditBox>() : nullptr;
        if (!box)
        {
            box = window->createWidget<MyGUI::EditBox>("MW_TextEdit", 0, 0, 1, 1,
                MyGUI::Align::Default, "PSRealUtterance");
            box->setMaxTextLength(1200);
            box->eventEditSelectAccept += MyGUI::newDelegate(accept);
        }
        else if (box->getVisible() && !box->getCaption().empty()) { accept(box); return; }
        box->setCaption(submitted);
        editing = true;
        box->setVisible(true);
        MWBase::Environment::get().getWindowManager()->setKeyFocusWidget(box);
    }

    static void closeDialogue(MyGUI::Widget* window)
    {
        editing = false;
        if (auto* box = window->findWidget("PSRealUtterance"))
        {
            if (MyGUI::InputManager::getInstance().getKeyFocusWidget() == box)
                MWBase::Environment::get().getWindowManager()->setKeyFocusWidget(nullptr);
            box->setVisible(false);
        }
        stop();
    }

    static void revealFallback(MWGui::DialogueWindow& window)
    {
        if (!hiddenCaption.empty())
        {
            window.addMessageBox(hiddenCaption);
            hiddenCaption.clear();
        }
    }

    static void frame(MWGui::DialogueWindow& window, const MWWorld::Ptr& actor, const std::list<std::string>& topics, bool active, bool eligible)
    {
        if (!configuration().enabled || actor.getType() != ESM::NPC::sRecordId)
        {
            if (generation) stop();
            return;
        }
        if (active && !deliveryReceipt.empty())
        {
            window.addMessageBox(deliveryReceipt);
            deliveryReceipt.clear();
        }
        if (request == Request::Pair) return;
        if (!lifecycleReady(actor))
        {
            if (generation) stop();
            return;
        }
        if (request == Request::ReconnectProbe)
        {
            // A new dialogue or utterance has priority over a background health check.
            if (!active || (relationshipRequested && draft.empty())) return;
            http.cancel();
            request = Request::None;
            probeSchedule.next = Clock::now() + std::chrono::seconds(30);
        }
        if (keyRejected)
        {
            relationship = -2;
            if (generation) stop(false);
            return;
        }
        if (active && !relationshipRequested && request == Request::None) fetchRelationship(actor);
        if (request == Request::Relationship)
        {
            http.poll();
            if (http.status)
            {
                const auto body = http.take();
                const std::string response(body.begin(), body.end());
                const auto split = response.find('\n');
                const int score = http.status == 200 ? parseDisposition(response.substr(0, split)) : -1;
                noteConnection(http.status);
                relationship = score < 0 ? -2 : score;
                applyRelationship(actor, relationship);
                if (!greetingShown && score >= 0 && active && eligible && split != std::string::npos)
                    window.addMessageBox(std::string(actor.getClass().getName(actor)) + ": " + response.substr(split + 1));
                if (score >= 0) greetingShown = true;
                request = Request::None;
            }
        }
        if (!active || !eligible)
        {
            if (generation) stop(false);
            return;
        }
        if (!generation)
        {
            generation = ++sequence;
            Voice::setSession(generation);
            Voice::setListening(true);
            watchMicEvents();
        }
        updateMicLine(actor);
        if (request == Request::Relationship) return;
        if (Voice::takePlaybackFailure(generation)) revealFallback(window);
        if (request == Request::None)
        {
            if (Voice::isPlaying()) return;
            Bytes audio;
            if (draft.empty() && !Voice::takeUtterance(generation, audio)) return;
            Voice::setListening(false);
            hiddenCaption.clear();
            turnMode = saved.replies;
            context(actor, topics);
            if (!draft.empty())
            {
                window.addMessageBox("You: " + draft);
                sendText(draft, actor);
                draft.clear();
            }
            else
            {
                request = Request::Transcribe;
                http.start(saved, "/v1/transcribe", "audio/wav", std::move(audio), 4096);
            }
            return;
        }
        http.poll();
        if (!http.status) return;
        const auto phase = request;
        request = Request::None;
        if (http.status != Http::OutOfMemory) noteConnection(http.status);
        auto data = http.take();
        if (phase == Request::ActionClaim)
        {
            const bool share = proposedAction.kind == Actions::GuardCommand && proposedAction.resource == "share";
            if (share) revealFallback(window);
            finishAction(window, actor, http.status == 200 ? std::string(data.begin(), data.end()) : std::string());
            proposedAction = {};
            if (!share && requestReplyAudio()) return;
        }
        else if (http.status != 200)
        {
            if (phase == Request::Audio) revealFallback(window);
            else window.addMessageBox(http.status == Http::OutOfMemory
                ? "PSReal: not enough free memory for this turn. Try again, or use a shorter phrase."
                : http.status == 401 || http.status == 403
                ? "PSReal: check the pairing key in Options."
                : http.status == 409 ? "PSReal: the paired profile changed. Reconnect in Options."
                : phase == Request::Reply && http.status == 429 ? "PSReal is busy. Open Type a message to retry."
                : phase == Request::Reply && http.status == 503 ? "PSReal could not finish the reply. Check the desktop. Type a message keeps your words."
                : "PSReal: companion could not complete this turn.");
        }
        else if (phase == Request::Audio)
        {
            if (!Voice::playReply(generation, std::move(data))) revealFallback(window);
        }
        else
        {
            const std::string text(data.begin(), data.end());
            if (text.empty()) window.addMessageBox("PSReal: no speech or reply received.");
            else if (phase == Request::Transcribe)
            {
                window.addMessageBox("You: " + text);
                sendText(text, actor);
                return;
            }
            else if (phase == Request::Reply)
            {
                submitted.clear();
                if (http.disposition >= 0)
                {
                    relationship = http.disposition;
                    applyRelationship(actor, relationship);
                }
                else relationshipRequested = false;
                const std::string caption = actorName + ": " + text;
                if (turnMode == ReplyMode::VoiceOnly) hiddenCaption = caption;
                else window.addMessageBox(caption);
                if (beginAction(window, actor) || requestReplyAudio()) return;
            }
        }
        Voice::setListening(true);
    }
}
