// Optional native analysis experiment. No external solver code is included.
#include <algorithm>
#include <array>
#include <bit>
#include <chrono>
#include <cstdint>
#include <vector>

namespace {

using Bits = std::uint64_t;
using Clock = std::chrono::steady_clock;
constexpr int win = 100'000;
constexpr int infinity = 200'000;
constexpr int line_plies = 16;
constexpr Bits line_mask = (Bits{1} << (3 * line_plies)) - 1;
constexpr std::array<int, 7> order{3, 2, 4, 1, 5, 0, 6};
constexpr std::array<int, 4> shifts{1, 7, 8, 6};
constexpr std::array<int, 7> center_weight{0, 1, 2, 3, 2, 1, 0};

constexpr Bits column(int c) { return Bits{63} << (7 * c); }

constexpr Bits bottom = [] {
    Bits mask = 0;
    for (int c = 0; c < 7; ++c) mask |= Bits{1} << (7 * c);
    return mask;
}();

constexpr Bits board = bottom * 63;
constexpr Bits odd_rows = bottom * 21;
constexpr auto starts = [] {
    std::array<Bits, 4> masks{};
    constexpr int dc[]{0, 1, 1, 1};
    constexpr int dr[]{1, 0, 1, -1};
    for (int d = 0; d < 4; ++d) {
        for (int c = 0; c < 7; ++c) {
            for (int r = 0; r < 6; ++r) {
                if (c + 3 * dc[d] < 7 && r + 3 * dr[d] >= 0 && r + 3 * dr[d] < 6)
                    masks[d] |= Bits{1} << (7 * c + r);
            }
        }
    }
    return masks;
}();

Bits winning_spots(Bits discs, Bits filled) {
    Bits result = 0;
    for (int d : shifts) {
        const Bits up = (discs << d) & (discs << (2 * d));
        const Bits down = (discs >> d) & (discs >> (2 * d));
        result |= (up & ((discs << (3 * d)) | (discs >> d)))
                | (down & ((discs >> (3 * d)) | (discs << d)));
    }
    return result & board & ~filled;
}

int first(Bits moves) {
    for (int c : order) {
        if (moves & column(c)) return c;
    }
    return -1;
}

Bits prepend(int c, Bits line) { return ((line << 3) | (c + 1)) & line_mask; }

struct Value {
    int score;
    Bits line;
};

struct Entry {
    Bits key = 0;
    Value value{};
    int depth = -1;
    int bound = 0;
};

struct Timeout {};

class Search {
public:
    Search(int mode, int microseconds, const double* weights)
        : mode_(mode), stop_(Clock::now() + std::chrono::microseconds(microseconds)),
          weights_(weights), table_(1 << 16) {}

    Value rank_move(Bits own, Bits other, Bits move, int c, int depth) {
        if (winning_spots(own, own | other) & move) return {win - 1, prepend(c, 0)};
        const Value reply = visit(other, own | move, depth - 1, 1, -infinity, infinity);
        return {-reply.score, prepend(c, reply.line)};
    }

    bool timed = false;

private:
    int leaf(Bits own, Bits other, Bits ours, Bits theirs, Bits possible, int ply) const {
        int windows[2][3]{};
        for (int d = 0; d < 4; ++d) {
            const int s = shifts[d];
            for (int side = 0; side < 2; ++side) {
                const Bits x = side == 0 ? own : other;
                const Bits y = side == 0 ? other : own;
                const Bits a = x, b = x >> s, c = x >> (2 * s), e = x >> (3 * s);
                const Bits open = starts[d] & ~(y | (y >> s) | (y >> (2 * s)) | (y >> (3 * s)));
                const Bits pairs = (a & b) | (c & e) | ((a | b) & (c | e));
                const Bits triples = ((a & b) & (c | e)) | ((c & e) & (a | b));
                windows[side][1] += std::popcount(open & pairs & ~triples);
                if (mode_ == 1) {
                    windows[side][0] += std::popcount(open & (a | b | c | e) & ~pairs);
                    windows[side][2] += std::popcount(open & triples);
                }
            }
        }
        const int immediate_us = std::popcount(ours & possible);
        const int immediate_them = std::popcount(theirs & possible);
        if (mode_ == 1) {
            double value = weights_[7];
            for (int side = 0; side < 2; ++side) {
                for (int n = 0; n < 3; ++n) value += weights_[side * 3 + n] * windows[side][n] / 8;
            }
            value += weights_[6] * (std::popcount(own & column(3)) - std::popcount(other & column(3))) / 6;
            value += weights_[8] * immediate_us / 2 + weights_[9] * immediate_them / 2;
            value += weights_[10] * std::popcount(ours & ~possible) / 8;
            value += weights_[11] * std::popcount(theirs & ~possible) / 8;
            value += weights_[12] * (immediate_us >= 2) + weights_[13] * (immediate_them >= 2);
            return static_cast<int>(1000 * value);
        }
        int center = 0;
        for (int c = 0; c < 7; ++c) {
            center += center_weight[c] *
                (std::popcount(own & column(c)) - std::popcount(other & column(c)));
        }
        int result = 5 * (std::popcount(ours) - std::popcount(theirs))
            + 2 * (windows[0][1] - windows[1][1]) + center - immediate_them;
        if (mode_ == 2) {
            // Red benefits from odd-row threats and Yellow from even-row threats.
            const Bits parity = (root_turn_ + ply) % 2 == 0 ? odd_rows : (board ^ odd_rows);
            result += 4 * (std::popcount(ours & parity) - std::popcount(theirs & ~parity));
        }
        return result;
    }

