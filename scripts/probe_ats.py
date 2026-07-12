"""One-off probe: which ATS tokens actually resolve and carry roles.

Not part of the package; used to discover verified Greenhouse/Lever/Ashby
tokens for wellness / EAP / therapy / sexual-health employers.
"""
import concurrent.futures as cf
import requests

UA = {"User-Agent": "jobsearch-probe/0.1", "Accept": "application/json"}
KEYWORDS = (
    "counsel", "psycholog", "therap", "wellbeing", "well-being", "wellness",
    "mental health", "eap", "behavioral health", "behavioural health",
    "clinical", "sexual", "coach", "psychiatr",
)

# Candidate slugs to try per ATS (best-guess from company names).
GREENHOUSE = [
    "springhealth", "modernhealth", "headspace", "ginger", "calm", "lyrahealth",
    "lyra", "talkspace", "cerebral", "spring health", "meruhealth", "wellhub",
    "gympass", "twochairs", "sondermind", "rula", "growtherapy", "alma",
    "pathmentalhealth", "brightside", "brightsidehealth", "hims", "hers",
    "forhims", "included", "includedhealth", "teladoc", "lifestance",
    "octavehealth", "octave", "unmind", "koahealth", "intellect", "oliva",
    "amahahealth", "wysa", "plumbenefits", "wellable", "spring",
]
LEVER = [
    "springhealth", "modernhealth", "headspace", "calm", "wysa", "intellect",
    "amaha", "yourdost", "lissun", "manah", "oliva", "koahealth", "unmind",
    "meruhealth", "growtherapy", "alma", "octavehealth", "spring", "rula",
    "openup", "mindpeers", "kahamind", "allohealth", "proactiveforher",
    "plum", "loophealth", "sondermind", "coachhub", "betterup", "wellthy",
]
ASHBY = [
    "springhealth", "modernhealth", "wysa", "intellect", "amaha", "grow",
    "growtherapy", "rula", "twochairs", "alma", "spring", "brightside",
    "koa", "koahealth", "headway", "handspring", "bighealth", "sonar",
    "path", "octave", "slingshothealth", "charliehealth", "littleotter",
    "brightline", "cartwheel", "fort", "manatee", "daybreakhealth",
]


def relevant(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in KEYWORDS)


def probe_greenhouse(token):
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200:
            return None
        jobs = r.json().get("jobs", [])
        rel = [j for j in jobs if relevant(j.get("title", "") + " " + str(j.get("content", "")))]
        return ("greenhouse", token, len(jobs), len(rel), _samples(rel, "title"))
    except Exception:
        return None


def probe_lever(company):
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200:
            return None
        jobs = r.json()
        if not isinstance(jobs, list):
            return None
        rel = [j for j in jobs if relevant(j.get("text", "") + " " + str(j.get("descriptionPlain", "")))]
        return ("lever", company, len(jobs), len(rel), _samples(rel, "text"))
    except Exception:
        return None


def probe_ashby(org):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{org}"
    try:
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200:
            return None
        jobs = r.json().get("jobs", [])
        rel = [j for j in jobs if relevant(j.get("title", ""))]
        return ("ashby", org, len(jobs), len(rel), _samples(rel, "title"))
    except Exception:
        return None


def _samples(jobs, key):
    return [j.get(key, "") for j in jobs[:4]]


def main():
    tasks = []
    with cf.ThreadPoolExecutor(max_workers=16) as ex:
        for t in GREENHOUSE:
            tasks.append(ex.submit(probe_greenhouse, t))
        for c in LEVER:
            tasks.append(ex.submit(probe_lever, c))
        for o in ASHBY:
            tasks.append(ex.submit(probe_ashby, o))
        results = [f.result() for f in cf.as_completed(tasks)]

    hits = [r for r in results if r]
    hits.sort(key=lambda r: (r[0], -r[3]))
    print(f"\n{'ATS':<11}{'TOKEN':<22}{'JOBS':>6}{'RELEVANT':>10}   SAMPLES")
    print("-" * 100)
    for ats, token, total, rel, samples in hits:
        star = " *" if rel else "  "
        print(f"{star}{ats:<9}{token:<22}{total:>6}{rel:>10}   {samples[:3]}")


if __name__ == "__main__":
    main()
