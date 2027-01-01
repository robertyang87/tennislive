"""Plan the draw graphic and verify the predicted path. Standard library only."""
import argparse
import datetime
import json
from pathlib import Path
from urllib.parse import urlsplit


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def plan(data):
    size = data["draw_size"]
    require(type(size) is int and size >= 8 and not size & (size - 1),
            "draw_size 应为含轮空的签位总数，取 8、16、32、64、128 等")
    datetime.date.fromisoformat(data["as_of"])
    url = urlsplit(data["draw_url"])
    require(url.scheme in ("https", "http") and url.hostname, "缺少签表来源")
    require(isinstance(data["event"], str) and data["event"].strip(), "缺少赛事项目")
    players = data["players"]
    require(isinstance(players, list) and len(players) == 8, "请填八位预测球员")
    names, seeds, slots = set(), set(), {}
    for p in players:
        s, n, k = p["slot"], p["name"], p.get("seed")
        require(type(s) is int and 1 <= s <= size and s not in slots, "签位重复或越界")
        require(isinstance(n, str) and n.strip() and n.strip() not in names, "姓名重复或缺失，请区分同姓球员")
        if k is not None:
            require(type(k) is int and 1 <= k <= size and k not in seeds, "种子号重复或越界")
            seeds.add(k)
        slots[s] = {"name": n.strip(), "slot": s, "seed": k}
        names.add(n.strip())
    order = sorted(slots)
    require([(x - 1) * 8 // size for x in order] == list(range(8)),
            "某个八分之一区有两人，双方会提前相遇。请核对含轮空的签位")
    focus = data.get("focus_slot")
    require(focus is None or type(focus) is int and 1 <= focus <= size, "焦点签位越界")
    board = []
    for i, slot in enumerate(order):
        board.append(dict(slots[slot], side="left" if i < 4 else "right",
                          quarter=i // 2 + 1, focus=slot == focus,
                          y=[467, 656, 885, 1074][i % 4]))
    rounds = {}
    for label, picks in [("quarters", data["quarter_winners"]),
                         ("semis", data["semi_winners"]), ("final", [data["champion"]])]:
        require(type(picks) is list and len(picks) * 2 == len(order), f"{label} 胜者人数不符")
        matches = []
        for j, winner in enumerate(picks):
            pair = order[2*j:2*j+2]
            require(type(winner) is int and winner in pair, f"{label} 第{j+1}场胜者与签位不符")
            matches.append({"vs": [slots[s]["name"] for s in pair], "winner": slots[winner]["name"]})
        rounds[label] = matches
        order = picks
    return {"title": data["event"] + "八强对阵预测", "as_of": data["as_of"],
            "draw_url": data["draw_url"], "board": board, "trophy_center": [540, 758],
            "focus_quarter": (focus - 1) * 4 // size + 1 if focus else None,
            "focus_in_quarters": focus in slots, "predictions": rounds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = plan(json.loads(args.input.read_text(encoding="utf-8")))
    except (KeyError, ValueError, TypeError, OSError) as err:
        parser.error(str(err))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
