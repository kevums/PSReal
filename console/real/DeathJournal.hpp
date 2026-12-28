#pragma once

#include <cstdint>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <tuple>

namespace OpenMWPS3::Real::Deaths
{
    constexpr std::int64_t Day = 86400;
    struct Entry
    {
        std::string id, client, player, npc;
        std::int64_t utc = 0;
        bool acknowledged = false;
    };

    inline std::string hex(const std::string& value)
    {
        constexpr char digits[] = "0123456789abcdef";
        std::string result;
        for (unsigned char c : value) { result += digits[c >> 4]; result += digits[c & 15]; }
        return result;
    }

    inline bool unhex(const std::string& value, std::string& out)
    {
        if (value.empty() || value.size() % 2 || value.size() > 300) return false;
        auto digit = [](char c) { return c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= '0' && c <= '9' ? c - '0' : -1; };
        for (size_t i = 0; i < value.size(); i += 2)
        {
            const int a = digit(value[i]), b = digit(value[i + 1]);
            if (a < 0 || b < 0) return false;
            out += static_cast<char>((a << 4) | b);
        }
        return true;
    }

    // This log survives a crash or reload before the player's next game save.
    // The terminating newline commits a record. A torn final write is ignored.
    class Journal
    {
        std::string mPath;
        bool mRead = false;
        using Actor = std::tuple<std::string,std::string,std::string>;
        std::map<Actor, std::set<std::string>> mActors;
        std::map<std::string, std::set<std::string>> mPending;
        void index(const Entry& e)
        {
            mActors[{e.client, e.player, e.npc}].insert(e.id);
            if (!e.acknowledged) mPending[e.client].insert(e.id);
        }
        void ack(Entry& e) { e.acknowledged = true; mPending[e.client].erase(e.id); }
        bool append(const std::string& line)
        {
            std::ofstream file(mPath, std::ios::binary | std::ios::app);
            file << '\n' << line << '\n';
            file.close();
            return !file.fail();
        }
    public:
        std::map<std::string, Entry> rows;
        explicit Journal(std::string path) : mPath(std::move(path)) {}
        void load()
        {
            if (mRead) return;
            mRead = true;
            std::ifstream file(mPath, std::ios::binary);
            std::string line;
            while (std::getline(file, line) && !file.eof())
            {
                if (line.empty() || line.size() > 700) continue;
                std::istringstream in(line);
                char op;
                Entry e;
                if (!(in >> op >> e.id) || e.id.size() > 100) continue;
                auto known = rows.find(e.id);
                if (op == 'A' && known != rows.end()) { ack(known->second); continue; }
                std::string id, end;
                if (op != 'D' || known != rows.end() || !(in >> e.utc >> e.client >> e.player >> id >> end)
                    || end != "." || e.utc < 1 || e.client.size() != 64 || !unhex(id, e.npc)) continue;
                if (e.player == "-") e.player.clear();
                rows.emplace(e.id, e);
                index(e);
            }
        }
        void record(const Entry& e)
        {
            load();
            if (!rows.emplace(e.id, e).second) return;
            index(e);
            append("D " + e.id + " " + std::to_string(e.utc) + " " + e.client + " "
                + (e.player.empty() ? "-" : e.player) + " " + hex(e.npc) + " .");
        }
        void acknowledge(const std::string& id)
        {
            auto it = rows.find(id);
            if (it != rows.end()) { append("A " + id); ack(it->second); }
        }
        const std::set<std::string>& pending(const std::string& client) const
        {
            static const std::set<std::string> none;
            auto it = mPending.find(client);
            return it == mPending.end() ? none : it->second;
        }
        const std::set<std::string>& actor(const std::string& client, const std::string& player, const std::string& npc) const
        {
            static const std::set<std::string> none;
            auto it = mActors.find({client, player, npc});
            return it == mActors.end() ? none : it->second;
        }
        template<class F> void forFamily(const std::string& client, const std::string& family, F fn) const
        {
            auto i = mActors.lower_bound({client, family, {}});
            for (; i != mActors.end() && std::get<0>(i->first) == client && std::get<1>(i->first) == family; ++i)
                fn(std::get<2>(i->first), i->second);
        }
    };
}
