#pragma once

#include <platform/ps3/real/Configuration.hpp>
#include <platform/ps3/real/VoiceGain.hpp>
#include <MyGUI_Button.h>
#include <MyGUI_EditBox.h>
#include <MyGUI_InputManager.h>
#include <MyGUI_TabControl.h>
#include <MyGUI_TabItem.h>
extern "C" unsigned SDL_GetTicks(void);

namespace OpenMWPS3::Real { std::string recallGuards(); }

namespace OpenMWPS3::Real::SettingsView
{
    inline constexpr const char* Label = "PSReal";
    inline void create(MyGUI::TabControl* tabs)
    {
        tabs->addItem(Label)->setUserString("PSRealPage", Label);
    }

    inline MyGUI::EditBox* field(MyGUI::Widget* tab, const char* name)
    {
        return tab->findWidget(name)->castType<MyGUI::EditBox>();
    }

    inline void connect(MyGUI::Widget* sender)
    {
        auto* tab = sender->getParent();
        connectCompanion(field(tab, "RealHost")->getCaption().asUTF8(),
                         field(tab, "RealKey")->getCaption().asUTF8());
    }

    inline void toggleActionSetting(MyGUI::Widget*) { toggleActions(); }

    inline void nextReplyMode(MyGUI::Widget*) { cycleReplyMode(true); }

    inline const char* replyModeCaption()
    {
        switch (configuration().replies)
        {
            case ReplyMode::TextOnly: return "Replies - Text only (D-pad)";
            case ReplyMode::VoiceOnly: return "Replies - Voice only (D-pad)";
            default: return "Replies - Text + voice (D-pad)";
        }
    }

    // v4.94
    inline void toggleDistance(MyGUI::Widget*) { VoiceGain::toggle(VoiceGain::Distance); }
    inline void toggleEven(MyGUI::Widget*) { VoiceGain::toggle(VoiceGain::Even); }

    inline void disconnect(MyGUI::Widget*) { disconnectCompanion(); }

    inline unsigned confirmAt{}, resultAt{};
    inline std::string result;
    inline void recall(MyGUI::Widget*)
    {
        auto now=SDL_GetTicks();
        if (!confirmAt || now-confirmAt>=8000u)
        {
            confirmAt=now;
            return;
        }
        confirmAt=0;
        result=recallGuards();
        resultAt=SDL_GetTicks();
    }

    inline MyGUI::TabItem* selected(MyGUI::TabControl* tabs)
    {
        auto* page = tabs->getItemSelected();
        return page && page->getUserString("PSRealPage") == Label ? page : nullptr;
    }

