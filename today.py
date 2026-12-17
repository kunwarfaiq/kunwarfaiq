#!/usr/bin/env python3
"""
Kunwar Faiq Azeem: neofetch-style GitHub profile README.
Based on Andrew6rant/Andrew6rant.

Builds dark_mode.svg and light_mode.svg from the PROFILE block below plus the two
ASCII portraits in assets/. Runs daily in GitHub Actions to refresh uptime (age),
repos, stars, followers, commits and lines of code.

    python today.py            # with ACCESS_TOKEN set: live stats
    python today.py            # without a token: re-renders, keeps the last known stats

Edit the PROFILE block to change what the card says; every line is re-aligned
automatically so the dots always end in the same column.
"""
import datetime
import hashlib
import html
import json
import os
import time

import requests
from dateutil import relativedelta

# =============================================================================
# PROFILE: edit me
# =============================================================================
HANDLE = "faiq@kunwarfaiq"
BIRTHDAY = datetime.datetime(2003, 12, 1)   # drives the "Uptime" line. Check this is correct!

# Each entry is (key, value). Use "Group.Sub" keys for the two-part style.
# None = a ". " spacer row (keeps the layout lined up with the portrait;
# swap a None for a real line whenever you want to add something).
# The value "{uptime}" is replaced with your live age.
INFO = [
    ("OS", "Windows 10"),
    ("Uptime", "{uptime}"),
    ("Host", "DHA Suffa University, Karachi"),
    ("Kernel", "BS Data Science, class of 2027"),
    ("IDE", "VSCode, Cursor"),
    None,
    ("Languages.Programming", "Python, TypeScript, JavaScript"),
    ("Languages.Computer", "HTML, CSS, Shell, YAML, JSON"),
    ("Languages.Real", "English, Urdu"),
    None,
    ("Focus", "NLP, Distributed Systems, Deep Learning"),
    ("Role", "Head of Media & Design, ACM"),
]

CONTACT = [
    ("LinkedIn", "kunwarfaiq"),
    ("GitHub", "kunwarfaiq"),
    ("Looking For", "AI Engineer / Data Scientist roles"),
    None,   # e.g. ("Email", "you@example.com")
    None,   # e.g. ("Discord", "yourname")
]
# =============================================================================

USER_NAME = os.environ.get("USER_NAME") or "kunwarfaiq"
ACCESS_TOKEN = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
HEADERS = {"authorization": "token " + ACCESS_TOKEN}
QUERY_COUNT = {k: 0 for k in ("user_getter", "follower_getter", "graph_repos_stars", "recursive_loc", "loc_query")}
OWNER_ID = None

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(ROOT, "cache")
CACHE_FILE = os.path.join(CACHE_DIR, hashlib.sha256(USER_NAME.encode("utf-8")).hexdigest() + ".txt")
STATS_FILE = os.path.join(CACHE_DIR, "stats.json")
COMMENT_SIZE = 7  # header lines at the top of the LOC cache file

# Layout, identical to the reference card
WIDTH = 60        # characters in the right-hand column
ART_ROWS = 25
LINE_H = 20
TEXT_X = 390
THEMES = {
    "dark": dict(bg="#161b22", text="#c9d1d9", key="#ffa657", value="#a5d6ff",
                 add="#3fb950", dele="#f85149", cc="#616e7f"),
    "light": dict(bg="#f6f8fa", text="#24292f", key="#953800", value="#0a3069",
                  add="#1a7f37", dele="#cf222e", cc="#c2cfde"),
}


# ----------------------------------------------------------------------------- age
def daily_readme(birthday):
    """'XX years, XX months, XX days' since birthday."""
    diff = relativedelta.relativedelta(datetime.datetime.today(), birthday)
    return "{} {}, {} {}, {} {}{}".format(
        diff.years, "year" + format_plural(diff.years),
        diff.months, "month" + format_plural(diff.months),
        diff.days, "day" + format_plural(diff.days),
        " 🎂" if (diff.months == 0 and diff.days == 0) else "")


def format_plural(unit):
    return "s" if unit != 1 else ""


# ----------------------------------------------------------------------------- GitHub API
def query_count(funct_id):
    QUERY_COUNT[funct_id] += 1


