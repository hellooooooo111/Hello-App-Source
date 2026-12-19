"""Verified GitHub releases -> AltLoad source. Never execute or extract assets."""
import argparse, datetime as dt, hashlib, json, os, plistlib, re, struct
import html, tempfile, urllib.error, urllib.request, zipfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
KANJU = "com.h5.shell.aimovie.kanju"
INDEX = "https://kanju.ai/v1/app-downloads"
# Alternate origins advertised in the vendor's verified iOS build 60.
MIRRORS = ("https://kanju1.com/v1/app-downloads", "https://kanju20.com/v1/app-downloads")
INDEXES = (INDEX, *MIRRORS)
CDN = r"https://eliteres\.fanruan\.com/office/\d{4}/\d{2}/\d{2}/[0-9a-f-]{36}\.ipa"
CATALOG = {
    "com.xiaozhu.pvzhv": ("Dey410/PvZ-Hybrid-For-iOS", "植物大战僵尸杂交版",
                          r"PVZHybrid-ios-([0-9.]+)-release-([0-9.]+)-unsigned\.ipa"),
    KANJU: ("kanju.ai", "看剧 AI", CDN),
}
LIMIT = 2 * 1024**3

def require(test, message):
    if not test:
        raise ValueError(message)

def number(s):
    require(isinstance(s, str) and re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,12}){0,7}", s), "invalid version")
    parts = list(map(int, s.split(".")))
    while len(parts) > 1 and not parts[-1]:
        parts.pop()
    return tuple(parts)

def same_app(installed, bundle):
    return re.fullmatch(re.escape(bundle) + r"(?:\.[A-Z0-9]{10})?", installed) is not None

