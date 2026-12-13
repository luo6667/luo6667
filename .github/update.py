import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
AUTHOR = "luo6667"
START, END = "<!-- merged:start -->", "<!-- merged:end -->"


def api(*args):
    for attempt in range(3):
        try:
            return subprocess.check_output(["gh", "api", *args], timeout=20)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def fetch():
    query = f"author:{AUTHOR} is:public is:pr is:merged -user:{AUTHOR}"
    for page in range(1, 11):
        params = urlencode(dict(q=query, per_page=100, page=page))
        raw = api("search/issues?" + params)
        data = json.loads(raw)
        if data["incomplete_results"] or data["total_count"] > 1000:
            raise RuntimeError("Incomplete search. Keep the existing README.")
        yield from data["items"]
        if page * 100 >= data["total_count"]:
            return


def select(items, priority):
    latest = {}
    for item in items:
        merged = item.get("pull_request", {}).get("merged_at")
        match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)", item["html_url"])
        if not merged or not match or item["user"]["login"].lower() != AUTHOR:
            continue
        owner, project, number = match.groups()
        if owner.lower() == AUTHOR:
            continue
        repo = owner + "/" + project
        key = repo.lower()
        if key not in latest or merged > latest[key][0]:
            latest[key] = (merged, repo, number, item["title"])
    stars = {k: star_count(row[1]) for k, row in latest.items()}
    ranked = sorted(latest, key=lambda k: (stars[k], latest[k][0]), reverse=True)
    order = list(dict.fromkeys([r.lower() for r in priority] + ranked))
    chosen = [k for k in order if k in latest][:4]
    chosen.sort(key=lambda k: (stars[k], latest[k][0]), reverse=True)
    return [(*latest[k], stars[k]) for k in chosen]


def star_count(repo):
    raw = api(f"repos/{repo}", "--jq", ".stargazers_count")
    return int(raw)


def update(items):
    config = json.loads((ROOT / "contributions.json").read_text(encoding="utf-8-sig"))
    rows = select(items, config["priority"])
    lines = ["| Repository | ⭐ Stars | Contribution | PR | Status |", "| --- | ---: | --- | --- | --- |"]
    for _, repo, number, title, count in rows:
        url = "https://github.com/" + repo
        desc = config["descriptions"].get(f"{repo}#{number}", title)
        desc = " ".join(desc.split())
        desc = re.sub(r"([\\|`*_<>&\[\]~])", r"\\\1", desc)
        stars = f"[{count:,}]({url}/stargazers)"
        lines.append(f"| [{repo}]({url}) | {stars} | {desc} | [#{number}]({url}/pull/{number}) | ![Merged](assets/merged.svg) |")
    path = ROOT / "README.md"
    old = path.read_text(encoding="utf-8-sig")
    if old.count(START) != 1 or old.count(END) != 1 or old.index(START) >= old.index(END):
        raise ValueError("Check README markers")
    new = old.split(START)[0] + START + "\n" + "\n".join(lines) + "\n" + END + old.split(END)[1]
    if new != old:
        path.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    update(fetch())
