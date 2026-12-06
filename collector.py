import json,re,time,html,math
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import quote
import requests,feedparser
OUT=Path("data/latest.json"); S=requests.Session(); S.headers.update({"User-Agent":"MemeRadar/1.0 public trend research"}); T=18
def get(url):
 r=S.get(url,timeout=T);r.raise_for_status();return r.text
def js(url):
 r=S.get(url,timeout=T);r.raise_for_status();return r.json()
def clean(x):return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",str(x or "")))).strip()
def add(a,title,src,url="",weight=1):
 title=clean(title)
 if len(title)>2:a.append({"title":title[:200],"source":src,"url":url,"weight":weight,"ts":time.time()})
def collect():
 a=[];status=[]
 def run(name,fn):
  n=len(a)
  try:fn();status.append({"name":name,"ok":True,"items":len(a)-n})
  except Exception as e:status.append({"name":name,"ok":False,"items":0,"error":str(e)[:140]})
 def rss(url,src,weight=1):
  f=feedparser.parse(get(url))
  if f.bozo and not f.entries:raise RuntimeError("RSS unavailable")
  for e in f.entries[:60]:add(a,e.get("title"),src,e.get("link",""),weight)
 def google():
  for geo in ["US","GB","CA","AU","NZ","IN","JP"]:rss("https://trends.google.com/trending/rss?geo="+geo,"Google Trends "+geo,1.5)
 def reddit():
  for sub in ["memes","dankmemes","MemeTemplatesOfficial","AdviceAnimals","wholesomememes","shitposting"]:rss("https://www.reddit.com/r/"+sub+"/.rss?limit=40","Reddit r/"+sub,1.1)
 def bluesky():
  for q in ["meme","brainrot","viral meme","meme template"]:
   d=js("https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts?q="+quote(q)+"&limit=50&sort=latest")
   for p in d.get("posts",[]):
    au=p.get("author",{});uri=p.get("uri","");add(a,p.get("record",{}).get("text",""),"Bluesky","https://bsky.app/profile/"+au.get("handle","")+"/post/"+uri.split("/")[-1])
 def mastodon():
  for host in ["mastodon.social","mstdn.social"]:
   for p in js("https://"+host+"/api/v1/trends/statuses?limit=30"):add(a,p.get("content"),"Mastodon",p.get("url",""))
 def hn():
  for p in js("https://hn.algolia.com/api/v1/search_by_date?query=meme&tags=story&hitsPerPage=50").get("hits",[]):add(a,p.get("title"),"Hacker News",p.get("url",""),.7)
 run("Google Trends",google);run("Reddit",reddit);run("Bluesky",bluesky);run("Mastodon",mastodon);run("Hacker News",hn)
 return a,status
def rank(records):
 groups=defaultdict(list);stop=set("the and for with this that from have your what when where how are was were you our their they them about into over after before just like meme memes video videos post posts trend trending".split())
 for x in records:
  w=re.findall(r"[a-z0-9][a-z0-9\x27_-]{2,}",re.sub(r"https?://\S+"," ",x["title"].lower()));w=[z for z in w if z not in stop]
  if w:groups[" ".join(w[:3])].append(x)
 out=[]
 for phrase,items in groups.items():
  sources={x["source"] for x in items};n=sum(x["weight"] for x in items);pop=min(99,round(100*(1-math.exp(-n/7))))
  recent=sum(1 for x in items if time.time()-x["ts"]<3600);accel=min(99,round(100*(1-math.exp(-(recent*1.8+len(sources))/5))));potential=min(99,round(accel*.7+min(30,len(sources)*10)))
  if len(items)<2 and len(sources)<2:continue
  out.append({"name":phrase.title(),"summary":"Public-source mentions grouped by shared keywords","popularity":pop,"potential":potential,"source_count":len(sources),"confidence":"Low" if len(sources)<3 or len(items)<4 else "Medium","sources":sorted(sources),"links":[{"source":x["source"],"url":x["url"]} for x in items[:5] if x["url"]]})
 return sorted(out,key=lambda x:max(x["popularity"],x["potential"]),reverse=True)[:100]
if __name__=="__main__":
 records,sources=collect();OUT.parent.mkdir(parents=True,exist_ok=True);OUT.write_text(json.dumps({"updated_at":datetime.now(timezone.utc).isoformat(),"sources":sources,"memes":rank(records),"record_count":len(records),"disclaimer":"Heuristic public-data prototype; not global internet coverage."},ensure_ascii=False,indent=2));print("Scanned",len(records),"items")