def inspect_ipa(path, bundle):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) <= 100000 and len(set(names)) == len(names), "ZIP duplicate or too many entries")
        require(all(not n.startswith("/") and ".." not in n.split("/") and "\\" not in n
                    for n in names), "unsafe archive path")
        require(sum(x.file_size for x in z.infolist()) < 6*1024**3, "archive too large")
        plists = [n for n in names if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
        require(len(plists) == 1 and z.getinfo(plists[0]).file_size <= 4194304, "ambiguous payload")
        info = plistlib.loads(z.read(plists[0]))
        require(info["CFBundleIdentifier"] == bundle and info["CFBundlePackageType"] == "APPL", "wrong application")
        require("iPhoneOS" in info["CFBundleSupportedPlatforms"] and 2 in info["UIDeviceFamily"], "no iPad support")
        exe = info["CFBundleExecutable"]
        require(exe and "/" not in exe and "\\" not in exe, "invalid executable")
        name = plists[0].removesuffix("Info.plist") + exe
        with z.open(name) as f:
            header = f.read(32)
            magic, cpu, _, kind, count, size, _, _ = struct.unpack("<8I", header)
            require((magic,cpu,kind) == (0xfeedfacf,0x100000c,2) and 0 < count <= 4096
                    and 8*count <= size <= 16777216, "expected arm64 executable")
            commands = f.read(size)
            pos = 0
            launch = False
            for _ in range(count):
                cmd, n = struct.unpack_from("<II",commands,pos)
                require(8 <= n <= size-pos, "invalid Mach-O command")
                if cmd == 0x2c:
                    require(n >= 20 and struct.unpack_from("<I",commands,pos+16)[0] == 0, "encrypted IPA")
                if cmd == 0x80000028:
                    launch = n >= 24 and struct.unpack_from("<Q",commands,pos+8)[0] < z.getinfo(name).file_size
                pos += n
            require(launch and pos == size and len(commands) == size, "bad entry point")
        require(z.testzip() is None, "ZIP CRC error")
        result = (info["CFBundleShortVersionString"], info["CFBundleVersion"], info["MinimumOSVersion"])
        for value in result:
            number(value)
        return result

def get(url, api=False):
    accept = "application/vnd.github+json" if api else "application/octet-stream"
    if url in INDEXES:
        accept = "application/json"
    headers = {"User-Agent":"Hello-App-Source", "Accept":accept}
    req = urllib.request.Request(url,headers=headers)
    if api and os.getenv("GITHUB_TOKEN"):
        req.add_unredirected_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    try:
        response = urllib.request.urlopen(req,timeout=90)
    except urllib.error.HTTPError as error:
        print(f"{urlparse(url).hostname} HTTP {error.code}, {error.headers.get_content_type()}")
        raise
    final = urlparse(response.url)
    if api:
        hosts={"api.github.com"}
    elif url in INDEXES or re.fullmatch(CDN,url):
        hosts={urlparse(url).hostname}
        require(response.url==url,"unexpected provider redirect")
    else:
        hosts={"github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"}
    require(response.status==200 and final.scheme=="https" and final.hostname in hosts, "unexpected download target")
    return response

def published(repo):
    """Public release fallback for rate-limited environments. Fail closed on markup changes."""
    base = "https://github.com/"+repo+"/releases/"
    with get(base+"latest") as f:
        require(f.url.startswith(base+"tag/"), "unknown release URL")
        tag = f.url.removeprefix(base+"tag/")
        number(tag.removeprefix("v"))
        page = f.read().decode()
    date = re.search(r'<relative-time [^>]*datetime="([0-9T:Z-]+Z)"',page)
    body = re.search(r'data-test-selector="body-content"[^>]*>(.*?)</div>',page,re.S)
    require(date and body, "release metadata unavailable")
    notes = html.unescape(re.sub(r"<[^>]*>", "",body[1])).strip()
    with get(base+"expanded_assets/"+tag) as f:
        assets = f.read().decode()
    results=[]
    for row in assets.split("</li>"):
        link=re.search(r'href="(/[^"]+\.ipa)"',row)
        if not link:
            continue
        url="https://github.com"+link[1]
        require(url.startswith(base+"download/"+tag+"/"), "wrong release")
        digest=re.search(r'>(sha256:[0-9a-f]{64})</span>',row)
        require(digest, "missing asset digest")
        with urllib.request.urlopen(urllib.request.Request(url,headers={"Range":"bytes=0-0"}),timeout=60) as f:
            require(f.status==206 and urlparse(f.url).hostname in {"release-assets.githubusercontent.com","objects.githubusercontent.com"}
                    and f.url.startswith("https://"), "invalid asset response")
            size=int(re.fullmatch(r"bytes 0-0/([0-9]+)",f.headers["Content-Range"])[1])
        results.append(dict(name=url.rsplit("/",1)[1],state="uploaded",digest=digest[1],size=size,browser_download_url=url))
    return dict(tag_name=tag,published_at=date[1],body=notes,assets=results,draft=False,prerelease=False)

def latest(repo):
    try:
        with get("https://api.github.com/repos/"+repo+"/releases/latest",True) as f:
            return json.load(f)
    except urllib.error.HTTPError as error:
        if error.code not in (403,429):
            raise
        return published(repo)

def candidate(bundle, release):
    repo, _, pattern = CATALOG[bundle]
    require(release["draft"] is False and release["prerelease"] is False, "not stable")
    tag = release["tag_name"]
    ver = number(tag.removeprefix("v"))
    choices = [(a,re.fullmatch(pattern,a["name"])) for a in release["assets"] if a["name"].lower().endswith(".ipa")]
    matches = [(a,m) for a,m in choices if m]
    require(len(matches) == 1, "no unique supported iOS IPA")
    a,m = matches[0]
    require(a["state"] == "uploaded" and number(m[1]) == ver, "asset/tag mismatch")
    number(m[2])
    url = f'https://github.com/{repo}/releases/download/{tag}/{a["name"]}'
    require(a["browser_download_url"] == url and 0 < a["size"] <= LIMIT, "URL or size mismatch")
    require(re.fullmatch("sha256:[0-9a-f]{64}",a.get("digest") or ""), "missing SHA256")
    date = dt.datetime.fromisoformat(release["published_at"]).date().isoformat()
    return dict(tag=tag,build=m[2],sha256=a["digest"][7:],size=a["size"],downloadURL=url,date=date)

def verify(path, meta, bundle):
    require(path.stat().st_size == meta["size"], "size mismatch")
    with path.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest() == meta["sha256"], "SHA256 mismatch")
    version,build,minimum = inspect_ipa(path,bundle)
    require(number(version) == number(meta["tag"].removeprefix("v")) and build == meta["build"], "plist mismatch")
    return version, minimum

def download(meta,path):
    with get(meta["downloadURL"]) as f, path.open("xb") as out:
        while chunk := f.read(1024**2):
            require(out.tell()+len(chunk) <= meta["size"], "oversize response")
            out.write(chunk)

def advance(bundle, history, release, local=None):
    meta = candidate(bundle,release)
    if history:
        prev = history[0]
        if meta == prev["asset"]:
            return False
        require(number(meta["tag"].removeprefix("v")) > number(prev["version"])
                and number(meta["build"]) > number(prev["asset"]["build"])
                and meta["date"] >= prev["asset"]["date"], "downgrade or replaced asset")
    with tempfile.TemporaryDirectory() as tmp:
        path = local or Path(tmp)/"app.ipa"
        if not local:
            download(meta,path)
        version,minimum = verify(path,meta,bundle)
    notes = (release.get("body") or "").strip()[:3000] or release["tag_name"]
    history.insert(0,dict(version=version,minimum=minimum,asset=meta,notes=notes))
    return True

def kanju_listing(index):
    require(index["object"]=="site.app_downloads", "unknown provider response")
    ios=[a for a in index["items"] if a.get("platform")=="ios" and a.get("status")=="available"
         and a.get("channel")=="IOS自签"]
    require(len(ios)==1, "ambiguous iOS listing")
    return ios[0]

