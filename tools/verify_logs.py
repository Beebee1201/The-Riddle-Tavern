"""核對 BC/1.0 伺服器或玩家的 JSONL 日誌。"""
import argparse
import ipaddress
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bc


def check(ok, message):
    if not ok:
        raise ValueError(message)


def same(left, right):
    # Python 直接比較時 True == 1，協定中的布林值與整數必須分開。
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def read_rows(path):
    rows = []
    with path.open("rb") as stream:
        for line, raw in enumerate(stream, 1):
            try:
                r = json.loads(raw.decode("utf-8"), parse_constant=bc._reject_constant)
                check(isinstance(r, dict) and set(r) == {"ts", "dir", "peer", "msg"}, "日誌欄位不符")
                check(type(r["ts"]) in (int, float) and math.isfinite(r["ts"]), "ts 無效")
                check(r["dir"] in ("send", "recv"), "dir 無效")
                peer, m = r["peer"], r["msg"]
                check(isinstance(peer, str), "peer 無效")
                if peer != "server" and not re.fullmatch(r"p[1-9][0-9]*", peer):
                    host, _, port = peer.rpartition(":")
                    check(port.isascii() and port.isdigit() and 0 < int(port) <= 65535, "peer 埠號無效")
                    ipaddress.ip_address(host)
                check(isinstance(m, dict) and (isinstance(m.get("type"), str) or
                      (set(m) == {"raw"} and isinstance(m["raw"], str))), "msg 無效")
            except (ValueError, OverflowError, RecursionError) as exc:
                raise ValueError(f"第 {line} 行 {exc}") from exc
            if (r["dir"] == "send" and m.get("type") == "ERROR" and m.get("code") == "LINE_TOO_LONG"):
                check(rows and rows[-1]["dir"] == "recv" and rows[-1]["peer"] == peer
                      and "raw" in rows[-1]["msg"], f"第 {line} 行 LINE_TOO_LONG 前缺少原始輸入")
            rows.append(r)
    return rows


PUBLIC = {"GAME_START", "COMMITS", "TURN", "GUESS_MADE", "TURN_RESULT", "REVEALED", "GAME_OVER"}


def events(rows, client):
    """合併同一則廣播，保留第一次出現的位置，核對各玩家收到的內容。"""
    seen, result = {}, []
    direction = "recv" if client else "send"
    for i, r in enumerate(rows):
        m = r["msg"]
        t = m.get("type")
        if r["dir"] != direction or t not in PUBLIC:
            continue
        if not client:
            check(r["peer"].startswith("p"), f"第 {i+1} 行廣播缺少玩家編號")
        key = (t, m.get("turn_id") if t in ("TURN", "GUESS_MADE", "TURN_RESULT") else
               m.get("player") if t == "REVEALED" else None)
        if key not in seen:
            seen[key] = (m, set())
            result.append((i, m))
        original, peers = seen[key]
        check(r["peer"] not in peers and same(original, m), f"第 {i+1} 行 {t} 重複或廣播內容不一致")
        peers.add(r["peer"])
    check(result and result[-1][1]["type"] == "GAME_OVER", "未完成，缺少 GAME_OVER")
    final = seen["GAME_OVER", None][1]
    if result[-1][1]["reason"] != "ABORTED" and len(seen) > 1:
        previous = list(seen.values())[-2][1]
        check(final == previous, f"GAME_OVER 與最後一次廣播對象不同，請檢查斷線或缺漏 {sorted(previous ^ final)}")
    for (t, _), (_, peers) in seen.items():
        check(final <= peers, f"{t} 缺少對 {sorted(final - peers)} 的廣播")
    return result


