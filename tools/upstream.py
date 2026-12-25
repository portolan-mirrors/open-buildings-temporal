"""Cheap reads of the publisher's bucket through the anonymous Cloud Storage JSON API.

usage: upstream.py probe                 print the probe as JSON
       upstream.py write                 write tools/upstream.json from a fresh probe
       upstream.py list PREFIX OUT.jsonl list every object under PREFIX

A probe is a handful of requests: the bucket's top-level folders, the v1/
folders, and the v1/manifests/ listing with each manifest's md5 and
generation. A new or changed manifest is the signal that tiles changed; a new
top-level folder (for example v2/) is the signal of a new release.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import BUCKET, VERSION_PREFIX  # noqa: E402

API = f"https://storage.googleapis.com/storage/v1/b/{BUCKET}"
HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM = os.path.join(HERE, "upstream.json")
FIELDS = "nextPageToken,prefixes,items(name,size,md5Hash,crc32c,generation,updated)"


def get_json(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def bucket_meta():
    return get_json(f"{API}?fields=name,billing,updated")


def list_objects(prefix, delimiter=None):
    """Yield (kind, value): ("prefix", name) and ("object", dict)."""
    token = None
    while True:
        q = {"prefix": prefix, "maxResults": "5000", "fields": FIELDS}
        if delimiter:
            q["delimiter"] = delimiter
        if token:
            q["pageToken"] = token
        d = get_json(f"{API}/o?{urllib.parse.urlencode(q)}")
        for p in d.get("prefixes", []):
            yield "prefix", p
        for it in d.get("items", []):
            yield "object", it
        token = d.get("nextPageToken")
        if not token:
            return


def probe():
    meta = bucket_meta()
    if (meta.get("billing") or {}).get("requesterPays"):
        raise SystemExit("the bucket is now requester-pays: stop, reading it would bill us")
    top = sorted(v for k, v in list_objects("", "/") if k == "prefix")
    v1 = sorted(v for k, v in list_objects(VERSION_PREFIX, "/") if k == "prefix")
    manifests = {}
    for kind, o in list_objects(VERSION_PREFIX + "manifests/"):
        if kind != "object" or not o["name"].endswith(".json"):
            continue
        name = o["name"].rsplit("/", 1)[1][:-5]
        manifests[name] = {"md5Hash": o["md5Hash"], "generation": o["generation"],
                           "size": int(o["size"]), "updated": o["updated"]}
    return {"top_level": top, "v1_folders": v1, "manifests": dict(sorted(manifests.items()))}


def write(state, path=UPSTREAM):
    lines = ["{", f'"top_level": {json.dumps(state["top_level"])},',
             f'"v1_folders": {json.dumps(state["v1_folders"])},', '"manifests": {']
    items = list(state["manifests"].items())
    for i, (k, v) in enumerate(items):
        lines.append(f"  {json.dumps(k)}: {json.dumps(v, sort_keys=True)}" + ("," if i < len(items) - 1 else ""))
    lines += ["}", "}"]
    with open(path + ".tmp", "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(path + ".tmp", path)


def main():
    cmd = sys.argv[1]
    if cmd == "probe":
        print(json.dumps(probe(), indent=1))
    elif cmd == "write":
        write(probe())
    elif cmd == "list":
        prefix, out = sys.argv[2], sys.argv[3]
        n = 0
        with open(out + ".tmp", "w") as f:
            for kind, o in list_objects(prefix):
                if kind == "object":
                    f.write(json.dumps(o) + "\n")
                    n += 1
        os.replace(out + ".tmp", out)
        print(f"{n} objects under {prefix}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
