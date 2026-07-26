"""Discover verified ATS boards for wellness / EAP / therapy / sexual-health
employers across Greenhouse, Lever, Ashby, SmartRecruiters, and Recruitee.

Tries a list of candidate company slugs against each ATS and prints which
resolve, how many roles they carry, and how many look India/remote-relevant.
Add any verified token to config.yaml.

Usage:  python scripts/probe_ats.py
"""
import concurrent.futures as cf
import requests

UA = {"User-Agent": "jobsearch-probe/0.2", "Accept": "application/json"}
REL = ("counsel", "psycholog", "therap", "wellbeing", "well-being", "wellness",
       "mental health", "eap", "behavioral health", "behavioural health",
       "clinical", "sexual", "coach", "psychiatr", "people", "employee experience")
GEO = ("india", "bangalore", "bengaluru", "karnataka", "remote", "anywhere", "apac", "global")

# Candidate slugs: global EAP/therapy + Indian mental-health/wellness startups.
CANDIDATES = [
    "lyra", "lyrahealth", "springhealth", "spring-health", "modernhealth",
    "headspace", "headspacehealth", "ginger", "calm", "talkspace", "cerebral",
    "meruhealth", "wellhub", "gympass", "twochairs", "sondermind", "rula",
    "growtherapy", "alma", "pathmentalhealth", "brightside", "brightsidehealth",
    "unmind", "koahealth", "intellect", "intellecthq", "oliva", "olivahealth",
    "wellthy", "wellthytherapeutics", "betterup", "coachhub", "openup",
    "wysa", "touchkin", "amaha", "amahahealth", "innerhour", "yourdost",
    "lissun", "manah", "manahwellness", "mindpeers", "kahamind", "rockethealth",
    "allohealth", "proactiveforher", "bewell", "plum", "plumhq", "plumbenefits",
    "loophealth", "loop", "fitterfly", "mfine", "practo", "cadabams",
    "mindtribe", "themoodspace", "juniperhealth", "wellnessorbit", "onsurity",
    "silveroakhealth", "1to1help", "truworth", "roundglass", "healthifyme",
    "cure", "curefit", "cultfit", "emoneeds", "trijog", "seraphic", "evolve",
    "mindhouse", "innernova", "nappnyc", "spring", "included", "includedhealth",
    "handspring", "headway", "octave", "octavehealth", "charliehealth",
    "littleotter", "brightline", "cartwheel", "daybreakhealth",
    # AI-training / data-annotation gig platforms — pay licensed clinicians
    # (therapists, psychologists) hourly to review/train AI on clinical
    # scenarios. Titles look like normal clinical roles (e.g. "Recreational
    # Therapist") but the company is the tell. Verified none carry relevant
    # roles via their formal ATS as of the last probe; re-check periodically.
    "outlier", "outlierai", "mercor", "scale", "scaleai", "invisible",
    "invisibletech", "labelbox", "appen", "dataannotation", "micro1",
    "telusinternational", "clickworker", "surge", "surgeai",
]

ATS_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{s}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{s}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{s}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100",
    "recruitee": "https://{s}.recruitee.com/api/offers/",
}


def extract(ats, data):
    if ats == "greenhouse":
        return [(j.get("title", ""), (j.get("location") or {}).get("name", "")) for j in data.get("jobs", [])]
    if ats == "lever":
        return [(j.get("text", ""), (j.get("categories") or {}).get("location", "")) for j in data] if isinstance(data, list) else []
    if ats == "ashby":
        return [(j.get("title", ""), j.get("location", "")) for j in data.get("jobs", [])]
    if ats == "smartrecruiters":
        out = []
        for j in data.get("content", []):
            loc = j.get("location", {}) or {}
            out.append((j.get("name", ""), " ".join(str(loc.get(k, "")) for k in ("city", "country"))))
        return out
    if ats == "recruitee":
        return [(j.get("title", ""), j.get("location", "") or "") for j in data.get("offers", [])]
    return []


def probe(ats, slug):
    url = ATS_URLS[ats].format(s=slug)
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200:
            return None
        rows = extract(ats, r.json())
        if not rows:
            return None
        rel = [(t, l) for (t, l) in rows if any(k in (t or "").lower() for k in REL)]
        geo = [(t, l) for (t, l) in rel if any(k in (l or "").lower() for k in GEO)]
        return (ats, slug, len(rows), len(rel), geo[:5])
    except Exception:
        return None


def main():
    tasks = []
    with cf.ThreadPoolExecutor(max_workers=24) as ex:
        for ats in ATS_URLS:
            for slug in CANDIDATES:
                tasks.append(ex.submit(probe, ats, slug))
        results = [f.result() for f in cf.as_completed(tasks)]
    hits = sorted([r for r in results if r], key=lambda r: (-r[3], r[0]))
    print(f"\n{'ATS':<16}{'SLUG':<22}{'TOTAL':>6}{'RELEVANT':>9}{'GEO':>5}")
    print("-" * 100)
    for ats, slug, total, rel, geo in hits:
        flag = " <== ADD" if geo else ""
        print(f"{ats:<16}{slug:<22}{total:>6}{rel:>9}{len(geo):>5}{flag}")
        for t, l in geo:
            print(f"        - {t}  @  {l}")


if __name__ == "__main__":
    main()