def check_lobby(rows, client, initial, players):
    incoming = "send" if client else "recv"
    greetings = [r for r in rows if r["dir"] == incoming and r["msg"].get("type") == "HELLO"]
    welcomes = [r for r in rows if r["dir"] != incoming and r["msg"].get("type") == "WELCOME"]
    ids = {r["msg"]["player_id"] for r in welcomes}
    check(all(re.fullmatch(r"p[1-9][0-9]*", p) for p in initial), "玩家編號錯誤")
    check(len(greetings) >= len(welcomes) and len(ids) == len(welcomes), "HELLO 或 WELCOME 數量錯誤")
    check(len(ids) == 1 and ids <= set(initial) if client else set(initial) <= ids, "缺少 WELCOME")
    check(all(bc.VERSION_RE.fullmatch(r["msg"]["protocol"]) for r in welcomes), "WELCOME 協定版本錯誤")
    if not client:
        check(all(r["peer"] == r["msg"]["player_id"] for r in welcomes), "WELCOME 對象錯誤")
        greetings = [r for r in greetings if ":" in r["peer"]]
    lobby_peers = {r["peer"] for r in rows if r["dir"] != incoming and r["msg"].get("type") == "LOBBY"}
    check(({"server"} if client else set(initial)) <= lobby_peers, "缺少 LOBBY")
    check(len({p["name"] for p in players}) == len(players), "名稱重複")
    for player in players:
        check(bc.valid_text(player["name"], 1, 20) and bc.valid_text(player["team"], 1, 20)
              and player["kind"] in ("human", "ai"), "開局玩家欄位無效")
        if player["id"] in ids:
            check(any(bc.VERSION_RE.fullmatch(r["msg"]["protocol"])
                      and all(r["msg"].get(k) == player[k] for k in ("name", "team", "kind"))
                      for r in greetings if isinstance(r["msg"].get("protocol"), str)),
                  f"{player['id']} 的 HELLO 與開局資料不符")
    return ids


