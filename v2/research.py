"""Explicit web search via an owner-configured loopback SearXNG service."""
import ipaddress
import json
import os
import urllib.parse
import urllib.request
import urllib.error

def endpoint():
    url=os.environ.get("MOCKINGJAY_SEARCH_URL","")
    parsed=urllib.parse.urlparse(url)
    try:local=ipaddress.ip_address(parsed.hostname or "").is_loopback
    except ValueError:local=False
    if not(url and parsed.scheme=="http" and local and not parsed.username and not parsed.password and parsed.path in ("","/") and not parsed.query and not parsed.fragment):
        raise ValueError("Set MOCKINGJAY_SEARCH_URL to your local SearXNG service, e.g. http://127.0.0.1:8080.")
    return url.rstrip("/")+"/search"

def get_json(url,query):
    from mockingjay import NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    request=urllib.request.Request(url+"?"+urllib.parse.urlencode({"q":query,"format":"json"}),headers={"Accept":"application/json"})
    try:
        with opener.open(request,timeout=30) as response:
            return json.loads(response.read(2_000_000))
    except (urllib.error.URLError,TimeoutError,ValueError):
        raise RuntimeError("Search failed. Check SearXNG is running and has JSON results enabled.") from None

def web_search(query,confirmed=False,transport=None):
    if not confirmed:raise ValueError("Confirm sending the explicit search query to search engines.")
    if not isinstance(query,str) or not query.strip() or len(query)>500:raise ValueError("Search requires 1–500 characters.")
    response=(transport or get_json)(endpoint(),query.strip())
    if not isinstance(response,dict) or not isinstance(response.get("results"),list):raise RuntimeError("Unexpected search response.")
    rows=[]
    for r in response["results"][:30]:
        if not isinstance(r,dict):continue
        url=r.get("url")
        if not isinstance(url,str) or len(url)>3000:continue
        try:u=urllib.parse.urlparse(url)
        except ValueError:continue
        if u.scheme not in ("http","https") or not u.hostname or u.username or u.password:continue
        rows.append({"title":str(r.get("title") or "Untitled")[:250],"url":url,"snippet":str(r.get("content") or "")[:1000]})
        if len(rows)==10:break
    return rows