def kanju_index():
    try:
        with get(INDEX) as f:
            return json.load(f)
    except urllib.error.HTTPError as error:
        if error.code not in (403, 502, 503, 504):
            raise
    except TimeoutError:
        pass
    copies = []
    for url in MIRRORS:
        with get(url) as f:
            copies.append(json.load(f))
    require(kanju_listing(copies[0]) == kanju_listing(copies[1]), "conflicting iOS listings")
    print("Both official fallback listings agree")
    return copies[0]

def recent_kanju_check(history, receipt, now):
    """Only acknowledge a completed independent check for this exact digest."""
    fields = receipt.split()
    return bool(history and len(fields) == 2 and re.fullmatch(r"[0-9]{10}",fields[0])
                and fields[1] == history[0]["asset"]["sha256"]
                and 0 <= now-int(fields[0]) <= 6*3600)

def kanju(history, index, local=None):
    item=kanju_listing(index)
    url=item["download_url"]
    require(re.fullmatch(CDN,url) and url==item["metadata"]["download_url"], "unapproved IPA host or path")
    date=dt.datetime.fromisoformat(item["updated_at"]).date().isoformat()
    with tempfile.TemporaryDirectory() as tmp:
        path=local or Path(tmp)/"kanju.ipa"
        if not local:
            download(dict(downloadURL=url,size=LIMIT),path)
        size=path.stat().st_size
        with path.open("rb") as f:
            digest=hashlib.file_digest(f,"sha256").hexdigest()
        version,build,minimum=inspect_ipa(path,KANJU)
    meta=dict(tag=item["version"],build=build,sha256=digest,size=size,downloadURL=url,date=date)
    if history:
        prev=history[0]
        if url==prev["asset"]["downloadURL"]:
            require(digest==prev["asset"]["sha256"],"provider replaced pinned asset")
            return False
        require(number(version)>number(prev["version"]) and number(build)>number(prev["asset"]["build"])
                and date>=prev["asset"]["date"], "provider downgrade or ambiguous rebuild")
    history.insert(0,dict(version=version,minimum=minimum,asset=meta,notes=item["body"].strip()[:3000] or version))
    return True

def render(state):
    require(state and set(state)<=set(CATALOG), "unexpected app list")
    apps = []
    for bundle,history in state.items():
        repo,name,pattern = CATALOG[bundle]
        require(history, "no valid version")
        versions = []
        prev = None
        for item in history:
            m = item["asset"]
            v = item["version"]
            tag = m["tag"]
            filename = m["downloadURL"].rsplit("/",1)[1]
            match = re.fullmatch(pattern,filename)
            number(v)
            if bundle==KANJU:
                require(re.fullmatch(CDN,m["downloadURL"]), "invalid provider URL")
            else:
                require(match and number(match[1]) == number(v) == number(tag.removeprefix("v"))
                        and match[2] == m["build"] and m["downloadURL"] == f"https://github.com/{repo}/releases/download/{tag}/{filename}",
                        "invalid asset binding")
            number(m["build"])
            number(item["minimum"])
            dt.date.fromisoformat(m["date"])
            require(re.fullmatch("[0-9a-f]{64}",m["sha256"]) and 0 < m["size"] <= LIMIT, "bad pin")
            if prev:
                require(number(prev["version"]) > number(v) and number(prev["asset"]["build"]) > number(m["build"])
                        and prev["asset"]["date"] >= m["date"], "wrong order")
            prev = item
            versions.append(dict(version=v,date=m["date"],downloadURL=m["downloadURL"],size=m["size"],
                                 minOSVersion=item["minimum"],localizedDescription=item["notes"]))
        apps.append(dict(name=name,bundleIdentifier=bundle,developerName=repo.split("/")[0],
                         localizedDescription=f"{name} · {repo}",versions=versions))
    return dict(name="Hello-App-Source",apps=apps)

def save(root,state):
    source = render(state)
    for name,obj in [("releases.json",state),("source.json",source)]:
        path = root/name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
        tmp.replace(path)

def run(root,update=False,only=None):
    state = json.loads((root/"releases.json").read_text(encoding="utf-8"))
    require(render(state)==json.loads((root/"source.json").read_text(encoding="utf-8")), "source drift")
    if update:
        for bundle,history in state.items():
            if only and only!=bundle:
                continue
            if bundle==KANJU:
                try:
                    index = kanju_index()
                except urllib.error.HTTPError as error:
                    if error.code != 403 or not recent_kanju_check(
                            history, os.getenv("KANJU_VERIFIED",""), dt.datetime.now(dt.timezone.utc).timestamp()):
                        raise
                    print("::warning::Kanju denied runner access. Independent check within six hours matches the current digest. No metadata changed.")
                    continue
                changed=kanju(history,index)
            else:
                changed = advance(bundle,history,latest(CATALOG[bundle][0]))
            print(bundle,history[0]["version"],"updated" if changed else "unchanged")
        save(root,state)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--update",action="store_true")
    parser.add_argument("--only",choices=list(CATALOG))
    args=parser.parse_args()
    require(set(json.loads((ROOT/"releases.json").read_text(encoding="utf-8")))==set(CATALOG),"missing source")
    run(ROOT,args.update,args.only)
