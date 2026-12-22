"""Local, link-backed research ledger. Review data and keyword hits stay separate."""
import json
from datetime import date, timedelta
from collections import Counter
from pathlib import Path


def rows(folder, fields):
    for path in sorted(folder.glob("*.jsonl")):
        when = date.fromisoformat(path.stem)
        for number,line in enumerate(path.read_text(encoding="utf8").splitlines(),1):
            if not line.strip():
                continue
            values = json.loads(line)
            if (not isinstance(values,list) or len(values)!=len(fields)
                    or not all(isinstance(v,str) for v in values)):
                raise ValueError(f"{path}:{number} expected {fields}")
            yield dict(zip(fields,values), recorded=str(when))


def load(folder, today, check):
    needs, products, changes, weekly = {}, {}, [], []
    for row in rows(folder/"needs", "date source topic pay note url".split()):
        when=date.fromisoformat(row["date"])
        if when>today or row["pay"] not in ("未核实付费","已有支出","愿考虑付费"):
            raise ValueError(row)
        if not all(row.values()):
            raise ValueError("incomplete need")
        key=check(row["url"]).rstrip("/")
        needs[key]=row
    for p in rows(folder/"products", "name group price feature url complaint review alternative".split()):
        check(p["url"])
        if bool(p["review"]) != bool(p["complaint"]):
            raise ValueError("user feedback requires its own source")
        if p["review"]:
            check(p["review"])
        previous=products.get(p["name"])
        for field,label in (("price","价格"),("feature","功能"),("complaint","反馈")):
            if previous and previous[field]!=p[field]:
                changes.append(dict(name=p["name"],date=p["recorded"],field=label,
                                    old=previous[field],new=p[field],url=p["review"] if field=="complaint" and p["review"] else p["url"]))
        products[p["name"]]=p
    current = sorted(needs.values(),key=lambda n:n['date'],reverse=True)
    for file in sorted((folder/"weekly").glob("*.md"), reverse=True):
        date.fromisoformat(file.stem)
        weekly.append([file.stem,file.read_text(encoding="utf8")])
    path=folder/"ideas.json"
    ideas=json.loads(path.read_text()) if path.exists() else []
    for i in ideas:
        for key in ("name","topic","target","test","risk","stop","stage"):
            if not i[key]: raise ValueError(key)
        for url in i.get("links",[]): check(url)
    return dict(needs=current, products=list(products.values()), changes=changes[::-1],
                ideas=ideas, weekly=weekly, today=str(today))


def week(data):
    end=date.fromisoformat(data["today"])
    start=str(end-timedelta(days=6))
    group=[n for n in data["needs"] if n["date"]>=start]
    lines=[f"# 近七日观察 · {start} 至 {end}",
           f"按原帖日期共收录 {len(group)} 条经筛选的公开记录。只统计有原文的记录，不代表独立用户数或市场份额。",
           "## 问题分布"]
    for key,n in Counter(x["topic"] for x in group).most_common():
        lines.append(f"- {key} · {n} 条")
    lines+=["## 费用信号"]+[f"- {key} · {n} 条" for key,n in Counter(x["pay"] for x in group).items()]
    lines+=["## 近期证据"]+[f"- {n['date']} [{n['note']}]({n['url']})" for n in group]
    if data['weekly']:
        lines+=["",data['weekly'][0][1]]
    return "\n".join(lines)