def simple_request(func_name, query, variables):
    request = requests.post("https://api.github.com/graphql", json={"query": query, "variables": variables},
                            headers=HEADERS, timeout=60)
    if request.status_code == 200 and "errors" not in request.json():
        return request
    raise Exception(func_name, "has failed with a", request.status_code, request.text, QUERY_COUNT)


def user_getter(username):
    """Account node id (to recognise my commits) and creation time."""
    query_count("user_getter")
    query = """
    query($login: String!){
        user(login: $login) { id createdAt }
    }"""
    data = simple_request(user_getter.__name__, query, {"login": username}).json()["data"]["user"]
    return {"id": data["id"]}, data["createdAt"]


def follower_getter(username):
    query_count("follower_getter")
    query = """
    query($login: String!){
        user(login: $login) { followers { totalCount } }
    }"""
    request = simple_request(follower_getter.__name__, query, {"login": username})
    return int(request.json()["data"]["user"]["followers"]["totalCount"])


def graph_repos_stars(count_type, owner_affiliation, cursor=None, total_stars=0):
    """Total repository count, or total stars across all pages of repositories."""
    query_count("graph_repos_stars")
    query = """
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 100, after: $cursor, ownerAffiliations: $owner_affiliation) {
                totalCount
                edges { node { ... on Repository { nameWithOwner stargazers { totalCount } } } }
                pageInfo { endCursor hasNextPage }
            }
        }
    }"""
    variables = {"owner_affiliation": owner_affiliation, "login": USER_NAME, "cursor": cursor}
    repos = simple_request(graph_repos_stars.__name__, query, variables).json()["data"]["user"]["repositories"]
    if count_type == "repos":
        return repos["totalCount"]
    total_stars += sum(e["node"]["stargazers"]["totalCount"] for e in repos["edges"])
    if repos["pageInfo"]["hasNextPage"]:
        return graph_repos_stars(count_type, owner_affiliation, repos["pageInfo"]["endCursor"], total_stars)
    return total_stars


def recursive_loc(owner, repo_name, data, cache_comment, addition_total=0, deletion_total=0, my_commits=0, cursor=None):
    """Walks a repo's default-branch history 100 commits at a time, counting only my commits."""
    query_count("recursive_loc")
    query = """
    query ($repo_name: String!, $owner: String!, $cursor: String) {
        repository(name: $repo_name, owner: $owner) {
            defaultBranchRef {
                target {
                    ... on Commit {
                        history(first: 100, after: $cursor) {
                            totalCount
                            edges { node { ... on Commit { committedDate } author { user { id } } deletions additions } }
                            pageInfo { endCursor hasNextPage }
                        }
                    }
                }
            }
        }
    }"""
    variables = {"repo_name": repo_name, "owner": owner, "cursor": cursor}
    request = requests.post("https://api.github.com/graphql", json={"query": query, "variables": variables},
                            headers=HEADERS, timeout=60)
    if request.status_code == 200:
        repo = (request.json().get("data") or {}).get("repository")
        if repo and repo.get("defaultBranchRef"):  # empty repos have no default branch
            history = repo["defaultBranchRef"]["target"]["history"]
            return loc_counter_one_repo(owner, repo_name, data, cache_comment, history,
                                        addition_total, deletion_total, my_commits)
        return 0, 0, 0
    force_close_file(data, cache_comment)
    if request.status_code == 403:
        raise Exception("Too many requests in a short amount of time! Anti-abuse limit hit!")
    raise Exception("recursive_loc() has failed with a", request.status_code, request.text, QUERY_COUNT)


def loc_counter_one_repo(owner, repo_name, data, cache_comment, history, addition_total, deletion_total, my_commits):
    for edge in history["edges"]:
        author = edge["node"].get("author") or {}
        if author.get("user") == OWNER_ID:
            my_commits += 1
            addition_total += edge["node"]["additions"]
            deletion_total += edge["node"]["deletions"]
    if not history["edges"] or not history["pageInfo"]["hasNextPage"]:
        return addition_total, deletion_total, my_commits
    return recursive_loc(owner, repo_name, data, cache_comment, addition_total, deletion_total, my_commits,
                         history["pageInfo"]["endCursor"])