    inline void refresh(MyGUI::TabControl* tabs)
    {
        pollConnectionTest();
        auto* tab = selected(tabs);
        if (!tab) { confirmAt=0; return; }
        if (!tab->getChildCount())
        {
            auto text = [&](const char* caption, int y, const char* name) {
                auto* widget = tab->createWidget<MyGUI::TextBox>("SandText", 12, y, 390, 23, MyGUI::Align::Default, name);
                widget->setCaption(caption);
                return widget;
            };
            auto edit = [&](const char* name, int y, const std::string& value, unsigned max) {
                auto* widget = tab->createWidget<MyGUI::EditBox>("MW_TextEdit", 12, y, 265, 28, MyGUI::Align::Default, name);
                widget->setMaxTextLength(max);
                widget->setCaption(value);
                return widget;
            };
            text("Desktop IPv4 address (Square)", 6, "RealHostLabel");
            edit("RealHost", 31, configuration().host, 21);
            text("Pairing key (Triangle)", 66, "RealKeyLabel");
            edit("RealKey", 91, configuration().key, 32)->setEditPassword(true);
            auto* pair = tab->createWidget<MyGUI::Button>("MW_Button", 12, 127, 183, 29, MyGUI::Align::Default, "RealConnect");
            pair->setCaption("Connect (Cross)");
            pair->eventMouseButtonClick += MyGUI::newDelegate(connect);
            auto* off = tab->createWidget<MyGUI::Button>("MW_Button", 200, 127, 170, 29, MyGUI::Align::Default, "RealDisconnect");
            off->setCaption("Disable (Select)");
            off->eventMouseButtonClick += MyGUI::newDelegate(disconnect);
            auto* replies = tab->createWidget<MyGUI::Button>("MW_Button", 12, 162, 358, 29, MyGUI::Align::Default, "RealReplies");
            replies->eventMouseButtonClick += MyGUI::newDelegate(nextReplyMode);
            auto* actions = tab->createWidget<MyGUI::Button>("MW_Button", 12, 197, 358, 29, MyGUI::Align::Default, "RealActions");
            actions->eventMouseButtonClick += MyGUI::newDelegate(toggleActionSetting);
            auto* rescue = tab->createWidget<MyGUI::Button>("MW_Button", 12, 232, 358, 29, MyGUI::Align::Default, "RealRecall");
            rescue->eventMouseButtonClick += MyGUI::newDelegate(recall);
            auto help = [](MyGUI::Widget* widget, const char* caption) {
                widget->setUserString("ToolTipType", "Layout");
                widget->setUserString("ToolTipLayout", "TextToolTip");
                widget->setUserString("Caption_Text", caption);
            };
            auto* distance = tab->createWidget<MyGUI::Button>("MW_Button", 12, 267, 177, 29, MyGUI::Align::Default, "RealDistance");
            distance->eventMouseButtonClick += MyGUI::newDelegate(toggleDistance);
            help(distance, "AI voices get quieter with distance and come from the speaker's side, like the game's own voices. "
                "The Master and Voice volume sliders then count for them too, so close voices are quieter than before.");
            auto* even = tab->createWidget<MyGUI::Button>("MW_Button", 193, 267, 177, 29, MyGUI::Align::Default, "RealEven");
            even->eventMouseButtonClick += MyGUI::newDelegate(toggleEven);
            help(even, "The companion brings every AI voice to the same loudness before it is sent. Needs the companion of v4.94.");
            confirmAt=0;
            text("", 303, "RealStatus");
        }
        auto* replies = tab->findWidget("RealReplies")->castType<MyGUI::Button>();
        const auto* caption = replyModeCaption();
        if (replies->getCaption() != caption) replies->setCaption(caption);
        auto* actions = tab->findWidget("RealActions")->castType<MyGUI::Button>();
        const char* setting = configuration().actions ? "NPC actions - On (Up/Down)" : "NPC actions - Off (Up/Down)";
        if (actions->getCaption() != setting) actions->setCaption(setting);
        const auto option = [&](const char* name, const char* on, const char* off, unsigned bit) {
            auto* widget = tab->findWidget(name)->castType<MyGUI::Button>();
            const char* text = VoiceGain::has(bit) ? on : off;
            if (widget->getCaption() != text) widget->setCaption(text);
        };
        option("RealDistance", "Voice distance - On", "Voice distance - Off", VoiceGain::Distance);
        option("RealEven", "Even voices - On", "Even voices - Off", VoiceGain::Even);
        auto* status = tab->findWidget("RealStatus")->castType<MyGUI::TextBox>();
        const auto now=SDL_GetTicks();
        auto* rescue=tab->findWidget("RealRecall")->castType<MyGUI::Button>();
        const char* prompt=confirmAt && now-confirmAt<8000u ? "R3 again to recall all and resume follow" : "Recall hired guards (R3)";
        if (rescue->getCaption()!=prompt) rescue->setCaption(prompt);
        const auto& message=resultAt && now-resultAt<12000u ? result : connectionStatus();
        if (status->getCaption()!=message) status->setCaption(message);
    }

    inline bool button(MyGUI::TabControl* tabs, int value)
    {
        auto* tab = selected(tabs);
        if (!tab) return false;
        refresh(tabs);
        if (value == SDL_CONTROLLER_BUTTON_X || value == SDL_CONTROLLER_BUTTON_Y)
            MyGUI::InputManager::getInstance().setKeyFocusWidget(field(tab, value == SDL_CONTROLLER_BUTTON_X ? "RealHost" : "RealKey"));
        else if (value == SDL_CONTROLLER_BUTTON_DPAD_LEFT || value == SDL_CONTROLLER_BUTTON_DPAD_RIGHT)
            cycleReplyMode(value == SDL_CONTROLLER_BUTTON_DPAD_RIGHT);
        else if (value == SDL_CONTROLLER_BUTTON_DPAD_UP || value == SDL_CONTROLLER_BUTTON_DPAD_DOWN) toggleActions();
        else if (value == SDL_CONTROLLER_BUTTON_A)
        {
            // v4.94: the two voice buttons have no pad button of their own, Cross presses the one under the cursor.
            auto* under = MyGUI::InputManager::getInstance().getMouseFocusWidget();
            if (under && under == tab->findWidget("RealDistance")) toggleDistance(under);
            else if (under && under == tab->findWidget("RealEven")) toggleEven(under);
            else connect(tab->findWidget("RealConnect"));
        }
        else if (value == SDL_CONTROLLER_BUTTON_BACK) disconnectCompanion();
        else if (value == SDL_CONTROLLER_BUTTON_RIGHTSTICK) recall(nullptr);
        else return false;
        return true;
    }
}
