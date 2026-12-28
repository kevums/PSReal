#pragma once

#include <string>

namespace OpenMWPS3::Real
{
    enum class ReplyMode { TextAndVoice, TextOnly, VoiceOnly };

    struct Configuration
    {
        std::string host;
        std::string key;
        bool enabled = false;
        ReplyMode replies = ReplyMode::TextAndVoice;
        bool actions = false;
        std::string clientTag{};
    };

    const Configuration& configuration();
    const std::string& connectionStatus();
    const std::string& lifecycleClient();
    void connectCompanion(std::string host, std::string key);
    void disconnectCompanion();
    void cycleReplyMode(bool forward);
    void toggleActions();
    void pollConnectionTest();
    void pollCompanion();
    void leaveSettings();
}