def loc_query(owner_affiliation, comment_size=0, force_cache=False, cursor=None, edges=None):
    """Lists every repo I own or contribute to, then counts LOC via the cache."""
    edges = edges or []
    query_count("loc_query")
    query = """
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 60, after: $cursor, ownerAffiliations: $owner_affiliation) {
                edges { node { ... on Repository {
                    nameWithOwner
                    defaultBranchRef { target { ... on Commit { history { totalCount } } } }
                } } }
                pageInfo { endCursor hasNextPage }
            }
        }
    }"""
    variables = {"owner_affiliation": owner_affiliation, "login": USER_NAME, "cursor": cursor}
    repos = simple_request(loc_query.__name__, query, variables).json()["data"]["user"]["repositories"]
    edges += repos["edges"]
    if repos["pageInfo"]["hasNextPage"]:
        return loc_query(owner_affiliation, comment_size, force_cache, repos["pageInfo"]["endCursor"], edges)
    return cache_builder(edges, comment_size, force_cache)


def cache_builder(edges, comment_size, force_cache, loc_add=0, loc_del=0):
    """
    Cache format per repo: <sha256(name)> <total commits> <my commits> <my additions> <my deletions>.
    A repo is only re-queried when its commit count changed.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    cached = True
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = f.readlines()
    except FileNotFoundError:
        data = ["This line is a comment block. Write whatever you want here.\n"] * comment_size
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            f.writelines(data)

    if len(data) - comment_size != len(edges) or force_cache:
        cached = False
        flush_cache(edges, comment_size)
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = f.readlines()

    cache_comment, data = data[:comment_size], data[comment_size:]
    for index, edge in enumerate(edges):
        repo_hash, commit_count, *_ = data[index].split()
        name = edge["node"]["nameWithOwner"]
        if repo_hash != hashlib.sha256(name.encode("utf-8")).hexdigest():
            continue
        try:
            total = edge["node"]["defaultBranchRef"]["target"]["history"]["totalCount"]
        except (TypeError, KeyError):  # empty repository
            data[index] = repo_hash + " 0 0 0 0\n"
            continue
        if int(commit_count) != total:
            owner, repo_name = name.split("/")
            loc = recursive_loc(owner, repo_name, data, cache_comment)
            data[index] = f"{repo_hash} {total} {loc[2]} {loc[0]} {loc[1]}\n"

    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        f.writelines(cache_comment)
        f.writelines(data)
    for line in data:
        parts = line.split()
        loc_add += int(parts[3])
        loc_del += int(parts[4])
    return [loc_add, loc_del, loc_add - loc_del, cached]


def flush_cache(edges, comment_size):
    """Rebuilds the cache file (keeping its comment block) when the repo list changes."""
    comment = []
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            comment = f.readlines()[:comment_size]
    comment += ["This line is a comment block. Write whatever you want here.\n"] * (comment_size - len(comment))
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        f.writelines(comment)
        for edge in edges:
            f.write(hashlib.sha256(edge["node"]["nameWithOwner"].encode("utf-8")).hexdigest() + " 0 0 0 0\n")


def force_close_file(data, cache_comment):
    """Saves partial progress if the API errors out mid-run."""
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        f.writelines(cache_comment)
        f.writelines(data)
    print("There was an error while writing to the cache file. Partial data was saved to", CACHE_FILE)


def add_archive():
    """
    Optional: stats from deleted repos you contributed to, kept in cache/repository_archive.txt.
    Lines that look like '<sha256> <total> <mine> <added> <deleted>' are summed; everything else is ignored.
    """
    path = os.path.join(CACHE_DIR, "repository_archive.txt")
    added = deleted = commits = repos = 0
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                p = line.split()
                if len(p) == 5 and len(p[0]) == 64 and p[3].isdigit() and p[4].isdigit():
                    repos += 1
                    added += int(p[3])
                    deleted += int(p[4])
                    commits += int(p[2]) if p[2].isdigit() else 0
    return [added, deleted, added - deleted, commits, repos]


def commit_counter(comment_size):
    """Total commits authored by me, from the LOC cache."""
    with open(CACHE_FILE, "r", encoding="utf-8") as f:
        data = f.readlines()[comment_size:]
    return sum(int(line.split()[2]) for line in data)


def fetch_stats():
    global OWNER_ID
    OWNER_ID, _ = user_getter(USER_NAME)
    total_loc = loc_query(["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"], COMMENT_SIZE)
    commits = commit_counter(COMMENT_SIZE)
    stars = graph_repos_stars("stars", ["OWNER"])
    repos = graph_repos_stars("repos", ["OWNER"])
    contrib = graph_repos_stars("repos", ["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"])
    followers = follower_getter(USER_NAME)
    archive = add_archive()
    for i in range(3):
        total_loc[i] += archive[i]
    return {
        "repos": repos, "contrib": contrib + archive[4], "stars": stars, "commits": commits + archive[3],
        "followers": followers, "loc": total_loc[2], "loc_add": total_loc[0], "loc_del": total_loc[1],
    }


def load_stats():
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {k: 0 for k in ("repos", "contrib", "stars", "commits", "followers", "loc", "loc_add", "loc_del")}


# ----------------------------------------------------------------------------- SVG rendering
def esc(s):
    return html.escape(str(s), quote=False)


def dots(gap):
    """The dot leader between a key and its value (same rule as the reference)."""
    if gap <= 2:
        return {0: "", 1: " ", 2: ". "}.get(gap, "")
    return " " + "." * (gap - 2) + " "


def fmt(n):
    return "{:,}".format(n) if isinstance(n, int) else str(n)


def key_spans(key):
    return ".".join(f'<tspan class="key">{esc(k)}</tspan>' for k in key.split("."))


def kv_line(key, value, y):
    gap = WIDTH - 2 - len(key) - 1 - len(value)
    if gap < 1:
        print(f"[warn] '{key}: {value}' is {1 - gap} chars too long for the card, shorten it")
    return (f'<tspan x="{TEXT_X}" y="{y}" class="cc">. </tspan>{key_spans(key)}:'
            f'<tspan class="cc">{dots(gap)}</tspan><tspan class="value">{esc(value)}</tspan>')


def header_line(title, y):
    fill = WIDTH - len(title) - 2 - 3
    return f'<tspan x="{TEXT_X}" y="{y}">{esc(title)}</tspan> -{"—" * fill}-—-'


def spacer_line(y):
    return f'<tspan x="{TEXT_X}" y="{y}" class="cc">. </tspan>'


def stats_lines(s, ys):
    """The three GitHub Stats rows; the '|' separators line up at column 36."""
    left_w, right_w = 35, WIDTH - 35 - 3
    repos, contrib, stars = fmt(s["repos"]), fmt(s["contrib"]), fmt(s["stars"])
    commits, followers = fmt(s["commits"]), fmt(s["followers"])
    loc, add, dele = fmt(s["loc"]), fmt(s["loc_add"]), fmt(s["loc_del"])
    cc = lambda t: f'<tspan class="cc">{t}</tspan>'
    val = lambda t, extra="value": f'<tspan class="{extra}">{t}</tspan>'
    key = lambda t: f'<tspan class="key">{t}</tspan>'
    return [
        f'<tspan x="{TEXT_X}" y="{ys[0]}" class="cc">. </tspan>{key("Repos")}:'
        f'{cc(dots(left_w - 8 - len(repos) - 16 - len(contrib)))}{val(repos)} {{{key("Contributed")}: {val(contrib)}}}'
        f' | {key("Stars")}:{cc(dots(right_w - 6 - len(stars)))}{val(stars)}',

        f'<tspan x="{TEXT_X}" y="{ys[1]}" class="cc">. </tspan>{key("Commits")}:'
        f'{cc(dots(left_w - 10 - len(commits)))}{val(commits)}'
        f' | {key("Followers")}:{cc(dots(right_w - 10 - len(followers)))}{val(followers)}',

        f'<tspan x="{TEXT_X}" y="{ys[2]}" class="cc">. </tspan>{key("Lines of Code on GitHub")}:'
        f'{cc(dots(WIDTH - 26 - len(loc) - 3 - len(add) - 4 - len(dele) - 4))}{val(loc)} ( '
        f'{val(add, "addColor")}{val("++", "addColor")}, {val(dele, "delColor")}{val("--", "delColor")} )',
    ]


def build_rows(uptime, stats):
    """The right-hand column as a list of row builders (each takes a y coordinate)."""
    rows = [lambda y: header_line(HANDLE, y)]

    def entry(item):
        if item is None:
            return spacer_line
        key, value = item
        value = value.replace("{uptime}", uptime)
        return lambda y, k=key, v=value: kv_line(k, v, y)

    rows += [entry(i) for i in INFO]
    rows += [lambda y: "", lambda y: header_line("- Contact", y)]
    rows += [entry(i) for i in CONTACT]
    rows += [lambda y: "", lambda y: header_line("- GitHub Stats", y)]
    rows += [("stats", i) for i in range(3)]
    return rows


def render_svg(mode, uptime, stats):
    t = THEMES[mode]
    with open(os.path.join(ROOT, "assets", f"ascii_{mode}.txt"), "r", encoding="utf-8") as f:
        art = f.read().rstrip("\n").split("\n")
    rows = build_rows(uptime, stats)
    n = max(ART_ROWS, len(art), len(rows))
    height = n * LINE_H + 30
    ys = [30 + i * LINE_H for i in range(n)]

    out = [
        "<?xml version='1.0' encoding='UTF-8'?>",
        f'<svg xmlns="http://www.w3.org/2000/svg" font-family="ConsolasFallback,Consolas,monospace" '
        f'width="985px" height="{height}px" font-size="16px">',
        "<style>",
        "@font-face {",
        "src: local('Consolas'), local('Consolas Bold');",
        "font-family: 'ConsolasFallback';",
        "font-display: swap;",
        "-webkit-size-adjust: 109%;",
        "size-adjust: 109%;",
        "}",
        f".key {{fill: {t['key']};}}",
        f".value {{fill: {t['value']};}}",
        f".addColor {{fill: {t['add']};}}",
        f".delColor {{fill: {t['dele']};}}",
        f".cc {{fill: {t['cc']};}}",
        "text, tspan {white-space: pre;}",
        "</style>",
        f'<rect width="985px" height="{height}px" fill="{t["bg"]}" rx="15"/>',
        f'<text x="15" y="30" fill="{t["text"]}" class="ascii">',
    ]
    for i, line in enumerate(art):
        out.append(f'<tspan x="15" y="{ys[i]}">{esc(line)}</tspan>')
    out.append("</text>")
    out.append(f'<text x="{TEXT_X}" y="30" fill="{t["text"]}">')
    stat_rows = stats_lines(stats, [ys[i] for i, r in enumerate(rows) if isinstance(r, tuple)])
    for i, r in enumerate(rows):
        line = stat_rows[r[1]] if isinstance(r, tuple) else r(ys[i])
        if line:
            out.append(line)
    out.append("</text>")
    out.append("</svg>")
    with open(os.path.join(ROOT, f"{mode}_mode.svg"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


# ----------------------------------------------------------------------------- main
if __name__ == "__main__":
    print(f"Calculation times for {USER_NAME}:")
    start = time.perf_counter()
    uptime = daily_readme(BIRTHDAY)
    stats = load_stats()

    if ACCESS_TOKEN:
        try:
            stats = fetch_stats()
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(STATS_FILE, "w", encoding="utf-8", newline="\n") as f:
                json.dump(stats, f, indent=2)
        except Exception as e:  # keep the card alive with the last known numbers
            print("[warn] GitHub API failed, keeping the last known stats:", e)
    else:
        print("[info] No ACCESS_TOKEN set: re-rendering with the last known stats.")

    for mode in ("dark", "light"):
        render_svg(mode, uptime, stats)

    print(f"   Uptime: {uptime}")
    print(f"   Stats:  {stats}")
    print(f"   Total GitHub GraphQL API calls: {sum(QUERY_COUNT.values())}  {QUERY_COUNT}")
    print(f"   Done in {time.perf_counter() - start:.3f} s")
