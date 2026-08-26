import json, pathlib, time

class SimpleCache:
    def __init__(self, cache_dir: pathlib.Path, ttl: int=3600):
        self.dir = pathlib.Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl

    def _key_path(self, key:str)->pathlib.Path:
        safe = "".join(c if c.isalnum() else "_" for c in key)
        return self.dir / (safe[:180]+".json")

    def get(self, key:str):
        p=self._key_path(key)
        if not p.exists(): return None
        try:
            data=json.loads(p.read_text(encoding="utf-8"))
            if time.time()-data.get("_ts",0) > self.ttl:
                return None
            return data.get("value")
        except: return None

    def set(self, key:str, value):
        p=self._key_path(key)
        p.write_text(json.dumps({"_ts":time.time(),"value":value}), encoding="utf-8")
