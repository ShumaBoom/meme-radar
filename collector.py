import json, re, time, html
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
import requests, feedparser

ROOT=Path(__file__).parent
OUT=ROOT/"data"/"latest.json"
HEADERS={"User-Agent":"MemeRadar/1.0 (public trend research; contact: repository owner)"}
TIMEOUT=18
session=requests.Session(); session.headers.update(HEADERS)

def get_json(url):
    r=session.get(url,timeout=TIMEOUT); r.raise_for_status(); return r.json()
def get_text(url):
    r=session.get(url,timeout=TIMEOUT); r.raise_for_status(); return r.text
def clean(s):
    s=html.unescape(re.sub(r"<[^>]+>"," ",str(s or "")))
    return re.sub(r"\s+"," ",s).strip()
def terms(s):
    s=clean(s).lower()
    s=re.sub(r"https?://\S+"," ",s)
    words=re.findall(r"[a-z0-9][a-z0-9'_-]{2,}",s)
    stop=set("the and for with this that from have your what when where how are was were you our their they them about into over after before just like meme memes video videos post posts trend trending".split())
    return [w for w in words if w not in stop][:12]
def add(records, title, source, url="", weight=1.0, summary=""):
    title=clean(title)
    if len(title)<3:return
    records.append({"title":title[:180],"source":source,"url":url,"weight":weight,"summary":clean(summary)[:220],"time":time.time()})

def collect():
    rec=[]; status=[]
    def source(name,fn):
        before=len(rec)
        try:
            fn(); status.append({"name":name,"ok":True,"items":len(rec)-before})
        except Exception as e:
            status.append({"name":name,"ok":False,"items":0,"error":str(e)[:160]})
    def google():
        for geo in ["US","GB","CA","AU","NZ","IN","JP"]:
            url=f"https://trends.google.com/trending/rss?geo={geo}"
            feed=feedparser.parse(get_text(url))
            if feed.bozo and not feed.entries: raise RuntimeError("RSS unavailable")
            for e in feed.entries[:35]:
                add(rec,e.get("title",""),"Google Trends "+geo,e.get("link",""),1.5,e.get("ht:approx_traffic",""))
    def reddit():
        for sub in ["memes","dankmemes","MemeTemplatesOfficial","AdviceAnimals","wholesomememes","shitposting"]:
            url=f"https://www.reddit.com/r/{sub}/.rss?limit=35"
            feed=feedparser.parse(get_text(url))
            if feed.bozo and not feed.entries: raise RuntimeError("RSS unavailable")
            for e in feed.entries[:35]:
                add(rec,e.get("title",""),"Reddit r/"+sub,e.get("link",""),1.1,e.get("summary",""))
    def bluesky():
        for q in ['"meme"','"brainrot"','"viral meme"','"meme template"']:
            data=get_json("https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts?q="+quote(q)+"&limit=50&sort=latest")
            for p in data.get("posts",[]):
                a=p.get("author",{}); post=p.get("record",{}).get("text","")
                uri=p.get("uri","")
                add(rec,post[:180],"Bluesky", "https://bsky.app/profile/"+a.get("handle","")+"/post/"+uri.split("/")[-1],1.0)
    def mastodon():
        for host in ["mastodon.social","mstdn.social"]:
            data=get_json(f"https://{host}/api/v1/trends/statuses?limit=30")
            for p in data:
                acct=p.get("account",{}).get("acct","")
                add(rec,p.get("content",""),"Mastodon",p.get("url",""),1.0,acct)
    def hn():
        data=get_json("https://hn.algolia.com/api/v1/search_by_date?query=meme&tags=story&hitsPerPage=50")
        for h in data.get("hits",[]):
            add(rec,h.get("title",""),"Hacker News",h.get("url") or "https://news.ycombinator.com/item?id="+str(h.get("objectID")),0.7,str(h.get("points",0))+" points")
    source("Google Trends",google); source("Reddit",reddit); source("Bluesky",bluesky); source("Mastodon",mastodon); source("Hacker News",hn)
    return rec,status

def score(records):
    groups=defaultdict(list)
    for r in records:
        toks=terms(r["title"])
        if not toks: continue
        # Candidate phrase is first distinctive token pair; avoid treating generic words as a meme name.
        phrase=" ".join(toks[:3])
        groups[phrase].append(r)
    now=time.time(); out=[]
    for phrase,items in groups.items():
        sources={x["source"] for x in items}
        weighted=sum(x["weight"] for x in items)
        # Scores are relative, bounded heuristics; do not represent global audience size.
        popularity=min(99,round(100*(1-__import__("math").exp(-weighted/7))))
        recent=sum(1 for x in items if now-x["time"]<3600)
        acceleration=min(99,round(100*(1-__import__("math").exp(-(recent*1.8+len(sources))/5))))
        spread=min(30,len(sources)*10)
        potential=min(99,round(acceleration*.7+spread))
        sample=max(items,key=lambda x:len(x["title"]))
        if len(items)<2 and len(sources)<2: continue
        out.append({"name":phrase.title(),"summary":sample["summary"] or "Observed in public trend signals","popularity":popularity,"potential":potential,"source_count":len(sources),"confidence":"Low" if len(sources)<3 or len(items)<4 else "Medium","sources":sorted(sources),"links":[{"source":x["source"],"url":x["url"]} for x in items[:5] if x["url"]]})
    out.sort(key=lambda x:max(x["popularity"],x["potential"]),reverse=True)
    return out[:100]

def main():
    records,sources=collect()
    payload={"updated_at":datetime.now(timezone.utc).isoformat(),"sources":sources,"memes":score(records),"record_count":len(records),"disclaimer":"Heuristic public-source prototype; not a measure of all internet activity."}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Collected",len(records),"records; ranked",len(payload["memes"]),"candidates")
if __name__=="__main__": main()