def verify(path):
    rows = read_rows(path)
    check(rows, "未完成，空檔案")
    # 玩家日誌以 server 為對象。伺服器日誌以玩家 ID 或 IP 與埠號為對象。
    client = rows[0]["peer"] == "server"
    check(all((r["peer"] == "server") == client for r in rows), "混用了伺服器與玩家紀錄")
    public = events(rows, client)
    first, start = public[0]
    end = public[-1][1]
    check(start["type"] == "GAME_START", "缺少 GAME_START")
    gid, initial = start["game_id"], start["order"]
    check(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", gid) and gid == end["game_id"], "game_id 不符")
    check(client or gid in path.name, "伺服器檔名缺少 game_id")
    check(isinstance(initial, list) and 2 <= len(initial) <= 6 and len(set(initial)) == len(initial)
          and [p["id"] for p in start["players"]] == initial, "開局玩家或順序不符")
    rules = start["rules"]
    for k in ("max_turns", "max_skips"):
        check(bc.is_int(rules[k]) and rules[k] > 0, f"{k} 無效")
    for k in ("guess_timeout", "feedback_timeout", "commit_timeout", "reveal_timeout"):
        check(type(rules[k]) in (int, float) and rules[k] > 0 and math.isfinite(rules[k]), f"{k} 無效")
    # COMMIT、GUESS 等操作對玩家端是送出，對伺服器端是收到。
    incoming = "send" if client else "recv"
    ids = check_lobby(rows[:first], client, initial, start["players"])
    if not client:
        check(all(r["peer"] in ids or ":" in r["peer"] for r in rows), "未登記的玩家編號")
        check({r["peer"] for r in rows if r["dir"] == "send" and
               r["msg"].get("type") == "GAME_START"} == set(initial), "GAME_START 廣播名單錯誤")
    me = next(iter(ids)) if client else None
    role = "玩家" if client else "伺服器"
    check(isinstance(end["ranking"], list), "ranking 應為陣列")
    if end["reason"] == "ABORTED":
        check(len(public) == 2 and bc.is_int(end["turns"]) and end["turns"] == 0
              and end["ranking"] == [], "ABORTED 結果不符")
        return f"{role} {gid} ABORTED（未成局）"

    # BC ERROR 沒有 request_id。保留此區間中的送出嘗試，依錯誤碼與
    # 可驗證的欄位問題關聯拒絕回覆；CHAT/PING/PONG 穿插不代表前一動作被接受。
    def matches_error(message, code, expected_kind, turn, actor, sender):
        t = message.get("type")
        fields = {"COMMIT": {"commit": str}, "GUESS": {"turn_id": int, "guess": str},
                  "FEEDBACK": {"turn_id": int, "a": int, "b": int},
                  "REVEAL": {"secret": str, "salt": str}, "CHAT": {"text": str}}
        if code == "BAD_FIELD":
            if t in ("PING", "PONG"):
                return "nonce" in message and not isinstance(message["nonce"], str)
            return t in fields and any(type(message.get(k)) is not typ for k, typ in fields[t].items())
        if code == "INVALID_VALUE":
            if t == "GUESS":
                return isinstance(message.get("guess"), str) and not bc.valid_number(message["guess"])
            if t == "FEEDBACK":
                return bc.is_int(message.get("a")) and bc.is_int(message.get("b")) and (message["a"], message["b"]) not in bc.VALID_FEEDBACK
            if t == "COMMIT":
                return isinstance(message.get("commit"), str) and not bc.HEX64_RE.fullmatch(message["commit"])
            if t == "REVEAL":
                return isinstance(message.get("secret"), str) and isinstance(message.get("salt"), str) and not (bc.valid_number(message["secret"]) and bc.HEX32_RE.fullmatch(message["salt"]))
            if t == "CHAT":
                return isinstance(message.get("text"), str) and not bc.valid_text(message["text"], 1, 200)
            return False
        if code == "UNKNOWN_TYPE":
            return t not in {"HELLO", "COMMIT", "GUESS", "FEEDBACK", "REVEAL", "CHAT", "PING", "PONG", "BYE"}
        if code == "DUPLICATE":
            return t in ("COMMIT", "FEEDBACK", "REVEAL")
        if code == "STALE_TURN":
            return (t in ("GUESS", "FEEDBACK") and turn is not None
                    and bc.is_int(message.get("turn_id")) and message["turn_id"] != turn)
        if code == "NOT_YOUR_TURN":
            return t == "GUESS" and actor is not None and sender != actor
        if code == "UNEXPECTED":
            # A different game action is incompatible with the current phase.
            # Same-kind duplicate GUESS is handled separately against the
            # accepted public guess; do not discard its first valid submission.
            return t in ("HELLO", "COMMIT", "GUESS", "FEEDBACK", "REVEAL") and t != expected_kind
        return False

    def actions(begin, stop, kind):
        # 先收集兩個階段公告之間的嘗試和錯誤，找出被拒絕的動作後再比對有效訊息。
        attempts, pending, rejected = [], {}, set()
        context = rows[begin]["msg"]
        turn, actor = context.get("turn_id"), context.get("guesser")
        for i in range(begin + 1, stop):
            r = rows[i]
            message = r["msg"]
            peer = r["peer"]
            if r["dir"] == incoming:
                pending.setdefault(peer, []).append((i, message))
                if message.get("type") == kind:
                    attempts.append((i, peer, message))
            elif message.get("type") == "ERROR" and message.get("code") != "TIMEOUT":
                possible = [(j, m) for j, m in pending.get(peer, [])
                            if matches_error(m, message.get("code"), kind, turn, actor,
                                             me if client else peer)]
                if not possible and message.get("code") == "UNEXPECTED" and kind == "GUESS":
                    # GUESS has no DUPLICATE error: a second otherwise valid
                    # guess receives UNEXPECTED. Keep the first one, reject
                    # only a later same-turn retry. Missing correlation remains
                    # an error in the caller rather than silently dropping it.
                    guesses = [(j, m) for j, m in pending.get(peer, [])
                               if m.get("type") == "GUESS" and m.get("turn_id") == turn]
                    if len(guesses) > 1:
                        possible = [guesses[-1]]
                if possible:
                    # Replies preserve processing order. DUPLICATE instead
                    # identifies the later retry, not its first accepted send.
                    j, _ = possible[-1] if message.get("code") == "DUPLICATE" else possible[0]
                    rejected.add(j)
                    pending[peer] = [(k, m) for k, m in pending[peer] if k != j]
        found = {}
        for i, peer, message in attempts:
            if i in rejected:
                continue
            p = me if client else peer
            check(p not in found, f"第 {i+1} 行重複 {kind}")
            found[p] = message
        return found

    # public 已合併重複廣播。游標逐則核對公告，原始動作仍從 rows 的對應區間比對。
    pos = 1

    def take(kind):
        nonlocal pos
        check(pos < len(public), f"缺少 {kind}")
        i, m = public[pos]
        check(m["type"] == kind, f"第 {i+1} 行應為 {kind}，收到 {m['type']}")
        pos += 1
        return i, m

    ci, cm = take("COMMITS")
    order, commits = cm["order"], cm["commits"]
    check(isinstance(commits, dict) and len(order) >= 2 and set(order) == set(commits)
          and order == [p for p in initial if p in commits], "COMMITS 玩家或順序錯誤")
    check(not client or me in order, "玩家未列入 COMMITS")
    submitted = actions(first, ci, "COMMIT")
    for p in order:
        check(bc.HEX64_RE.fullmatch(commits[p]), f"{p} 承諾格式錯誤")
        if not client or p == me:
            check(submitted.get(p, {}).get("commit") == commits[p], f"{p} COMMIT 與公告不符")
    records = {p: [] for p in order}
    cands = dict.fromkeys(order, bc.ALL_NUMBERS)
    skips, out = Counter(), {}
    tid, last = 0, -1

    def reveals(players, reason, begin):
        if not players:
            return
        stop = public[pos][0]
        sent = actions(begin, stop, "REVEAL")
        requests = {me if client else r["peer"]: r["msg"]["reason"] for r in rows[begin+1:stop]
                    if r["dir"] != incoming and r["msg"].get("type") == "REVEAL_REQUEST"}
        for p in players:
            i, m = take("REVEALED")
            s, salt = m["secret"], m["salt"]
            check(m["player"] == p and ((s is None and salt is None) or
                  (bc.valid_number(s) and bc.HEX32_RE.fullmatch(salt))), f"第 {i+1} 行揭示對象或格式錯誤")
            if not client or p == me:
                if s is not None:
                    check(requests.get(p) == reason and p in sent and
                          (sent[p]["secret"], sent[p]["salt"]) == (s, salt), f"{p} REVEAL 與公告不符")
                else:
                    check(p not in sent, f"{p} 已揭示卻記為未揭示")
            verdict, bad = bc.verify_reveal(commits[p], records[p], s, salt)
            check(m["verdict"] == verdict and same(m["bad_turns"], bad), f"{p} 揭示判定應為 {verdict} {bad}")
            if verdict != "OK":
                out[p] = ("DQ", tid)

    alive = order
    while len(alive) > 1 and tid < rules["max_turns"]:
        # 以自己的輪轉游標和存活名單推算本回合猜測者，再核對伺服器公布的內容。
        ti, turn = take("TURN")
        tid += 1
        last = (last + 1) % len(order)
        while order[last] not in alive:
            last = (last + 1) % len(order)
        g = order[last]
        check(turn["alive"] == alive, f"第 {tid} 回合存活名單不符")
        guess, responders = None, []
        gi = ti
        messages = [turn]
        if public[pos][1]["type"] == "GUESS_MADE":
            gi, made = take("GUESS_MADE")
            messages.append(made)
            guess = made["guess"]
            responders = [p for p in alive if p != g]
            check(bc.valid_number(guess) and made["responders"] == responders, f"第 {tid} 回合猜測或回報者不符")
            skips[g] = 0
        else:
            skips[g] += 1
        ri, result = take("TURN_RESULT")
        for m in messages + [result]:
            check(bc.is_int(m["turn_id"]) and m["turn_id"] == tid and m["guesser"] == g,
                  f"第 {tid} 回合編號或輪轉錯誤")
        check(result["guess"] == guess and result["skipped"] is (guess is None), f"第 {tid} 回合猜測結果不符")
        guesses = actions(ti, gi if guess else ri, "GUESS")
        expected_guesses = {g} if guess and (not client or g == me) else set()
        check(set(guesses) == expected_guesses and all(bc.is_int(x["turn_id"]) and x["turn_id"] == tid
              and x["guess"] == guess for x in guesses.values()), f"第 {tid} 回合 GUESS 與公告不符")
        feedback = actions(gi, ri, "FEEDBACK")
        forfeits, results = result["forfeited"], result["results"]
        check(forfeits == [p for p in alive if p in forfeits] and
              (skips[g] < rules["max_skips"] or g in forfeits), f"第 {tid} 回合棄權不符")
        reported = [r["player"] for r in results]
        check(reported == [p for p in responders if p in reported or p not in forfeits],
              f"第 {tid} 回合回報名單不符")
        check(set(feedback) == {p for p in reported if not client or p == me}, f"第 {tid} 回合 FEEDBACK 數量錯誤")
        eliminated, dq = [], []
        for r in results:
            p, a, b = r["player"], r["a"], r["b"]
            check(bc.is_int(a) and bc.is_int(b) and (a, b) in bc.VALID_FEEDBACK, f"第 {tid} 回合 {p} 回報無效")
            if not client or p == me:
                f = feedback.get(p, {})
                check(same([f.get("turn_id"), f.get("a"), f.get("b")], [tid, a, b]),
                      f"第 {tid} 回合 {p} FEEDBACK 與公告不符")
            records[p].append((tid, guess, a, b))
            cands[p] = [s for s in cands[p] if bc.score(guess, s) == (a, b)]
            if not cands[p]:
                dq.append(p)
            elif a == 4:
                if p not in forfeits:
                    eliminated.append(p)
                elif not client:
                    # 伺服器有每位收件者的紀錄，可用它核對公布前斷線的特例。
                    check(not any(row["dir"] == "send" and row["peer"] == p
                                  and row["msg"] == result for row in rows[ri:]),
                          f"第 {tid} 回合 {p} 仍收到 TURN_RESULT，不應因斷線棄權")
        check(result["eliminated"] == eliminated and result["disqualified"] == dq
              and not set(forfeits).intersection(eliminated + dq), f"第 {tid} 回合淘汰或失格判定錯誤")
        for group, status in ((eliminated, "GUESSED"), (dq, "DQ"), (forfeits, "FORFEIT")):
            for p in group:
                out[p] = (status, tid)
        reveals(eliminated, "ELIMINATED", ri)
        alive = [p for p in order if p not in out]

    reveals(alive, "GAME_END", public[pos-1][0])
    take("GAME_OVER")
    check(pos == len(public) and bc.is_int(end["turns"]) and end["turns"] == tid
          and end["reason"] == ("LAST_PLAYER" if len(alive) <= 1 else "MAX_TURNS"), "結束原因或回合數不符")
    ranking = bc.compute_ranking([(p, *out.get(p, ("SURVIVOR", None))) for p in order])
    expected = [dict(player=p, status=st, out_turn=t, rank=rank) for p, st, t, rank in ranking]
    actual = [{k: row[k] for k in ("player", "status", "out_turn", "rank")} for row in end["ranking"]]
    check(same(actual, expected), f"最終排名錯誤，應為 {expected}")
    return f"{role} {gid} {end['reason']}，{tid} 回合"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="檔案或目錄（遞迴檢查 *.jsonl）")
    failures = total = 0
    for path in parser.parse_args().paths:
        files = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
        if not files:
            print(f"[失敗] {path} 找不到日誌")
            failures += 1
        for file in files:
            total += 1
            try:
                print(f"[通過] {file}  {verify(file)}")
            except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
                print(f"[失敗] {file}  {exc}")
                failures += 1
    print(f"共檢查 {total} 個檔案，{failures} 項失敗")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