    Value visit(Bits own, Bits other, int depth, int ply, int alpha, int beta) {
        if (timed && (++nodes_ & 127) == 0 && Clock::now() >= stop_) throw Timeout{};
        const Bits filled = own | other;
        const Bits possible = (filled + bottom) & board;
        if (!possible) return {0, 0};

        const Bits key = own + filled;
        auto& slot = table_[(key * 11400714819323198485ull) >> 48];
        const int hint = slot.key == key && slot.value.line ? (slot.value.line & 7) - 1 : -1;
        if (slot.key == key && slot.depth == depth &&
            (slot.bound == 0 || (slot.bound > 0 && slot.value.score >= beta)
             || (slot.bound < 0 && slot.value.score <= alpha))) return slot.value;

        const Bits ours = winning_spots(own, filled);
        if (ours & possible) return {win - ply - 1, prepend(first(ours & possible), 0)};
        const Bits theirs = winning_spots(other, filled);
        const Bits forced = theirs & possible;
        const Bits safe = std::popcount(forced) > 1 ? 0 : (forced ? forced : possible) & ~(theirs >> 1);
        if (!safe) {
            const int c = first(possible);
            const Bits next = (filled | (possible & column(c))) + bottom;
            return {-win + ply + 2, prepend(c, prepend(first(theirs & next), 0))};
        }
        if (depth == 0 && std::popcount(safe) > 1) {
            const Value value{leaf(own, other, ours, theirs, possible, ply), 0};
            slot = {key, value, depth, 0};
            return value;
        }

        struct Move { int column; Bits bit; int priority; };
        std::array<Move, 7> moves{};
        int count = 0;
        for (int c : order) {
            if (const Bits bit = safe & column(c)) {
                const int priority = c == hint ? 100 :
                    depth >= 3 ? std::popcount(winning_spots(own | bit, filled | bit)) : 0;
                moves[count++] = {c, bit, priority};
            }
        }
        for (int i = 1; i < count; ++i) {
            const auto picked = moves[i];
            int j = i;
            while (j > 0 && picked.priority > moves[j - 1].priority) {
                moves[j] = moves[j - 1];
                --j;
            }
            moves[j] = picked;
        }
        const int initial_alpha = alpha;
        Value best{-infinity, 0};
        for (int i = 0; i < count; ++i) {
            const auto [c, move, priority] = moves[i];
            const auto value = visit(other, own | move, std::max(depth - 1, 0), ply + 1, -beta, -alpha);
            if (-value.score > best.score) best = {-value.score, prepend(c, value.line)};
            alpha = std::max(alpha, best.score);
            if (alpha >= beta) break;
        }
        slot = {key, best, depth, best.score <= initial_alpha ? -1 : best.score >= beta ? 1 : 0};
        return best;
    }

    int mode_;
    Clock::time_point stop_;
    const double* weights_;
    std::vector<Entry> table_;
    unsigned nodes_ = 0;

public:
    int root_turn_ = 0;
};

}  // namespace

extern "C" int connect4_rank(Bits own, Bits other, int turn, int depth, int micros,
                              int mode, const double* weights, int* scores, Bits* lines) {
    Search search(mode, micros, weights);
    search.root_turn_ = turn;
    const Bits possible = ((own | other) + bottom) & board;
    int completed = 0;
    for (int horizon = 1; horizon <= depth; ++horizon) {
        std::array<Value, 7> round{};
        bool all_mates = true;
        try {
            search.timed = horizon > 1;
            for (int c : order) {
                if (const Bits move = possible & column(c)) {
                    round[c] = search.rank_move(own, other, move, c, horizon);
                    all_mates &= round[c].score >= win - horizon || round[c].score <= -win + horizon;
                }
            }
        } catch (const Timeout&) {
            break;
        }
        for (int c : order) {
            scores[c] = round[c].score;
            lines[c] = round[c].line;
        }
        completed = horizon;
        if (all_mates || horizon >= 42 - std::popcount(own | other))
            break;
    }
    return completed;
}
